"""One bounded structured Router call, with no database held across provider I/O."""
from dataclasses import dataclass
from pathlib import Path
import json,os,time,re
from pydantic import ValidationError
from app.chat.route_plan import RoutePlan,validate,dependent,privacy_guard,safety,norm
from app.config import settings
from app.errors import ApiError

VERSION='router-v2'
PROMPT=Path(__file__).resolve().parents[1]/'prompts/router_v2.txt'

def config():return {'enabled':False,'max_output_tokens':768,'timeout_s':90,'retries':1,'max_input_tokens':3072,'query_token_budget':512,'max_queries':6,**settings().get('router',{})}
def enabled():return os.environ.get('PHASE_ROUTER_ENABLED','1' if config()['enabled'] else '0')=='1'
def system():
    if os.environ.get('PHASE_ROUTER_ARCHITECTURE') in ('compact','deterministic'):
        from app.chat.semantic_planner import SYSTEM
        return SYSTEM
    return (PROMPT.with_name('router_v3.txt') if os.environ.get('PHASE_ROUTER_PROMPT_VERSION')=='router-v3' else PROMPT).read_text()

def prompt_version():return 'router-v3' if os.environ.get('PHASE_ROUTER_PROMPT_VERSION')=='router-v3' else VERSION

def json_schema(context=None):
    if isinstance(context,dict) and context.get('_router_contract') in ('semantic-planner-v1','semantic-planner-v2','semantic-planner-v3'):
        from app.chat.semantic_planner import schema as compact_schema
        return compact_schema(context)
    schema=RoutePlan.model_json_schema()
    # Every field must be explicit for the small model: optional means nullable, not omitted.
    for obj in [schema,*schema.get('$defs',{}).values()]:
        if 'properties' in obj:obj['required']=list(obj['properties'])
    if isinstance(context,dict):
        topics=[t['id'] for t in context.get('relevant_topics',[]) if isinstance(t,dict) and isinstance(t.get('id'),str)]
        active=context.get('active_topic')
        if isinstance(active,dict) and isinstance(active.get('id'),str):topics.append(active['id'])
        schema['properties']['topic_id']={'enum':list(dict.fromkeys([None,*topics]))}
        views=context.get('recent_messages',[])+context.get('relevant_historical_turns',[])+(context.get('conversation_summary') or {}).get('entries',[])
        aliases=list(dict.fromkeys(v['turn'] for v in views if isinstance(v,dict) and isinstance(v.get('turn'),str)))
        for field in [schema['properties']['referenced_turn_ids'],schema['$defs']['Entity']['properties']['turn_ids']]:
            if aliases:field['items']={'type':'string','enum':aliases}
            else:field['maxItems']=0
    return schema

@dataclass
class Decision:
    plan: RoutePlan | None
    terminal: str | None
    text: str | None
    trace: dict
    reused: dict | None=None


