"""Bounded workers owned by Chat lifespan. No request thread owns a turn."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import json
import logging
import os
import threading
import time
import uuid

import redis
from psycopg.types.json import Jsonb
from app import events
from app.chat import pipeline, rerank, trace, turn_context, production
from app.config import settings
from app.errors import ApiError
from app.gateway import GatewayError, ModelUnavailable, ModelOutputTruncated
from app.ollama_gateway import ModelCallUncertain, OllamaGateway
from app.privacy import validate_prompt
from app.repo import turns, chat, content, responses, units, practice, corpus
from app.services import suggestions, hints
from app.services.chat import _summary
from app.services.responses import require_question
from app.engine.hint import usable, pointer

log = logging.getLogger(__name__)


def utcnow():
    return datetime.now(timezone.utc)


class TurnStopped(Exception):
    pass


class TurnModelUnavailable(TurnStopped, ModelUnavailable):
    """The turn's code stays "model_unavailable"; an optional call may still catch it (app/chat/adapt.py)."""


class TurnGateway:
    """Every invocation has a durable reservation before it can reach a provider."""
    def __init__(self, worker, turn):
        self.worker, self.turn = worker, turn

    def complete(self, task, system, messages, prompt_version):
        phase={'route_plan':'context_resolving','rerank':'reranking','aspect_rerank':'reranking',
               'evidence_scope':'evidence_checking','grounded_answer':'generating','answer':'generating',
               'grounded_repair':'verifying','conditional_nli':'verifying'}.get(task)
        if phase:self.worker.progress(self.turn,phase)
        try:
            validate_prompt(system, messages)
        except GatewayError as exc:
            raise TurnStopped("prompt_metadata_blocked") from exc
        if self.turn.get('_evidence_coverage') and task in ('grounded_answer','conditional_nli','grounded_repair'):
            from app.chat import coverage,grounded_answer
            reserve=grounded_answer.config()['commit_seconds']+(coverage.config()['verification_seconds'] if task!='conditional_nli' else 0)
            bounded={**self.turn,'deadline_at':min(self.turn['deadline_at']-timedelta(seconds=reserve),utcnow()+timedelta(seconds=grounded_answer.config()['timeout_s']))}
            return TurnGateway(self.worker,bounded)._invoke('complete',task,system,messages,prompt_version)
        if self.turn.get('_evidence_coverage') and task in ('answer','evidence_scope'):
            from app.chat import coverage
            reserve=coverage.config()['commit_seconds']+(coverage.config()['verification_seconds'] if task=='answer' else 0)
            bounded={**self.turn,'deadline_at':self.turn['deadline_at']-timedelta(seconds=reserve)}
            return TurnGateway(self.worker,bounded)._invoke('complete',task,system,messages,prompt_version)
        return self._invoke('complete', task, system, messages, prompt_version)

    def remaining_seconds(self):
        return max(0,(self.turn['deadline_at']-utcnow()).total_seconds())

    def embed(self, texts):
        if self.turn.get('_route_decision'):
            from app.chat.route_plan import privacy_guard
            for text in texts:privacy_guard(text)
        return self._invoke('embed', texts)

    def _invoke(self, method, *args):
        w, turn = self.worker, self.turn
        if turn['kind']!='index':
            turn={**turn,'deadline_at':min(turn['deadline_at']-timedelta(seconds=production.config()['commit_reserve_s']),
                utcnow()+timedelta(seconds=production.config()['model_timeout_s']))}
        gateway = w.gateway_factory()
        expected=(turn.get('context') or {}).get('configuration',{}).get('revisions')
        if expected and gateway.revisions(fresh=True)!=expected:raise TurnStopped('model_revision_changed')
        call_id, resource = uuid.uuid4(), getattr(gateway, 'resource', 'scripted')
        while True:
            if utcnow()>=turn['deadline_at']:raise TurnStopped('ai_timeout')
            w.check(turn)
            # The recovery mutex prevents a Redis rebuild between slot reservation and DB commit.
            with w.pool.connection() as conn:
                conn.execute("select pg_advisory_xact_lock(%s)", (turns.RECOVERY_LOCK,))
                if turn['learner_id'] is not None:
                    turns.guard(conn, turn["learner_id"], utcnow())
                    turn_context.recheck(conn, w.cfg, turn, gateway)
                current = turns.get(conn, turn["id"])
                if not current or current["status"] != "running" or current["fence"] != turn["fence"] or current['owner'] != w.owner:
                    raise TurnStopped("ai_cancelled")
                live = conn.execute("select deadline_at>clock_timestamp() and heartbeat_at>clock_timestamp()-%s::interval as valid from ai_turn where id=%s",
                    (timedelta(seconds=w.cfg.lease_s),turn['id'])).fetchone()
                if not live['valid']:
                    raise TurnStopped('ai_timeout')
                if not w.coord.slot(resource, call_id, w.owner):
                    acquired = False
                else:
                    acquired = True
                    try:
                        inp,out=production.reserve(conn,turn,method,args,gateway)
                        production.circuit_enter(conn,resource,turn)
                        conn.execute("insert into ai_model_call(id,turn_id,resource,owner,task,input_reserved,output_reserved,trace_id) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                            (call_id,turn['id'],resource,w.owner,args[0] if method=='complete' else 'embedding',inp,out,(turn.get('context') or {}).get('trace_id')))
                        conn.execute("update ai_turn set model_started=true where id=%s", (turn["id"],))
                    except Exception:
                        w.coord.release_slot(resource, call_id)
                        raise
            if acquired:
                break
            time.sleep(0.1)
        call_ok=False;dispatched=False;result=None;started=time.monotonic()
        known_finished = True  # cancellation before dispatch cannot leave a remote invocation
        try:
            w.check(turn)
            try:
                known_finished = False
                kwargs = {'deadline': turn['deadline_at']} if isinstance(gateway, OllamaGateway) else {}
                dispatched=True
                result = getattr(gateway, method)(*args, **kwargs)
                known_finished = True;call_ok=True
                if expected and method=='complete' and isinstance(gateway,OllamaGateway):
                    name=gateway.hosted.model if hasattr(gateway,'hosted') else gateway.cfg.generator
                    ref=getattr(result,'model','')
                    if name in expected and ref != name+'@'+expected[name]:
                        raise TurnStopped('model_revision_changed')
                if method=='complete' and args[0] in ('grounded_answer','answer'):
                    w.progress(turn,'verifying')
                return result
            except ModelOutputTruncated as exc:
                known_finished = True
                result = exc.usage  # metadata only, no draft text
                raise TurnStopped('ai_output_truncated') from exc
            except ModelCallUncertain as exc:
                raise TurnStopped('ai_interrupted') from exc
            except GatewayError as exc:
                known_finished = True  # explicit validation/acknowledged provider rejection
                # Bypass pipeline's content-level GatewayError fallback: infrastructure has its own terminal state.
                raise TurnModelUnavailable("model_unavailable") from exc
            except Exception as exc:
                # An unexpected real-adapter failure cannot prove a remote call ended.
                known_finished = not isinstance(gateway, OllamaGateway)
                if known_finished:
                    raise TurnModelUnavailable('model_unavailable') from exc
                raise TurnStopped('ai_interrupted') from exc
        finally:
            # A local timeout/disconnect is NOT acknowledgement that remote generation stopped.
            with w.pool.connection() as conn:
                if dispatched:production.circuit_end(conn,resource,turn,call_ok)
                else:conn.execute('update ai_circuit set probe_turn=null,probe_until=null where resource=%s and probe_turn=%s',(resource,turn['id']))
                conn.execute('update ai_model_call set tokens_in=%s,tokens_out=%s,model_ref=%s,prompt_version=%s where id=%s',
                    (getattr(result,'tokens_in',None),getattr(result,'tokens_out',None),(f'{result.model}@{result.revision}' if method=='embed' and result is not None else getattr(result,'model',None)),getattr(result,'prompt_version',None),call_id))
                timing=getattr(result,'timings',None) or {}
                observed_turn={**turn,'_observed_model_call_id':str(call_id),'_observed_model_task':args[0] if method=='complete' else 'embedding'}
                production.span(conn,observed_turn,'model',(time.monotonic()-started)*1000,'ok' if call_ok else 'error',
                    {'tokens_in':getattr(result,'tokens_in',None),'tokens_out':getattr(result,'tokens_out',None),'cost':getattr(result,'cost',None),'gateway_invoked':dispatched,**timing})
                if method=='complete' and args[0] in ('answer','grounded_answer','grounded_repair','conditional_nli','evidence_verify','evidence_scope'):
                    production.span(conn,observed_turn,'verification' if args[0] in ('conditional_nli','evidence_verify','evidence_scope') else 'generation',(time.monotonic()-started)*1000,'ok' if call_ok else 'error')
                if known_finished:
                    conn.execute("update ai_model_call set ended_at=now(),quarantined=false where id=%s", (call_id,))
                else:
                    conn.execute("update ai_model_call set quarantined=true where id=%s", (call_id,))
            if known_finished:
                try:
                    w.coord.release_slot(resource, call_id)
                except redis.RedisError:
                    pass  # reconciliation removes confirmed released reservations


class ChatWorker:
    def __init__(self, pool, coord, cfg, gateway_factory):
        self.pool, self.coord, self.cfg, self.gateway_factory = pool, coord, cfg, gateway_factory
        self.owner = str(uuid.uuid4())
        self.stop = threading.Event()
        self.draining = False
        self.last_tick = 0.0
        self.executor = ThreadPoolExecutor(max_workers=cfg.active, thread_name_prefix="ai-turn")
        self.jobs = {}
        self.thread = threading.Thread(target=self.loop, name="ai-dispatch", daemon=False)

    def start(self):
        self.reconcile()
        self.last_tick = time.monotonic()
        self.thread.start()

    def healthy(self):
        return self.thread.is_alive() and time.monotonic() - self.last_tick < self.cfg.lease_s

    def close(self):
        self.draining = True
        # Keep heartbeats alive while existing turns finish, so another replica does not
        # mistake a graceful shutdown for a dead worker after one lease period.
        deadline = time.monotonic() + self.cfg.turn_s
        while self.thread.is_alive() and any(not f.done() for f in list(self.jobs.values())):
            if time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join()
        self.executor.shutdown(wait=True)

    @contextmanager
    def recovery_connection(self):
        with self.pool.connection() as conn:
            conn.execute("select pg_advisory_lock(%s)", (turns.RECOVERY_LOCK,))
            try:
                yield conn
            finally:
                if conn.info.transaction_status.name == "INERROR":
                    conn.rollback()
                conn.execute("select pg_advisory_unlock(%s)", (turns.RECOVERY_LOCK,))

    def reconcile(self):
        try:
            self._reconcile()
        except redis.RedisError:
            # Failures at any Redis command (not only enqueue) count durably.
            with self.recovery_connection() as conn:
                self.dispatch_failure(conn)
                conn.commit()

    def _reconcile(self):
        c, cfg = self.coord, self.cfg
        with self.recovery_connection() as conn:
            conn.execute("select pg_advisory_xact_lock(%s)", (turns.ADMISSION_LOCK,))
            expired = conn.execute("""select * from ai_turn where
                (status='queued' and queue_deadline <= now()) or
                (status='running' and (deadline_at <= now() or heartbeat_at < now() - %s::interval))
                order by seq for update""", (timedelta(seconds=cfg.lease_s),)).fetchall()
            for turn in expired:
                if turn['kind']=='evaluation':
                    # Private evaluations never re-enter Chat scheduling. A stale runner is
                    # fenced even when no provider call started; unknown calls stay reserved.
                    conn.execute("""update ai_turn set status=%s,owner=null,fence=fence+1,
                        finished_at=clock_timestamp(),error=%s where id=%s and status='running'""",
                        ('interrupted' if turn['model_started'] else 'failed',
                         Jsonb({'code':'evaluation_interrupted' if turn['model_started'] else 'evaluation_lease_expired',
                                'message_vi':'Private evaluation ended after lease expiry.'}),turn['id']))
                    conn.execute("update ai_model_call set quarantined=true where turn_id=%s and ended_at is null",(turn['id'],))
                    continue
                if (turn["status"] == "running" and not turn["model_started"]
                        and turn["queue_deadline"] > utcnow() and turn["deadline_at"] > utcnow()
                        and turn['attempt'] < cfg.worker_attempts):
                    conn.execute("update ai_turn set status='queued',owner=null,fence=fence+1,available_at=now()+%s where id=%s",
                                 (timedelta(seconds=min(2 ** turn['attempt'], 30)), turn["id"]))
                else:
                    status = "interrupted" if turn["model_started"] else "failed"
                    turns.failure(conn, turn["id"], status, "ai_interrupted" if turn["model_started"] else "ai_timeout",
                                  "Lượt AI bị gián đoạn." if turn["model_started"] else "Đã hết thời gian chờ AI.")
                    conn.execute("update ai_model_call set quarantined=true where turn_id=%s and ended_at is null",
                                 (turn["id"],))
            # Dependencies are explicit: a failed earlier answer cannot become silent context.
            conn.execute("""update ai_turn t set status='failed',finished_at=now(),
                error='{"code":"ai_dependency_failed","message_vi":"Câu hỏi trước chưa hoàn thành; hãy gửi lại."}'::jsonb
                from ai_turn previous where t.depends_on_turn=previous.id and t.status='queued'
                  and previous.status not in ('queued','running','completed')""")
            # Deadline decisions survive a Redis outage (including failure before epoch reads).
            conn.commit()
            try:
                epoch = c.epoch()
                rebuild = not epoch or c.r.get(c.key("ready")) != epoch
                if rebuild:
                    epoch = c.reset()
            except redis.RedisError:
                self.dispatch_failure(conn)
                conn.commit()
                return
            # Sync outbox and processing as one ordered publication pass. Idempotent after every crash window.
            active = conn.execute("select * from ai_turn where kind<>'evaluation' and status in ('queued','running') order by seq").fetchall()
            active_ids = {str(t['id']) for t in active}
            # Work is bounded by current activity, not the full lifetime history of all chat turns.
            for queue_key in ("queue", "processing"):
                key = c.key(queue_key)
                for tid in c.r.zrange(key, 0, -1):
                    if tid not in active_ids:
                        c.r.zrem(key, tid)
            for key in c.r.scan_iter(match=c.key("learner:*")):
                if c.r.get(key) not in active_ids:
                    c.r.delete(key)
            for turn in active:
                if turn["status"] == "queued":
                    c.r.zrem(c.key("processing"), str(turn["id"]))
                    retry = conn.execute('select * from ai_outbox where turn_id=%s', (turn['id'],)).fetchone()
                    if retry and retry['next_attempt_at'] > utcnow():
                        continue
                    try:
                        c.enqueue(turn)
                    except redis.RedisError:
                        self.dispatch_failure(conn, turn['id'])
                        conn.commit()
                        continue
                    conn.execute("update ai_outbox set attempts=0,last_error=null where turn_id=%s", (turn['id'],))
                    conn.execute("update ai_outbox set published_epoch=%s where turn_id=%s and published_epoch is distinct from %s",
                                 (epoch, turn["id"], epoch))
                elif turn["status"] == "running":
                    c.r.zrem(c.key("queue"), str(turn["id"]))
                    c.r.zadd(c.key("processing"), {str(turn["id"]): turn["heartbeat_at"].timestamp()})
                    c.r.set(c.learner_key(turn), str(turn["id"]))
            # Reconstruct GPU reservations even for deleted accounts; never infer a call stopped from a TTL.
            calls = conn.execute("select * from ai_model_call where ended_at is null").fetchall()
            reserved = {str(row["id"]) for row in calls}
            for key in c.r.scan_iter(match=c.key("slots:*")):
                for call_id in c.r.hkeys(key):
                    if call_id not in reserved:
                        c.r.hdel(key, call_id)
            for row in calls:
                c.r.hset(c.key("slots:" + row["resource"]), str(row["id"]), row["owner"])
            for row in conn.execute("select turn_id from ai_purge").fetchall():
                c.purge(row["turn_id"])
                c.r.zrem(c.key("queue"), str(row["turn_id"]))
                c.r.zrem(c.key("processing"), str(row["turn_id"]))
                conn.execute("delete from ai_purge where turn_id=%s", (row["turn_id"],))
            # Commit DB decisions before declaring the Redis epoch usable.
            conn.commit()
            c.r.set(c.key("ready"), epoch)

    def dispatch_failure(self, conn, turn_id=None):
        rows = conn.execute("""update ai_outbox o set attempts=attempts+1,last_error='redis_unavailable',
            next_attempt_at=now()+make_interval(secs=>least(30,power(2,least(attempts,5)))::int)
            from ai_turn t where o.turn_id=t.id and t.status='queued' and o.next_attempt_at<=now()
              and (%s::uuid is null or t.id=%s) returning o.turn_id,o.attempts""", (turn_id,turn_id)).fetchall()
        for row in rows:
            if row['attempts'] >= self.cfg.dispatch_attempts:
                turns.failure(conn, row['turn_id'], 'failed', 'ai_dispatch_failed', 'Không thể chuyển câu hỏi vào hàng đợi.')

    def claim_next(self):
        """Claim only eligible dependency heads under the shared DB/Redis admission lock."""
        with self.pool.connection() as conn:
            conn.execute("select pg_advisory_xact_lock(%s)", (turns.RECOVERY_LOCK,))
            conn.execute("select pg_advisory_xact_lock(%s)", (turns.ADMISSION_LOCK,))
            candidate = conn.execute("""select t.id from ai_turn t
                where t.status='queued' and t.available_at<=now() and t.queue_deadline>now()
                  and t.deadline_at>now()
                  and not exists(select 1 from ai_turn r where r.learner_id=t.learner_id and r.status='running')
                  and (t.depends_on_turn is null or exists(select 1 from ai_turn p
                       where p.id=t.depends_on_turn and p.status='completed'))
                order by t.seq limit 1 for update of t skip locked""").fetchone()
            tid = self.coord.claim(self.coord.epoch(), time.time(), candidate['id']) if candidate else None
            turn = conn.execute("""update ai_turn t set status='running',owner=%s,
                fence=fence+1,attempt=attempt+1,heartbeat_at=now(),
                context=case when session_id is not null then jsonb_set(jsonb_set(context,'{state_version}',
                    to_jsonb((select s.state_version from chat_session s where s.id=t.session_id))),
                    '{memory_revision}',to_jsonb((select l.memory_revision from learner l where l.id=t.learner_id))) else context end
                where id=%s and status='queued' returning *""", (self.owner, tid)).fetchone() if tid else None
        if turn:
            with self.pool.connection() as observed:
                first=observed.execute("select min(created_at) at from ai_turn_event where turn_id=%s and event='status'",(turn['id'],)).fetchone()['at']
                if first:production.span(observed,turn,'first_progress',max(0,(first-turn['created_at']).total_seconds()*1000))
                production.span(observed,turn,'queue',(turn['heartbeat_at']-turn['created_at']).total_seconds()*1000,
                    metadata={k:turn[k] for k in ('attempt','fence')})
        return turn

    def loop(self):
        while not self.stop.is_set():
            try:
                for tid, future in list(self.jobs.items()):
                    if future.done():
                        if future.exception():
                            log.warning("turn_worker_exception", extra={"turn_id": tid,
                                "error_type": type(future.exception()).__name__})
                        del self.jobs[tid]
                    else:
                        with self.pool.connection() as conn:
                            conn.execute("update ai_turn set heartbeat_at=now() where id=%s and owner=%s and status='running' and fence=%s",
                                         (tid, self.owner, future.turn_fence))
                self.reconcile()
                from app.chat import context_pack,memory_jobs
                if not self.jobs:
                    memory_jobs.once(self.pool.connection)
                    from app.chat import lifecycle,profile_cache
                    lifecycle.once(self.pool.connection,self.coord)
                    profile_cache.once(self.pool.connection)
                    if time.monotonic()-getattr(self,'_maintenance_at',0)>30:
                        with self.pool.connection() as maintenance:production.sweep(maintenance)
                        self._maintenance_at=time.monotonic()
                if context_pack.enabled() and not self.jobs:
                    context_pack.summary_once(self.pool.connection)
                self.last_tick = time.monotonic()
                if not self.draining and self.cfg.provider != "disabled" and len(self.jobs) < self.cfg.active:
                    turn = self.claim_next()
                    if turn:
                        if hasattr(self, "queue_wait_metric"):
                            self.queue_wait_metric.observe((turn['heartbeat_at'] - turn['created_at']).total_seconds())
                        future=self.executor.submit(self.run, turn)
                        future.turn_fence=turn["fence"]
                        self.jobs[str(turn["id"])] = future
            except Exception as exc:
                # Only the exception class is logged; SQL/provider exceptions may contain user data or URLs.
                log.warning("dispatch_unavailable", extra={"error_type": type(exc).__name__})
            self.stop.wait(0.2)

    def progress(self, turn, status):
        with self.pool.connection() as conn:
            turns.progress(conn,turn['id'],turn['fence'],status)

    def check(self, turn):
        with self.pool.connection() as conn:
            corpus.recheck(conn,turn['payload'].get('_corpus_version',turn['payload'].get('corpus_version',settings()['corpus_version'])),self.cfg.provider)
            if turn['learner_id'] is not None:
                turns.guard(conn, turn["learner_id"], utcnow())
                turn_context.recheck(conn, self.cfg, turn, self.gateway_factory())
            current = turns.get(conn, turn["id"])
            if not current or current["status"] != "running" or current["owner"] != self.owner or current["fence"] != turn["fence"]:
                raise TurnStopped("ai_cancelled")
            if current["deadline_at"] <= utcnow():
                raise TurnStopped("ai_timeout")

    @production.traced('router')
    def plan_route(self, turn):
        from app.chat import router, context_pack
        from app.chat.route_plan import safety
        from app.repo import dialogue
        if not router.enabled() or turn['kind']!='chat':return None
        gateway=self.gateway_factory()
        model=getattr(getattr(gateway,'hosted',None),'model',None) or getattr(getattr(gateway,'cfg',None),'generator',None)
        if model is None and os.environ.get('APP_ENV') in ('dev','test'):model=context_pack.config()['model']
        question=turn['payload']['text']
        with self.pool.connection() as conn:
            turn_context.recheck(conn,self.cfg,turn,gateway)
            session=chat.own_session(conn, turns.guard(conn,turn['learner_id'],utcnow())['pseudonym_id'],turn['session_id'])
            if session.get('question_id'):return None  # quiz flow remains unchanged
            if safety(question):
                return router.Decision(None,'declined','Nếu đây là tình huống đang xảy ra, hãy liên hệ ngay cơ sở cấp cứu hoặc nhân viên y tế gần nhất. Mình không tư vấn cho ca bệnh cụ thể.',{'gate':safety(question),'calls':0,'prompt_version':router.VERSION})
            if model is None:raise TurnStopped('context_tokenizer_model_unknown')
            pack=context_pack.build(conn,turn['learner_id'],turn['session_id'],question,
                tok=context_pack.tokenizer(model),before_seq=turn['seq'],system_prompt=router.system_for(question,context_pack.tokenizer(model)),
                output_reserve=router.config()['max_output_tokens'],
                context_window=min(getattr(getattr(gateway,'cfg',None),'context',None) or context_pack.config()['context_window'],router.config()['max_input_tokens']+router.config()['max_output_tokens']),
                cache=context_pack.DialogueCache(self.coord.r,self.coord.p),authorization_snapshot=turn['context']['consent'])
        turn['_session_limit']=context_pack.session_limit(pack)
        turn['_memory_source_ids']=list(pack.source_turn_ids)
        turn['_memory_note_ids']=list(pack.memory_note_ids)
        from app.chat.memory_teaching import preferences
        turn['_memory_teaching_hints'] = preferences(pack.data)
        # No database connection or transaction exists during Router model I/O.
        bounded={**turn,'deadline_at':min(turn['deadline_at'],utcnow()+timedelta(seconds=router.config()['timeout_s']))}
        from app.chat import coverage
        if coverage.enabled():turn['_generation_context']=pack.data
        try:decision=router.route(question,pack,context_pack.tokenizer(model),TurnGateway(self,bounded))
        except TurnStopped as exc:
            # A plan cut off by the output cap fails the same way every time: ask for a shorter question.
            if str(exc)=='ai_output_truncated' or str(exc.__cause__)=='hosted_output_truncated':
                raise ApiError(422,'context_budget_exceeded','Kế hoạch xử lý vượt giới hạn đầu ra.') from exc
            raise
        refs=decision.plan.referenced_turn_ids if decision.plan else [pack.reference_map[a] for a in (pack.data.get('cross_session_reference') or {}).get('sources',[]) if a in pack.reference_map]
        pending=(decision.trace.get('reference_facts') or {}).get('pending') or {}
        origin=pending.get('origin_turn_id')
        turn['_memory_dependency_ids']=list(dict.fromkeys([*refs,*([origin] if origin in pack.source_turn_ids else [])]))
        decision.trace.update(turn_id=str(turn['id']),original_question=question,
            prior_active_topic=pack.data.get('prior_active_topic'),memory_proposed_topic=pack.data.get('memory_proposed_topic'),
            pending_before=pack.data.get('pending_clarification'))
        turn['_router_trace']=decision.trace
        decision.trace['route_plan']=decision.plan.model_dump() if decision.plan else None
        decision.trace['personalization_used']=pack.data['policy']['personalization_allowed']
        decision.trace['memory_epoch']=pack.diagnostics['permission_epoch']
        self.check(turn)
        with self.pool.connection() as conn:
            turn_context.recheck(conn,self.cfg,turn,gateway)
            if decision.plan:
                from app.repo import long_term
                if not set(decision.plan.referenced_turn_ids)<=set(pack.source_turn_ids):
                    raise TurnStopped('route_reference_forbidden')
                originals=long_term.originals(conn,turn['learner_id'],turn['session_id'],decision.plan.referenced_turn_ids)
                if {str(r['id']) for r in originals}!=set(decision.plan.referenced_turn_ids):
                    raise TurnStopped('route_reference_forbidden')
                plan=decision.plan
                from app.chat.conversation_request import history_request
                operation=history_request(question) or {}
                assistant_quote=plan.intent=='recall_history' and operation.get('kind')=='assistant_exact'
                if not plan.retrieval_required and plan.intent=='recall_history' and not assistant_quote and not plan.needs_clarification:
                    decision.terminal='answered'
                    decision.text='Bạn đã hỏi:\n'+'\n'.join('- '+r['question'] for r in originals)
                    decision.trace['backend_path']='fast_history'
                if not plan.retrieval_required and (plan.intent=='reformat' or assistant_quote) and not plan.needs_clarification:
                    from app.chat.dialogue_memory import authorized_answer
                    _,auth=dialogue.scope(conn,turn['learner_id'],turn['session_id'])
                    if not turn['context']['consent']['grants']['personalization']['granted']:
                        auth['grants']['personalization']['granted']=False
                    if len(originals)!=1 or not authorized_answer(originals[0],auth):raise TurnStopped('route_reuse_source_invalid')
                    source=originals[0];cites=source['citations'] or []
                    from app.chat import grounded_answer
                    if grounded_answer.enabled():
                        checked=source.get('checked_answer') or {}
                        if (checked.get('verification_outcome')!='checked' or checked.get('content')!=source['answer']
                            or checked.get('corpus_release_id')!=turn['context']['corpus']['release_id']
                            or {c['passage_id'] for c in checked.get('citations',[])}!={c['passage_id'] for c in cites}):
                            raise TurnStopped('format_reuse_requires_checked_answer')
                    ids=[c['passage_id'] for c in cites]
                    if source['state']!='answered' or not source['claims_checked'] or not ids:raise TurnStopped('route_reuse_source_invalid')
                    corpus.scope(conn)
                    visible=conn.execute("""select id from passage where id=any(%s) and corpus_passage_visible(id)
                        and (%s::text is null or competency_code=any(select unnest(competency_codes) from module where id=%s))""",
                        (ids,session['module_id'],session['module_id'])).fetchall()
                    if {r['id'] for r in visible}!=set(ids):raise TurnStopped('route_reuse_source_invalid')
                    current_refs=corpus.source_references(conn,ids)
                    old_refs=source.get('source_references') or []
                    if source['corpus_version']!=turn['context']['corpus']['version'] or {r['passage_id']:r for r in old_refs}!={r['passage_id']:r for r in current_refs}:
                        raise TurnStopped('route_reuse_source_invalid')
                    if source.get('evidence_coverage'):
                        # Formatting copies verified claims only; keep the original coverage limitation.
                        turn['_evidence_coverage']={**source['evidence_coverage'],'calls':0,'reason':'revalidated_format_only'}
                    decision.terminal='answered'
                    # A deterministic presentation change retains every word/claim and citation.
                    decision.text=source['answer'] if assistant_quote else '\n'.join('- '+p for p in source['answer'].split('\n') if p.strip())
                    decision.reused={'citations':cites,'ids':ids,'claims_checked':source['claims_checked']}
                    if grounded_answer.enabled():
                        turn['_checked_answer']={**checked,'content':decision.text,'derived_from_turn':str(source['id']),'render_version':'deterministic-quote-v1' if assistant_quote else 'deterministic-format-v1'}
                        turn['_answer_verification']={'checked':True,'calls':[],'repair_rounds':0,'reason':'format_only_revalidated'}
                        decision.reused['notice']=source.get('notice')
                    decision.trace['backend_path']='fast_verified_quote' if assistant_quote else 'fast_verified_format'

            # Persist counters/config only, never private prompt/history/query contents in logs.
            conn.execute("update ai_turn set context=jsonb_set(context,'{router_trace}',%s) where id=%s and fence=%s and status='running'",
                         (Jsonb(decision.trace),turn['id'],turn['fence']))
        if decision.plan is None and decision.terminal is None:raise TurnStopped(decision.trace.get('error_code','route_invalid'))
        turn['_validated_aspect_ids']=[a.id for a in decision.plan.required_aspects] if decision.plan else []
        return decision

    @production.traced('reranking')
    def rank_evidence(self,turn,learner,pool,plan,tok,window,version,module_id,*,return_parts=False):
        self.progress(turn, 'reranking')
        from app.chat import evidence_policy,aspect_rerank,evidence_pack
        from app.repo import evidence
        cfg=evidence_policy.config()
        with self.pool.connection() as conn:
            turn_context.recheck(conn,self.cfg,turn,self.gateway_factory())
            hydrated=evidence.hydrate(conn,[c.passage.id for c in pool.candidates],version,module_id,
                max_depth=cfg['max_depth'],max_nodes=cfg['max_nodes'],max_links=cfg['max_links'])
        if not hydrated.roots:
            ranked=aspect_rerank.RankedPool([],{},True,'empty_candidates',0)
        else:
            bounded={**turn,'deadline_at':min(turn['deadline_at'],utcnow()+timedelta(seconds=cfg['timeout_s']))}
            ranked=aspect_rerank.run(hydrated,plan.required_aspects,plan.resolved_question,tok,TurnGateway(self,bounded),
                rrf_order=[c.passage.id for c in pool.candidates],context_window=window)
        self.check(turn)
        pack=evidence_pack.build(hydrated,ranked,plan.required_aspects,tok,
            token_limit=min(cfg['evidence_tokens'],max(1,window-1024)),count_limit=cfg['evidence_count'])
        if return_parts:return hydrated,ranked,pack
        admitted=evidence_pack.check_gate(pack)
        turn['_ranked_pool']={'schema':'ranked.pool.v1','ordered_ids':ranked.ordered_ids,'scores':ranked.scores,
            'slot_map':ranked.slot_map,'rerank_degraded':ranked.rerank_degraded,'reason':ranked.reason,
            'calls':ranked.calls,'model_usage':ranked.token_usage,'latency_ms':ranked.latency_ms,'prompt_version':ranked.prompt_version}
        turn['_evidence_pack']=pack.metadata()
        from app.chat.retrieval import Found
        return pack.found() if admitted else Found([]),None if admitted else pack.gate_status

    def recheck_evidence(self,conn,turn,gateway):
        turn_context.recheck(conn,self.cfg,turn,gateway)

    @production.traced('retrieval')
    def prepare_multi(self, turn, learner):
        from app.chat import multi_query,query_normalization,embedding_tokens,context_pack,retrieve_batch
        from app.repo import multi_retrieval
        decision=turn.get('_route_decision')
        if not decision or not decision.plan or not decision.plan.retrieval_required:
            raise TurnStopped('retrieval_route_plan_required')
        plan=decision.plan;gateway=self.gateway_factory();cfg=multi_query.config()
        model=getattr(getattr(gateway,'cfg',None),'embedding',None)
        generator=getattr(getattr(gateway,'hosted',None),'model',None) or getattr(getattr(gateway,'cfg',None),'generator',None)
        if model is None or generator is None:raise TurnStopped('retrieval_models_not_configured')
        etok=embedding_tokens.load(model);tok=context_pack.tokenizer(generator)
        queries=query_normalization.build(plan,etok,max_queries=cfg['max_queries'],per_query_tokens=cfg['query_tokens'],total_tokens=cfg['batch_tokens'])
        # Metadata probing and the single embedding batch are outside every DB transaction.
        revision=gateway.revisions(fresh=True)[model]
        version=turn['context']['corpus']['version']
        with self.pool.connection() as conn:
            turn_context.recheck(conn,self.cfg,turn,gateway)
            session=chat.own_session(conn,learner['pseudonym_id'],turn['session_id'])
            metadata=multi_retrieval.index_info(conn,model,revision,version,statement_ms=cfg['statement_ms'])
            if metadata['dimensions']!=etok.dimensions:raise TurnStopped('retrieval_embedding_dimension_mismatch')
        metadata['tokenizer_version']=etok.version
        window=getattr(gateway.cfg,'context',context_pack.config()['context_window'])
        pool=retrieve_batch.run(self.pool.connection,plan,queries,metadata,TurnGateway(self,turn).embed,tok,version,session['module_id'],
                               token_limit=min(cfg['candidate_tokens'],max(1,window-1024)),guard=lambda conn:turn_context.recheck(conn,self.cfg,turn,gateway))
        self.check(turn)
        from app.chat import coverage,evidence_stage
        if coverage.enabled():
            from app.chat import evidence_policy
            if not evidence_policy.enabled():raise TurnStopped('aspect_rerank_required_for_coverage')
            return evidence_stage.prepare(self,turn,learner,pool,plan,tok,window,version,session['module_id'],metadata,etok,gateway)
        found=pool.found();rr=rerank.cfg();gate=None
        from app.chat import evidence_policy
        use_aspect=evidence_policy.enabled()
        if use_aspect:
            found,gate=self.rank_evidence(turn,learner,pool,plan,tok,window,version,session['module_id'])
        if not use_aspect:
            # Stage 4 never replaces an evidence gate with a threshold on RRF.
            if pool.missing_slots:gate='required_aspect_candidates_missing'
            elif not rr['enabled']:raise TurnStopped('evidence_gate_disabled')
            elif tok.messages(rerank.PROMPT.read_text(),rerank.user_message(plan.resolved_question,found,rr['passage_chars']))>window-512:
                gate='rerank_context_budget_exceeded'
            from app.chat.retrieval import Found
            if gate:found=Found([])
            else:
                def classify(system,user):
                    data,_=pipeline._ask_model(TurnGateway(self,turn),'rerank',system,user)
                    return data
                ranked=rerank.apply(classify,plan.resolved_question,found)
                if ranked.failure:
                    raise TurnStopped('evidence_gate_unavailable')
                else:
                    found=ranked.found
                    if ranked.gated:gate='evidence_gate_rejected'
                    expected={(a.id,e) for a in plan.required_aspects if a.essential for e in a.entities}
                    kept={s for c in pool.candidates if c.passage.id in {p.id for p in found.passages} for s in c.slots}
                    if not ranked.gated and expected-kept:
                        found=Found([]);gate='rerank_dropped_required_slots'
        pending=[];prepared=None
        with self.pool.connection() as conn:
            turn_context.recheck(conn,self.cfg,turn,gateway)
            for kind,data in pipeline.prepare_answer(conn,plan.resolved_question,session['module_id'],turn['payload'].get('detail',False),
                    turn['payload'].get('clarifies_message_id') is not None,found=found,
                    learner_id=learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                    session_id=session['id'],topic_id=turn['payload'].get('topic_id'),
                    profile_kind=turn['payload'].get('profile_kind','lower'),expand_context=not use_aspect):
                if kind=='step':pending.append(('step',data))
                else:prepared=data
        if gate and prepared.outcome and prepared.outcome.state=='insufficient_evidence':
            if use_aspect and turn.get('_ranked_pool',{}).get('rerank_degraded'):
                prepared.outcome.text=pipeline.UNANSWERED_COPY
                prepared.outcome.notice='Rerank chưa được xác minh; chưa thể trả lời lúc này. Vui lòng thử lại.'
            else:prepared.outcome.notice='Chưa giữ đủ ứng viên cho mọi ý bắt buộc trong ngân sách; không trả lời thiếu ý âm thầm.'
        if use_aspect and prepared.outcome is None and {p.id for p in prepared.passages}!={e['passage_id'] for e in turn.get('_evidence_pack',{}).get('entries',[])}:
            prepared=pipeline.Prepared(pipeline.ChatOutcome('insufficient_evidence',pipeline.INSUFFICIENT_COPY,[],[],notice='Không thể giữ nguyên nhóm bảng/điều kiện/chú thích trong ngữ cảnh.'),prepared.steps)
            gate='atomic_evidence_context_budget'
            turn['_evidence_pack']['gate_status']='blocked_atomic_context_budget'
        if prepared.outcome is None and tok.messages(prepared.system,prepared.user)>window-768:
            prepared=pipeline.Prepared(pipeline.ChatOutcome('insufficient_evidence',pipeline.INSUFFICIENT_COPY,[],[],notice='Học liệu cần thiết vượt ngân sách ngữ cảnh của lượt này.'),prepared.steps)
            gate='generator_context_budget_exceeded'
        meta=pool.metadata();meta['downstream_gate']=gate;meta['after_rerank']=[p.id for p in found.passages]
        turn['_candidate_pool']=meta
        return prepared,pending,{'multi_query':True,'timing':pool.timing,'degraded':pool.degraded,'gate':gate}

    @production.traced('context')
    def prepare(self, conn, turn, learner):
        turn_context.recheck(conn, self.cfg, turn, self.gateway_factory())
        p = turn["payload"]
        if turn["kind"] == "chat":
            decision=turn.get('_route_decision')
            if decision and decision.terminal:
                reuse=decision.reused or {}
                return iter([('prepared',pipeline.Prepared(pipeline.ChatOutcome(decision.terminal,decision.text,reuse.get('citations',[]),reuse.get('ids',[]),claims_checked=reuse.get('claims_checked'),notice=reuse.get('notice')),[]))])
            from app.chat import context_pack
            if context_pack.enabled() and not decision:
                gateway=self.gateway_factory()
                model=getattr(getattr(gateway,'hosted',None),'model',None) or getattr(getattr(gateway,'cfg',None),'generator',None)
                if model is None and os.environ.get('APP_ENV') in ('dev','test'):
                    model=context_pack.config()['model']
                if model is None:
                    raise TurnStopped('context_tokenizer_model_unknown')
                pack=context_pack.build(conn,learner['id'],turn['session_id'],p['text'],
                    tok=context_pack.tokenizer(model),before_seq=turn['seq'],
                    context_window=getattr(getattr(gateway,'cfg',None),'context',None),
                    cache=context_pack.DialogueCache(self.coord.r,self.coord.p),authorization_snapshot=turn['context']['consent'])
                # Without Router this pack is diagnostic only, not model input.
                # Do not taint an independent question with every prior topic.
                # Persist metadata only; personal context text is not copied into the turn or logs.
                metadata={'state_status':pack.diagnostics['state_status'],'cache_status':pack.diagnostics['cache_status'],'token_count':pack.token_count,
                          'tokenizer_version':pack.tokenizer_version,'source_turn_ids':list(pack.source_turn_ids),
                          'permission_epoch':pack.diagnostics['permission_epoch']}
                metadata['personalization_allowed']=pack.data['policy']['personalization_allowed']
                turn['_memory_source_ids']=list(pack.source_turn_ids)
                conn.execute("update ai_turn set context=jsonb_set(context,'{memory_trace}',%s) where id=%s and fence=%s",
                             (Jsonb(metadata),turn['id'],turn['fence']))
            session = chat.own_session(conn, learner["pseudonym_id"], turn["session_id"])
            if not session:
                raise TurnStopped("ai_cancelled")
            if p.get('mode','auto') != 'auto' and not decision:
                from app.repo import dialogue
                from app.chat.dialogue_memory import authorized_answer
                last=conn.execute("select ai_turn_id from chat_message where session_id=%s and role='assistant' and state='answered' order by id desc limit 1",(session['id'],)).fetchone()
                source=str(last['ai_turn_id']) if last and last['ai_turn_id'] else None
                originals=dialogue.original(conn,learner['id'],session['id'],[source]) if source else []
                if not originals or not authorized_answer(originals[0],turn['context']['consent']):
                    return iter([('prepared',pipeline.Prepared(pipeline.ChatOutcome('insufficient_evidence',pipeline.INSUFFICIENT_COPY,[],[],notice='Nguồn hội thoại trước không còn được phép dùng làm ngữ cảnh.'),[]))])
                turn['_memory_dependency_ids']=[source]
                return pipeline.prepare_followup(conn,p['text'],p['mode'],session['id'],
                    learner_id=learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                    profile_kind=p.get('profile_kind','lower'))
            qid = session.get("question_id")
            if qid and not chat.has_answer(conn, session["id"]):
                question = content.approved_question(conn, qid)
                last = responses.last_for_question(conn, learner["id"], qid)
                if question:
                    return pipeline.prepare_quiz_chat(conn, question, last["chosen"] if last else None, p["text"],
                        learner_id=learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                        profile_kind=p.get('profile_kind','lower'))
            return pipeline.prepare_answer(conn, p["text"], session["module_id"], p.get("detail", False),
                                           p.get("clarifies_message_id") is not None, learner_id=learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                                           session_id=session['id'],topic_id=p.get('topic_id'),profile_kind=p.get('profile_kind','lower'))
        q = require_question(conn, p["question_id"])
        last = responses.last_for_question(conn, learner["id"], q["id"])
        if last is None:
            raise TurnStopped("not_answered")
        return pipeline.prepare_explain(conn, q, last["chosen"])

    def make_hint(self, turn):
        with self.pool.connection() as conn:
            learner = turns.guard(conn, turn["learner_id"], utcnow())
            q = require_question(conn, turn["payload"]["question_id"])
            if not (units.awaiting_answer(conn, learner["id"], q["id"]) or
                    practice.awaiting_answer(conn, learner["id"], q["id"])):
                raise TurnStopped("hint_unavailable")
            citations = content.citations_for(conn, q["source_passage_ids"])
            by_id = pipeline.get_passages(conn, q["source_passage_ids"])
            passages = [by_id[pid] for pid in q["source_passage_ids"] if pid in by_id]
        text, model = None, None
        if passages:
            model = TurnGateway(self, turn).complete("hint", hints._system(),
                [{"role": "user", "content": hints._user_message(q, passages)}], settings()["prompt_versions"]["hint"])
            reply = pipeline.parse_model_json(model.text) or {}
            if usable(reply.get("hint"), q["options"], q["stem"]):
                text = reply["hint"].strip()
        generated = text is not None
        text = text or (pointer(citations[0]) if citations else "Hãy đọc lại kỹ câu hỏi và từng phương án.")
        return pipeline.ChatOutcome("answered" if generated else "insufficient_evidence", text, citations,
                                    [p.id for p in passages], model), [], generated

    def index_corpus(self, turn):
        from app.repo import embeddings
        gateway = self.gateway_factory()
        if not isinstance(gateway, OllamaGateway) or turn['payload']['model'] != gateway.cfg.embedding:
            raise TurnStopped('index_model_not_configured')
        version = turn['payload']['corpus_version']
        revision = gateway.revisions()[gateway.cfg.embedding]
        with self.pool.connection() as conn:
            snapshot = embeddings.corpus(conn,version)
            previous = {r['passage_id']:r['content_hash'] for r in conn.execute(
                'select passage_id,content_hash from passage_embedding where model=%s and revision=%s and corpus_version=%s',
                (gateway.cfg.embedding,revision,version))}
        if not snapshot:
            raise TurnStopped('corpus_empty')
        pending = [r for r in snapshot if previous.get(r['id']) != r['content_hash']]
        for start in range(0,len(pending),32):
            self.check(turn)
            batch = pending[start:start+32]
            vectors = TurnGateway(self,turn).embed([r['context']+'\n'+r['text'] for r in batch])
            if vectors.revision != revision:
                raise TurnStopped('embedding_model_changed')
            self.check(turn)
            with self.pool.connection() as conn:
                # Fence before writing derived vectors as well as before terminal commit.
                current = conn.execute('select status,fence from ai_turn where id=%s for update',(turn['id'],)).fetchone()
                if not current or current['status']!='running' or current['fence']!=turn['fence']:
                    raise TurnStopped('ai_cancelled')
                embeddings.begin(conn,vectors.model,revision,version,len(vectors.vectors[0]))
                embeddings.store(conn,batch,vectors,version)
        self.check(turn)
        with self.pool.connection() as conn:
            current = conn.execute('select status,fence from ai_turn where id=%s for update',(turn['id'],)).fetchone()
            if not current or current['status']!='running' or current['fence']!=turn['fence']:
                raise TurnStopped('ai_cancelled')
            actual = embeddings.corpus(conn,version)
            if [(r['id'],r['content_hash']) for r in snapshot] != [(r['id'],r['content_hash']) for r in actual]:
                raise TurnStopped('corpus_changed_during_index')
            conn.execute('update embedding_index set completed_at=now() where model=%s and revision=%s and corpus_version=%s',
                         (gateway.cfg.embedding,revision,version))
            if not embeddings.ready(conn,gateway.cfg.embedding,revision,version):
                raise TurnStopped('retrieval_index_not_ready')
            result = {'passages':len(snapshot),'embedded':len(pending),'model':gateway.cfg.embedding,
                      'revision':revision,'corpus_version':version}
            conn.execute("update ai_turn set status='completed',finished_at=now(),result=%s where id=%s",(Jsonb(result),turn['id']))

    def run(self, turn):
        if corpus.evaluation_active() or turn.get("kind")=="evaluation":raise TurnStopped("evaluation_cannot_commit_chat")
        version=turn['payload'].get('_corpus_version',turn['payload'].get('corpus_version',settings()['corpus_version']))
        with corpus.pinned(version,index=turn['kind']=='index'):
            with production.stage(self,turn,'total'):
                self._run_pinned(turn)

    def _run_pinned(self, turn):
        prepared=None
        try:
            self.check(turn)
            self.progress(turn, 'context_resolving')
            if turn['kind'] == 'index':
                self.index_corpus(turn)
                return
            context = turn_context.TurnContext.from_turn(turn)
            generated = False
            retrieval_eval = None
            if turn["kind"] == "hint":
                outcome, steps, generated = self.make_hint(turn)
            else:
                from app.chat import grounded_answer,coverage,evidence_policy,multi_query
                if grounded_answer.enabled() and not (coverage.enabled() and evidence_policy.enabled() and multi_query.enabled()):
                    raise TurnStopped('grounded_answer_requires_evidence_pipeline')
                decision=self.plan_route(turn)
                if decision:
                    turn={**turn,'_route_decision':decision,'payload':dict(turn['payload'])}
                    if decision.plan and not decision.terminal:
                        # Stage 3 executes the validated resolved question through the existing
                        # single-query retriever. Multi-query execution belongs to Stage 4.
                        turn['payload']['text']=decision.plan.resolved_question
                from app.chat import multi_query
                use_multi=multi_query.enabled() and turn['kind']=='chat' and not (decision and decision.terminal)
                pending = []
                with self.pool.connection() as conn:
                    learner = turns.guard(conn, turn["learner_id"], utcnow())
                    prepared = None
                    if use_multi and chat.own_session(conn,learner['pseudonym_id'],turn['session_id']).get('question_id'):
                        use_multi=False  # Quiz tutoring remains on its existing pathway.
                    for kind, data in ([] if use_multi else self.prepare(conn, turn, learner)):
                        if kind == "step":
                            pending.append(("step", data))
                        else:
                            prepared = data
                if use_multi:
                    prepared,pending,retrieval_eval=self.prepare_multi(turn,learner)
                if not use_multi and self.cfg.provider in ('ollama', 'anthropic', 'google') and turn['kind'] == 'chat' and (turn['payload'].get('mode','auto') == 'auto' or turn.get('_route_decision')) and (
                        prepared.task == 'answer' or prepared.outcome and prepared.outcome.state == 'insufficient_evidence'):
                    from app.chat.normalise import normalise
                    from app.repo import embeddings
                    with self.pool.connection() as conn:
                        routing = (prepared.teaching or {}).get('routing', {})
                        search_text = routing.get('context_question', turn['payload']['text']) if routing.get('method') == 'followup' else turn['payload']['text']
                        normalised = normalise(search_text, content.glossary(conn))
                    self.progress(turn, 'retrieving')
                    # Query embedding is model I/O, outside every database context.
                    vector = TurnGateway(self, turn).embed([search_text])
                    self.check(turn)
                    rr = rerank.cfg()
                    with self.pool.connection() as conn:
                        session = chat.own_session(conn, learner['pseudonym_id'], turn['session_id'])
                        found = embeddings.search(conn, normalised, vector, turn['payload'].get('_corpus_version',settings()['corpus_version']),
                                                  session['module_id'], limit=rr['pool'] if rr['enabled'] else settings()['retrieval']['top_k'])
                    before_rerank = [p.id for p in found.passages]
                    rerank_model = None
                    rerank_failure = None
                    rerank_gated = False
                    if rr['enabled']:
                        # Rerank and the sufficiency gate are model I/O too: outside every database context.
                        gw = TurnGateway(self, turn)

                        def classify(system, user):
                            nonlocal rerank_model
                            data, result = pipeline._ask_model(gw, 'rerank', system, user)
                            rerank_model = result.model
                            return data

                        ranked = rerank.apply(classify, turn['payload']['text'], found)
                        found = ranked.found
                        rerank_failure, rerank_gated = ranked.failure, ranked.gated
                        self.check(turn)
                    retrieval_eval = {
                        "provider": self.cfg.provider, "embedding_model": vector.model, "embedding_revision": vector.revision,
                        "rerank": rr, "rerank_model": rerank_model, "rerank_failure": rerank_failure,
                        "rerank_gated": rerank_gated, "before_rerank": before_rerank,
                        "after_rerank": [p.id for p in found.passages],
                    }
                    with self.pool.connection() as conn:
                        pending = []
                        for kind, data in pipeline.prepare_answer(conn, turn['payload']['text'], session['module_id'],
                                turn['payload'].get('detail', False), turn['payload'].get('clarifies_message_id') is not None,
                                found=found, learner_id=learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                                session_id=session['id'],topic_id=turn['payload'].get('topic_id'),
                                profile_kind=turn['payload'].get('profile_kind','lower')):
                            if kind == 'step': pending.append(('step', data))
                            else: prepared = data
                from app.chat.memory_teaching import apply as apply_memory_teaching
                apply_memory_teaching(prepared, turn.get('_memory_teaching_hints', ()), turn['payload'])
                for event, data in pending:
                    self.coord.emit(turn["id"], event, data)
                outcome, steps = prepared.outcome, prepared.steps
                if outcome is None:
                    for kind, data in pipeline.generate(TurnGateway(self, turn), prepared):
                        if kind == "done":
                            outcome = data
                        else:
                            self.progress(turn, data) if kind == 'status' else None
            if prepared is not None and prepared.evidence_scope and prepared.evidence_scope.get('_trace'):turn['_scope_verification']=prepared.evidence_scope['_trace']
            if prepared is not None and prepared.grounded is not None:
                turn['_answer_verification']=prepared.grounded.get('_trace',{})
                if prepared.grounded.get('_checked'):turn['_checked_answer']=prepared.grounded['_checked']
                verification=turn['_answer_verification']
                if outcome.state!='answered' and verification.get('failure_category')=='technical':
                    code=('mandatory_nli_model_not_qualified' if verification.get('reason')=='mandatory_nli_model_not_qualified'
                          else 'answer_verification_unavailable')
                    raise TurnStopped(code)
            if turn.get('_evidence_coverage',{}).get('status')=='partial' and outcome.state=='answered' and not outcome.notice:
                outcome.notice='Chỉ trả lời các ý có căn cứ độc lập; những ý còn lại chưa đủ căn cứ.'
            self.check(turn)
            commit_started=time.monotonic()
            with self.pool.connection() as conn:
                conn.execute("set local lock_timeout='3s'")
                conn.execute("set local statement_timeout='5s'")
                corpus.recheck(conn,turn['payload'].get('_corpus_version',settings()['corpus_version']),self.cfg.provider,lock=True)
                learner = turns.guard(conn, turn["learner_id"], utcnow())
                turn_context.recheck(conn, self.cfg, turn, self.gateway_factory())
                if turn.get('_memory_source_ids'):
                    from app.repo import long_term
                    sources=long_term.originals(conn,turn['learner_id'],turn['session_id'],turn['_memory_source_ids'])
                    if {str(r['id']) for r in sources}!=set(turn['_memory_source_ids']):
                        raise TurnStopped('route_reference_forbidden')
                current = conn.execute("select * from ai_turn where id=%s for update", (turn["id"],)).fetchone()
                if not current or current["status"] != "running" or current["fence"] != turn["fence"] or current['owner'] != self.owner:
                    raise TurnStopped("ai_cancelled")
                live = conn.execute("select deadline_at>clock_timestamp() and heartbeat_at>clock_timestamp()-%s::interval as valid from ai_turn where id=%s",
                    (timedelta(seconds=self.cfg.lease_s),turn['id'])).fetchone()
                if not live['valid']:
                    raise TurnStopped('ai_timeout')
                if prepared is not None and prepared.grounded is not None and outcome.state=='answered':
                    checked=turn.get('_checked_answer') or {}
                    if (checked.get('verification_outcome')!='checked' or checked.get('content')!=outcome.text
                            or checked.get('citations')!=outcome.citations
                            or checked.get('corpus_release_id')!=turn['context']['corpus']['release_id']):
                        raise TurnStopped('checked_answer_invalid')
                production.recheck_budget(conn,turn)
                references = corpus.source_references(conn, [c['passage_id'] for c in outcome.citations])
                updated = conn.execute('update chat_session set state_version=state_version+1 where id=%s and state_version=%s returning id',
                                       (turn['session_id'], turn['context']['state_version'])).fetchone()
                if not updated:
                    raise TurnStopped('turn_state_changed')
                model = outcome.model
                # Not rewritten by app.privacy: its patterns match doses and section numbers (see there).
                steps_snapshot = trace.stored(steps)
                if retrieval_eval and os.environ.get("APP_ENV") in ("dev", "test"):
                    for step in steps_snapshot:
                        if step["kind"] == "search":
                            step["_retrieval_eval"] = retrieval_eval
                            break
                mid = chat.add_message(conn, turn["session_id"], "assistant", outcome.text, utcnow(),
                    state=outcome.state, answer_format="text", citations=outcome.citations,
                    retrieved_passage_ids=outcome.retrieved_ids, notice=outcome.notice, trace=steps_snapshot,
                    claims_checked=outcome.claims_checked, claims_removed=outcome.claims_removed,
                    clarify_options=outcome.clarify_options, searched=outcome.searched,
                    nearest_chapter=outcome.nearest_chapter, teaching=outcome.teaching, model_version=model.model if model else None,
                    prompt_version=model.prompt_version if model else None, corpus_version=turn['payload'].get('_corpus_version',settings()['corpus_version']),
                    latency_ms=model.latency_ms if model else None, tokens_in=model.tokens_in if model else None,
                    tokens_out=model.tokens_out if model else None, cost=model.cost if model else None)
                conn.execute("update chat_message set ai_turn_id=%s where id=%s", (turn["id"], mid))
                offers = []
                if turn["kind"] == "chat" and turn['context']['consent']['grants']['personalization']['granted']:
                    try:
                        with conn.transaction():
                            offers = suggestions.after_answer(conn, learner, mid, outcome, utcnow())
                    except Exception:
                        log.warning("suggestions_failed", extra={"turn_id": str(turn["id"])})
                answer = {"text": outcome.text, "citations": outcome.citations, "notice": outcome.notice, "format": "text"}
                final = {"turn_id": str(turn["id"]), "turn_status": "completed", "state": outcome.state,
                         'mode': turn['payload'].get('mode','auto'),
                         "message_id": mid, "format": "text", "trace_summary": _summary(outcome.citations,
                         outcome.claims_checked, outcome.claims_removed), "suggestions": offers,
                         "clarify_options": outcome.clarify_options, "searched": outcome.searched,
                         "nearest_chapter": outcome.nearest_chapter}
                if turn.get('_evidence_coverage'):
                    final['evidence_status']=turn['_evidence_coverage']['status']
                    final['evidence_coverage']=[{k:v for k,v in r.items() if k in ('aspect_id','status','evidence_ids','reason','independent')} for r in turn['_evidence_coverage']['aspects']]
                final['trace_id'] = context.trace_id
                if turn.get('_session_limit'):final['session_limit']=turn['_session_limit']
                if turn.get('_answer_verification'):
                    v=turn['_answer_verification']
                    final['answer_verification']={'checked':v.get('checked',False),'repair_rounds':v.get('repair_rounds',0),'model_calls':len(v.get('calls',[])),'reason':v.get('reason')}
                final['source_references'] = references
                result = {"answer": answer, "final": final,"_memory_source_turn_ids":turn.get("_memory_dependency_ids",[]),"_memory_note_ids":turn.get("_memory_note_ids",[])}
                if turn.get("_candidate_pool") is not None:result["_candidate_pool"]=turn["_candidate_pool"]
                for key in ("_ranked_pool","_evidence_pack","_evidence_coverage","_atomic_budget","_rescue","_scope_verification","_answer_verification","_checked_answer"):
                    if key in turn:result[key]=turn[key]
                decision=turn.get('_route_decision')
                if decision and decision.plan:
                    result['_route_plan']=decision.plan.model_dump()

                if turn["kind"] == "hint":
                    result["hint"] = {"text": outcome.text, "citations": outcome.citations, "generated": generated}
                conn.execute("update ai_turn set status='completed',finished_at=now(),result=%s where id=%s",
                             (Jsonb(result), turn["id"]))
                from app.chat import context_pack
                if turn['kind']=='chat' and (context_pack.enabled() or turn.get('_route_decision')):
                    gateway=self.gateway_factory()
                    model=getattr(getattr(gateway,'hosted',None),'model',None) or getattr(getattr(gateway,'cfg',None),'generator',None) or context_pack.config()['model']
                    observation=None
                    decision=turn.get('_route_decision')
                    if decision and decision.plan:
                        from app.chat.dialogue_memory import Observation
                        plan=decision.plan
                        # Structured entities have conversational provenance, never medical truth.
                        title=plan.resolved_entities[0].name if len(plan.resolved_entities)==1 and not plan.needs_clarification else None
                        from app.chat.planner_obligations import pending_observation
                        pending=pending_observation(plan,decision.trace,decision.text) if plan.needs_clarification else None
                        observation=Observation(topic=title,entities=tuple(e.name for e in plan.resolved_entities),
                            action=plan.topic_action,pending=pending,
                            entity_origin='learner_statement' if all(e.name.casefold() in plan.original_question.casefold() for e in plan.resolved_entities) else 'ai_claim',
                            scope='personalization' if decision.trace.get('personalization_used') else 'service')
                    if decision and decision.plan is None and decision.terminal=='needs_clarification':
                        from app.chat.dialogue_memory import Observation
                        from app.chat.planner_obligations import failed_router_pending
                        pending,action=failed_router_pending(decision.trace,decision.text)
                        observation=Observation(action=action,pending=pending,scope='personalization' if decision.trace.get('personalization_used') else 'service')
                    context_pack.record_completed(conn,learner['id'],turn['session_id'],turn['id'],context_pack.tokenizer(model),
                                                  authorization_snapshot=turn['context']['consent'],observation=observation)
                from app.chat import memory_jobs
                memory_jobs.enqueue(conn,turn)
                # Recheck DB time after inline state/memory work, before leaving the transaction.
                if not conn.execute('select deadline_at>clock_timestamp() as valid from ai_turn where id=%s',
                                    (turn['id'],)).fetchone()['valid']:
                    raise TurnStopped('ai_timeout')
            with self.pool.connection() as observed:
                production.span(observed,turn,'commit',(time.monotonic()-commit_started)*1000)
                production.span(observed,turn,'first_answer',(utcnow()-turn['created_at']).total_seconds()*1000)
            # Snapshot is durable before either terminal event. Readers can recover the commit/publish gap.
            try:
                self.coord.emit(turn["id"], "answer", answer)
                self.coord.emit(turn["id"], "final", final)
            except redis.RedisError:
                log.warning('terminal_cache_unavailable',extra={'turn_id':str(turn['id'])})
        except Exception as exc:
            code = exc.code if isinstance(exc, ApiError) else str(exc) if isinstance(exc, TurnStopped) else "ai_failed"
            # With no history in the prompt, only the question itself can be too long; a new conversation would not help.
            if code=='router_input_budget_exceeded' and not turn.get('_memory_source_ids'):code='context_budget_exceeded'
            session_full='Cuộc trò chuyện này đã quá dài nên mình không đọc đủ ngữ cảnh để trả lời. Hãy mở cuộc trò chuyện mới và nhắc lại ngắn gọn điều bạn cần hỏi.'
            message={
                'context_budget_exceeded':'Câu hỏi quá dài nên mình chưa xử lý được. Hãy rút gọn hoặc tách thành nhiều câu ngắn rồi gửi lại.',
                'router_input_budget_exceeded':session_full,
                'context_reference_budget_exceeded':session_full,
                'memory_changed':'Bộ nhớ đã thay đổi. Lượt cũ đã dừng; hãy gửi yêu cầu mới.',
                'route_invalid':'Chưa lập được kế hoạch xử lý hợp lệ. Bạn vui lòng nêu rõ đối tượng và nội dung muốn hỏi.',
                'semantic_task_conflict':'Kế hoạch xử lý mâu thuẫn với tác vụ đã xác định. Chưa thực hiện truy xuất hoặc thay đổi chủ đề.',
                'ambiguous_task':'Chưa xác định được bạn muốn thực hiện tác vụ gì. Bạn có thể nêu rõ cần giải thích, so sánh hay nhắc lại câu hỏi.',
                'route_reuse_source_invalid':'Câu trả lời trước chưa đủ điều kiện kiểm chứng để tái sử dụng. Bạn có thể yêu cầu giải thích lại bằng nguồn học liệu.',
                'sandbox_memory_pressure':'Máy đang thiếu bộ nhớ để chạy AI. Lượt xử lý đã dừng. Hãy chờ hoặc đóng bớt ứng dụng rồi thử lại.',
                'sandbox_resource_unverified':'Chưa kiểm tra được tài nguyên máy để tiếp tục chạy AI. Lượt xử lý đã dừng; hãy thử lại sau.',
                'mandatory_nli_model_not_qualified':'Chưa thể công bố câu trả lời vì chưa có model kiểm chứng NLI được thẩm định. Cần hoàn tất cấu hình kiểm chứng; gửi lại câu hỏi sẽ không khắc phục được lỗi này.'
            }.get(code,'Không thể hoàn thành lượt AI. Vui lòng thử lại.')
            with self.pool.connection() as conn:
                route_trace=turn.get('_router_trace')
                if route_trace is not None:
                    route_trace.update(error_code=code,terminal_status='failed',committed_state_version=None)
                    conn.execute("update ai_turn set context=jsonb_set(context,'{router_trace}',%s) where id=%s and fence=%s and status='running'",
                        (Jsonb(route_trace),turn['id'],turn['fence']))
                turns.failure(conn, turn["id"], 'interrupted' if code == 'ai_interrupted' else "failed", code, message, turn["fence"])
            log.warning("turn_failed", extra={"turn_id": str(turn["id"]),
                        "trace_id": (turn.get('context') or {}).get('trace_id'), "error_type": type(exc).__name__})
        finally:
            try:
                # An old worker may finish after this same turn was claimed with
                # a newer fence. Serialise with claim/recovery before touching
                # Redis, otherwise it could release the replacement's dispatch lease.
                with self.pool.connection() as conn:
                    conn.execute("select pg_advisory_xact_lock(%s)", (turns.RECOVERY_LOCK,))
                    current = turns.get(conn, turn["id"])
                    if current is None or current["fence"] == turn["fence"]:
                        self.coord.release(turn)
            except Exception:
                pass  # Reconciliation cleans stale dispatch state when dependencies recover.
