"""Service Topic Memory. Conversation is provenance, never a medical evidence store."""
from dataclasses import dataclass, field
import hashlib
import json
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from app.errors import ApiError
from app.privacy import clean
from app.repo import dialogue

SCHEMA_VERSION=1
MAX_TOPICS=32
MAX_ENTITIES=16


def canonical(text):
    return ' '.join(unicodedata.normalize('NFC',text).casefold().split()).strip(' .?!:')


def topic_id(title):
    return 'topic:'+hashlib.sha256(canonical(title).encode()).hexdigest()[:24]


class Topic(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id: str
    title: str
    aliases: list[str]=Field(default_factory=list,max_length=8)
    entities: list[dict]=Field(default_factory=list,max_length=MAX_ENTITIES)
    first_turn_id: str
    turn_ids: list[str]=Field(default_factory=list,max_length=16)
    replaced_by: str | None=None
    permission_scope: str='service'


class DialogueState(BaseModel):
    model_config=ConfigDict(extra='forbid')
    schema_version: int=1
    session_id: int
    state_version: int
    permission_epoch: int
    active_topic: str | None=None
    recent_topics: list[str]=Field(default_factory=list,max_length=16)
    topics: list[Topic]=Field(default_factory=list,max_length=MAX_TOPICS)
    referenced_turn_ids: list[str]=Field(default_factory=list,max_length=16)
    focus_entities: list[dict]=Field(default_factory=list,max_length=MAX_ENTITIES)
    last_committed_turn: str | None=None
    pending_clarification: dict | None=None
    summary_version: int=0
    source_references: list[dict]=Field(default_factory=list,max_length=32)
    provenance: dict=Field(default_factory=lambda:{'scope':'service','method':'original-turn-replay-v1'})


@dataclass(frozen=True)
class Observation:
    """Backend annotation seam for Stage 3; not a new request field or LLM permission."""
    topic: str | None=None
    aliases: tuple[str,...]=()
    entities: tuple[str,...]=()
    action: str='continue'
    pending: dict | None=None
    # Entity names are conversational referents, even when a cited answer supplied them.
    entity_origin: str='learner_statement'
    scope: str='service'

    def __post_init__(self):
        if self.topic is not None and (not isinstance(self.topic,str) or not self.topic.strip() or len(self.topic)>200):
            raise ValueError('invalid topic')
        for values,limit in ((self.aliases,8),(self.entities,MAX_ENTITIES)):
            if not isinstance(values,(list,tuple)) or len(values)>limit or any(not isinstance(v,str) or not v.strip() or len(v)>200 for v in values):
                raise ValueError('invalid topic referents')
        if self.pending is not None and not isinstance(self.pending,dict):raise ValueError('invalid pending state')
        if self.scope not in ('service','personalization'):raise ValueError('invalid permission scope')

    def data(self):
        return {'topic':self.topic,'aliases':list(self.aliases),'entities':list(self.entities),
                'action':self.action,'pending':self.pending,'entity_origin':self.entity_origin,'scope':self.scope}


ORDINALS={'đầu tiên':1,'thứ nhất':1,'thứ hai':2,'thứ ba':3,'thứ tư':4,'thứ năm':5}


def ordinal(question, noun):
    from app.chat.ordinals import read
    return read(question,noun)['value']


def infer(question, state, registry):
    """Only explicit language patterns; semantic reference resolution belongs to Stage 3."""
    q=clean(question).strip(); low=canonical(q)
    def known(title):
        return next((t.title for t in registry.values() if canonical(title) in t.aliases),title)
    switch=re.search(r'\b(?:chuyển sang|đổi sang)\s+(.+)',q,re.I)
    if switch:return Observation(known(switch[1].strip(' .?!')),action='switch')
    if re.match(r'^(?:thôi|hủy|huỷ|bỏ câu hỏi)(?:\s|[.!?]|$)',low):return Observation(action='cancel')
    correction=re.search(r'(?:tôi nhầm[, ]*|ý tôi là|đính chính[: ]+).*?(?:ý tôi là\s+)?(.+)',q,re.I)
    if correction:
        from app.chat.reference_resolver import correction as correction_scope
        scoped=correction_scope(q)
        replacement=scoped['replacement'] if scoped else re.sub(r'^(?:ý tôi là\s*)','',correction[1],flags=re.I).strip(' .?!,')
        current=registry.get(state.active_topic)
        title=('ngộ độc '+replacement if current and canonical(current.title).startswith('ngộ độc ') else replacement)
        return Observation(title,entities=(replacement,),action='correct')
    target=ordinal(q,'bệnh') or ordinal(q,'chủ đề')
    if target and target<=len(registry):
        chosen=list(registry.values())[target-1]
        if chosen.replaced_by and chosen.replaced_by in registry:chosen=registry[chosen.replaced_by]
        return Observation(chosen.title,action='return')
    match=re.match(r'^(?:giải thích\s+)?(.+?)\s+(?:là gì|có những mức độ nào|có các mức độ nào)\??$',q,re.I)
    if match and canonical(match[1]) not in ('nó','bệnh đó','bệnh này','trường hợp đó','khái niệm đó','mức độ đó'):
        return Observation(known(match[1].strip()),action='switch')
    match=re.match(r'^giải thích\s+(ngộ độc\s+.+?)[.!?]?$',q,re.I)
    if match:return Observation(known(match[1]),action='switch')
    if state.pending_clarification:
        options=state.pending_clarification.get('options',[])
        matched=next((o for o in options if canonical(o.get('query',o.get('label_vi','')))==low),None)
        return Observation(action='clarification_resolved' if matched else 'clarification_partial')
    return Observation()


def new_state(session):
    return DialogueState(session_id=session['id'],state_version=session['state_version'],permission_epoch=session['context_epoch'])


def authorized_answer(row, authorization):
    prior=(row.get('context') or {}).get('consent',{}).get('grants',{}).get('personalization',{})
    if not prior.get('granted'):return True
    current=authorization['grants']['personalization']
    return current['granted'] and current==prior


def replay(session, rows, authorization):
    state=new_state(session); registry={}
    for row in rows:
        saved=row.get('observation')
        try:obs=Observation(**saved) if isinstance(saved,dict) else infer(row['question'],state,registry)
        except (TypeError,ValueError):raise ApiError(409,'context_observation_invalid','Không khôi phục được annotation của lượt cũ.')
        apply(state,registry,row,obs,authorization)
    return state,registry


def apply(state, registry, row, obs, authorization):
    tid=str(row['id']);active=registry.get(state.active_topic)
    source_personal=(row.get('context') or {}).get('consent',{}).get('grants',{}).get('personalization',{}).get('granted',False)
    if obs.scope=='personalization' and not (source_personal and authorization['grants']['personalization']['granted'] and authorized_answer(row,authorization)):
        # Reconstruct from the still-authorized original service question, never private derived labels.
        obs=infer(row['question'],state,registry)
    if obs.action not in ('continue','switch','correct','return','cancel','clarify','clarification_partial','clarification_resolved'):
        raise ApiError(422,'context_observation_invalid','Thao tác Memory không hợp lệ.')
    if obs.topic:
        title=clean(obs.topic).strip()[:200]
        ident=topic_id(title)
        aliases=list(dict.fromkeys([canonical(title),*[canonical(clean(a)) for a in obs.aliases]]))[:8]
        for topic in registry.values():
            if topic.id!=ident and set(topic.aliases)&set(aliases):
                raise ApiError(409,'context_alias_conflict','Alias không được tự động gộp hai chủ đề khác nhau.')
        if ident not in registry:
            registry[ident]=Topic(id=ident,title=title,aliases=aliases,first_turn_id=tid,permission_scope=obs.scope)
        topic=registry[ident]
        if obs.action=='correct' and active and active.id!=ident:active.replaced_by=ident
        state.active_topic=ident
        if active is None or active.id!=ident:state.focus_entities=[]
        if obs.action in ('switch','correct','return'):state.pending_clarification=None
        active=topic
    if active:
        active.turn_ids=list(dict.fromkeys([*active.turn_ids,tid]))[-16:]
        authorized_entities=(obs.entity_origin not in ('ai_claim','corpus_supported') or authorized_answer(row,authorization))
        if obs.entity_origin in ('learning_preference','assessment_evidence'):
            authorized_entities=authorization['grants']['personalization']['granted'] and authorized_answer(row,authorization)
        if obs.entities and authorized_entities:
            origin=obs.entity_origin if obs.entity_origin in ('learner_statement','ai_claim','corpus_supported','known_incorrect','learning_preference','assessment_evidence') else 'learner_statement'
            # A context annotation cannot promote a claim to corpus truth.
            origin='ai_claim' if origin=='corpus_supported' and not (row.get('claims_checked') and row.get('citations')) else origin
            active.entities=[{'name':clean(e)[:200],'origin':origin,'source_turn_id':tid,
                              'medical_evidence':False} for e in obs.entities[:MAX_ENTITIES]]
            state.focus_entities=[]
        elif obs.entities:
            active.entities=[]
            state.focus_entities=[]
        entity_n=ordinal(row['question'],'mức độ')
        if entity_n:state.focus_entities=active.entities[entity_n-1:entity_n]
        state.recent_topics=list(dict.fromkeys([state.active_topic,*state.recent_topics]))[:16]
    if obs.action=='cancel':state.pending_clarification=None
    elif obs.action=='clarification_resolved':state.pending_clarification=None
    elif obs.action=='clarification_partial' and state.pending_clarification:
        pending={**state.pending_clarification}
        pending['partial_answers']=[*pending.get('partial_answers',[]),clean(row['question'])[:400]][-4:]
        pending['attempts']=pending.get('attempts',0)+1
        state.pending_clarification=pending if pending['attempts']<4 else None
    if obs.action=='clarification_partial' and state.pending_clarification is None:
        return _finish_observation(state,row,tid,registry)
    if row.get('state')=='needs_clarification' or obs.action=='clarify':
        if obs.action=='clarification_partial' and state.pending_clarification:
            supplied=obs.pending or {}
            current=state.pending_clarification
            if supplied.get('origin_turn_id') and supplied['origin_turn_id']!=current['origin_turn_id']:
                raise ApiError(409,'context_pending_reference_invalid','Pending không thuộc lượt gốc hiện hành.')
            # A continuation may remove satisfied slots, never add an untrusted one.
            if 'required_slots' in supplied:
                if not set(supplied['required_slots'])<=set(current.get('required_slots',[])):
                    raise ApiError(409,'context_pending_slots_invalid','Không được mở rộng pending slots ở partial answer.')
                current['required_slots']=supplied['required_slots']
            if 'slot_values' in supplied:
                values=supplied['slot_values']
                if supplied.get('slot_version')!=1 or not isinstance(values,dict) or set(values)-{'reference','task'}:
                    raise ApiError(409,'context_pending_slots_invalid','Slot values không hợp lệ.')
                import copy
                values=copy.deepcopy(values)
                for key,value in values.items():
                    if not isinstance(value,dict):raise ApiError(409,'context_pending_slots_invalid','Slot value không hợp lệ.')
                    if not value.get('author_turn_id'):value['author_turn_id']=tid
                current['slot_values']=values;current['slot_version']=1
            return _finish_observation(state,row,tid,registry)

        pending=obs.pending or {}
        state.pending_clarification={'origin_turn_id':tid,'original_question':clean(row['question'])[:2000],
            'topic_id':state.active_topic,'options':pending.get('options',[])[:8] if authorized_answer(row,authorization) else [],
            'required_slots':pending.get('required_slots',[])[:8] if authorized_answer(row,authorization) else [],
            'needs_reclarification':not authorized_answer(row,authorization),'partial_answers':[],'attempts':0}
        cross=pending.get('cross_session')
        if cross and authorized_answer(row,authorization) and isinstance(cross,dict) and cross.get('question')==row['question']:
            state.pending_clarification['cross_session']={'question':clean(row['question'])[:2000],
                'topics':[clean(t) for t in cross.get('topics',[]) if isinstance(t,str) and 0<len(t)<=200][:8]}
    _finish_observation(state,row,tid,registry)

def _finish_observation(state,row,tid,registry):
    state.last_committed_turn=tid
    state.referenced_turn_ids=list(dict.fromkeys([*state.referenced_turn_ids,tid]))[-16:]
    state.source_references=[dict(r,needs_revalidation=True) for r in (row.get('source_references') or [])[:32]]
    # Retain only a bounded hot set. The authoritative cold catalogue preserves first/ordinal topics.
    selected=[registry[k] for k in state.recent_topics if k in registry]
    state.topics=selected[:MAX_TOPICS]


def recover(conn, learner_id, session_id, *, before_seq=None, cache=None, authorization_snapshot=None):
    session,authorization=dialogue.scope(conn,learner_id,session_id)
    restricted=False
    if authorization_snapshot is not None:
        from app.repo import consent
        consent.recheck(conn,learner_id,authorization_snapshot)
        if not authorization_snapshot['grants']['personalization']['granted'] and authorization['grants']['personalization']['granted']:
            authorization={**authorization,'grants':{**authorization['grants'],
                'personalization':authorization_snapshot['grants']['personalization']}}
            restricted=True
    rows=dialogue.catalogue(conn,learner_id,session_id,before_seq=before_seq)
    stored=dialogue.state(conn,session_id);status='absent'
    if stored:
        try:
            parsed=DialogueState.model_validate(stored['data'])
            if stored['schema_version']!=SCHEMA_VERSION or parsed.schema_version!=SCHEMA_VERSION:status='invalid_schema'
            elif stored['permission_epoch']!=session['context_epoch'] or parsed.permission_epoch!=session['context_epoch']:status='revoked_scope'
            elif (stored['state_version']!=session['state_version'] or parsed.state_version!=session['state_version']
                  or parsed.last_committed_turn!=(str(rows[-1]['id']) if rows else None)):status='stale'
            elif parsed.session_id!=session_id:status='invalid_schema'
            else:status='valid'
        except (ValidationError,TypeError,ValueError):status='invalid_schema'
    # Rebuild a bounded registry from original committed annotations, never from cached summaries.
    state,registry=replay(session,rows,authorization)
    summary=dialogue.latest_summary(conn,session_id,session['context_epoch'])
    state.summary_version=summary['version'] if summary else 0
    if status=='valid' and stored['data']!=state.model_dump():status='stale'
    if status!='valid' and not restricted:dialogue.save_state(conn,session,state.model_dump(),stored['state_version'] if stored else None)
    if restricted:status='restricted_turn_scope'
    cache_status='not_used'
    if cache is not None:
        from app.repo.memory_control import revision
        key=f"dialogue:v1:{learner_id}:{session_id}:{session['state_version']}-{revision(conn,learner_id)}:{session['context_epoch']}:{int(authorization['grants']['personalization']['granted'])}"
        try:
            value=cache.get(key)
            encoded=json.dumps(state.model_dump(),ensure_ascii=False,sort_keys=True)
            cache_status='hit' if value==encoded else 'miss'
            if cache_status=='miss':cache.setex(key,300,encoded)
        except Exception:cache_status='unavailable'
    return session,authorization,state,registry,rows,summary,{'state_status':status,'cache_status':cache_status}