def route(question,pack,tok,gateway):
    from app.chat.conversation_request import greeting
    if greeting(question):
        plan=RoutePlan(original_question=question,resolved_question=question,intent='greeting',
            topic_action='continue',retrieval_required=False,needs_clarification=False,proposed_path='fast',risk='low')
        return Decision(plan,'answered','Chào bạn! Bạn muốn trao đổi chủ đề nào?',
            {'calls':0,'backend_path':'greeting','prompt_version':prompt_version(),'pending_suspended':bool(pack.data.get('pending_clarification'))})
    cross=pack.data.get('cross_session_reference')
    if cross:
        gate=safety(question)
        privacy_guard(question)
        if gate:return Decision(None,'declined','Mình không tư vấn cho ca bệnh cụ thể.',{'calls':0,'gate':gate})
        if cross['status']=='consent_required':
            plan=RoutePlan(original_question=question,resolved_question=question,intent='clarification',
                topic_action='cancel',retrieval_required=False,needs_clarification=False,proposed_path='fast',risk='low')
            return Decision(plan,'declined','Cá nhân hóa đang tắt. Tôi không được phép sử dụng Memory từ các phiên trước. Bạn có thể bật lại trong Profile nếu muốn.',
                {'calls':0,'gate':'cross_session_consent_required','prompt_version':prompt_version()})
        if cross['status']=='not_found' and re.search(r'(?:tổng hợp|liệt kê|nhắc lại).*(?:chủ đề|câu hỏi)',question,re.I):
            plan=RoutePlan(original_question=question,resolved_question=question,intent='clarification',
                topic_action='cancel',retrieval_required=False,needs_clarification=False,proposed_path='fast',risk='low')
            return Decision(plan,'answered','Chưa có Memory liên phiên hợp lệ trong phạm vi được phép để tổng hợp.',
                {'calls':0,'backend_path':'cross_session_empty_history','prompt_version':prompt_version()})
        if cross['status'] not in ('resolved','list'):
            return Decision(None,'needs_clarification',
                'Bạn vui lòng nêu chủ đề hoặc thời điểm của cuộc hội thoại cần tìm. Memory liên phiên cần quyền cá nhân hóa hiện hành.',
                {'calls':0,'gate':'cross_session_'+cross['status'],'prompt_version':prompt_version(),
                 'cross_session_pending':{'question':question,'topics':cross.get('topics',[])}})
        if cross['status']=='list':
            from app.chat.reference_resolver import views
            selected=[v for v in views(pack) if v['turn'] in cross['sources']]
            return Decision(None,'answered','Các câu hỏi đã trao đổi trong phạm vi Memory được phép'+
                (' (danh sách có giới hạn)' if cross.get('selection_truncated') else '')+':\n'+
                '\n'.join('- '+v['question'] for v in selected),
                {'calls':0,'backend_path':'cross_session_user_history','prompt_version':prompt_version()})
    if os.environ.get("PHASE_ROUTER_ARCHITECTURE") in ("compact","deterministic"):
        from app.chat.semantic_planner import run
        return run(question,pack,tok,gateway,allow_deterministic=os.environ["PHASE_ROUTER_ARCHITECTURE"]=="deterministic")
    gate=safety(question)
    if gate:return Decision(None,'declined','Nếu đây là tình huống đang xảy ra, hãy liên hệ ngay cơ sở cấp cứu hoặc nhân viên y tế gần nhất. Mình không tư vấn cho ca bệnh cụ thể.',{'gate':gate,'calls':0,'prompt_version':prompt_version()})
    privacy_guard(question)
    prompt=system();user=pack.router_json()
    resolver_hint=None
    if os.environ.get('PHASE_ROUTER_RESOLVER_ENABLED')=='1':
        from app.chat.reference_resolver import resolve,ordinal_request,correction
        resolver_hint=resolve(question,pack)
        if ordinal_request(question) and not resolver_hint['certain']:
            return Decision(None,'needs_clarification','Bạn muốn nói đến lượt hỏi, chủ đề hoặc đối tượng nào?',{'calls':0,'prompt_version':prompt_version(),'resolver':resolver_hint,'gate':'unresolved_structural_reference'})
        resolver_hint['correction_scope']=correction(question)
        if resolver_hint['certain'] or resolver_hint['correction_scope']:
            user=json.dumps({**pack.data,'resolver_hint':resolver_hint},ensure_ascii=False,separators=(',',':'))
    input_limit=min(pack.token_limit,config()['max_input_tokens'])
    if tok.messages(prompt,user)>input_limit:raise ApiError(422,'router_input_budget_exceeded','Context vượt ngân sách Router.')
    topics={t['id'] for t in pack.data.get('relevant_topics',[])}
    active=pack.data.get('active_topic')
    if isinstance(active,dict):topics.add(active['id'])
    started=time.monotonic();attempts=0;invalid=0;enriched=False
    feedback='';metadata_repairs=[]
    for attempt in range(min(1,max(0,config()['retries']))+1):
        attempt_prompt=prompt+feedback
        if tok.messages(attempt_prompt,user)>input_limit:break
        attempts+=1
        result=gateway.complete('router',attempt_prompt,[{'role':'user','content':user}],prompt_version())
        # Output is bounded both at provider and independently here; never use truncated JSON.
        if tok.count(result.text)>config()['max_output_tokens']:
            invalid+=1;continue
        try:
            plan=RoutePlan.model_validate_json(result.text)
        except ValidationError:
            invalid+=1;feedback='\nREPAIR: Schema invalid. Return EVERY key with correct types, no extra keys.';continue
        for field in ('search_queries','rescue_queries'):
            unique={}
            for query in getattr(plan,field):
                key=norm(query.text)
                if key in unique:
                    unique[key]=unique[key].model_copy(update={'aspect_ids':list(dict.fromkeys(unique[key].aspect_ids+query.aspect_ids))})
                else:unique[key]=query
            setattr(plan,field,list(unique.values()))
        if len(plan.search_queries)>config()['max_queries'] or sum(tok.count(q.text) for q in plan.search_queries+plan.rescue_queries)>config()['query_token_budget']:
            invalid+=1;feedback='\nREPAIR: Query budget exceeded. Ask to narrow scope; never silently remove aspects.';continue
        # Pure reuse fields are output metadata, not new retrieval obligations.
        # Never clear them for a request adding knowledge; Worker still revalidates
        # consent/citations/source status before any formatted answer can be reused.
        from app.chat.route_plan import history_only,format_only
        pure=(plan.intent=='recall_history' and history_only(question)) or (plan.intent=='reformat' and format_only(question))
        if pure and not plan.retrieval_required:
            if plan.required_aspects or plan.search_queries or plan.rescue_queries:metadata_repairs.append('pure_reuse_metadata_cleared')
            plan=plan.model_copy(update={'required_aspects':[],'search_queries':[],'rescue_queries':[]})
        if plan.intent=='knowledge' and re.search(r'\bso sánh\b',question,re.I):
            metadata_repairs.append('explicit_comparison_task_compiled')
            plan=plan.model_copy(update={'intent':'compare'})
        # Aliases are opaque model inputs, never authorization tokens.
        mapping=pack.reference_map
        plan=plan.model_copy(update={'referenced_turn_ids':[mapping.get(i,i) for i in plan.referenced_turn_ids],
             'resolved_entities':[e.model_copy(update={'turn_ids':[mapping.get(i,i) for i in e.turn_ids]}) for e in plan.resolved_entities]})
        try:
            try:validate(plan,question,pack,allowed_topics=topics)
            except ApiError as exc:
                if exc.code!='route_resolved_entities_missing':raise
                # References/ownership allowlist and entity grounding have already passed.
                # Deterministically add those exact names; never invent a missing referent.
                plan=plan.model_copy(update={'resolved_question':plan.resolved_question+' Đối tượng: '+', '.join(e.name for e in plan.resolved_entities)+'.'})
                validate(plan,question,pack,allowed_topics=topics)
                enriched=True
        except ApiError as exc:
            # No retry or fallback on authorization/privacy/safety violations.
            if exc.code in ('route_privacy_blocked','route_reference_forbidden','route_safety_blocked'):raise
            detail={'route_history_reference_required':'recall_history requires a referenced visible turn. With empty history, an explicit standalone medical question has intent=knowledge; do not invent turn IDs.',
                    'route_aspect_cycle':'Comparisons do not require mutual dependencies. Use depends_on=[] for independent aspects; no cycles.',
                    'route_aspect_invalid':'Every aspect entity must be listed in resolved_entities with grounded turn aliases.',
                    'route_reference_unresolved':'Populate referenced_turn_ids and entity.turn_ids from visible T aliases; resolve exactly the requested ordinal/object.'}.get(exc.code,'')
            invalid+=1;feedback='\nREPAIR: '+exc.code+'. '+detail+' topic_id must be null unless copied exactly from an input topic ID; never use a title or T alias there. Include grounded turn aliases, entities, all aspects and mapped queries. Knowledge/history requires retrieval=true.';continue
        # Conservative backend overrides: a model cannot request unsafe shortcuts.
        if plan.intent=='clinical_red_flag':return Decision(plan,'declined','Hãy liên hệ nhân viên y tế nếu đây là tình huống thực tế.',_trace(attempts,invalid,started,result))
        if plan.needs_clarification:return Decision(plan,'needs_clarification',plan.clarification_question,_trace(attempts,invalid,started,result))
        if plan.intent=='greeting':return Decision(plan,'answered','Chào bạn! Bạn muốn học nội dung nào?',_trace(attempts,invalid,started,result))
        if plan.intent=='out_of_scope':return Decision(plan,'declined','Mình hỗ trợ học tập trong phạm vi học liệu của học phần.',_trace(attempts,invalid,started,result))
        trace=_trace(attempts,invalid,started,result)
        trace['grounded_reference_enrichment']=enriched
        trace['metadata_repairs']=metadata_repairs
        trace['resolver']=resolver_hint
        trace['backend_path']='deep' if plan.intent=='compare' or len(plan.required_aspects)>1 or plan.risk=='high' else 'standard'
        return Decision(plan,None,None,trace)
    # Fail closed: no lexical heuristic guesses a missing referent, and no malformed
    # plan bypasses validation by falling back to raw retrieval.
    return Decision(None,'needs_clarification' if dependent(question) else None,
                    'Bạn vui lòng nêu rõ đối tượng và nội dung muốn hỏi?' if dependent(question) else None,
                    {'calls':attempts,'invalid_outputs':invalid,'prompt_version':prompt_version(),'failure':'route_invalid',
                     'latency_ms':int((time.monotonic()-started)*1000)})


def _trace(calls,invalid,started,result):
    return {'calls':calls,'invalid_outputs':invalid,'prompt_version':prompt_version(),'model':result.model,
            'tokens_in':result.tokens_in,'tokens_out':result.tokens_out,
            'latency_ms':int((time.monotonic()-started)*1000)}
