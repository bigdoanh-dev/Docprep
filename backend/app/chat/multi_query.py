"""Aspect-preserving CandidatePool. RRF is a ranking signal, never medical evidence."""
from dataclasses import dataclass,field
import os,json,hashlib,time,math
from app.config import settings
from app.errors import ApiError
from app.chat.query_normalization import forms,phrase,folded
from app.chat.normalise import normalise,tokens,STOPWORDS
from app.chat.retrieval import Found,_passage


def config():return {'enabled':False,'branch_k':30,'candidate_count':12,'candidate_tokens':2304,'per_slot':1,
                     'query_tokens':128,'batch_tokens':512,'max_queries':6,'statement_ms':5000,
                     'fts_fallback':True,'fusion':'quota','rrf_k':60,**settings().get('multi_retrieval',{})}
def enabled():return os.environ.get('PHASE_MULTI_RETRIEVAL_ENABLED','1' if config()['enabled'] else '0')=='1'

@dataclass(frozen=True)
class Hit:
    query_id: str
    aspect_ids: tuple[str,...]
    fts_rank: int | None
    vector_rank: int | None
    fusion_score: float
    cosine: float | None

@dataclass
class Candidate:
    passage: object
    release_id: str | None
    hits: list[Hit]
    slots: tuple[tuple[str,str],...]
    score: float
    rank_score: float | None=None
    source_reference: dict=field(default_factory=dict)
    linked_hint: bool=False

@dataclass
class CandidatePool:
    candidates: list[Candidate]
    missing_slots: list[tuple[str,str]]
    token_count: int
    token_limit: int
    degraded: str | None
    timing: dict
    configuration_version: str
    queries: list=field(default_factory=list)
    embedding_spec: dict=field(default_factory=dict)
    fusion_strategy: str='quota'

    def found(self):return Found([c.passage for c in self.candidates])
    def metadata(self):
        return {'schema':'candidate.pool.v1','configuration_version':self.configuration_version,'embedding':self.embedding_spec,'degraded':self.degraded,
          'missing_slots':[list(s) for s in self.missing_slots],'token_count':self.token_count,'token_limit':self.token_limit,'timing':self.timing,
          'score_is_probability':False,'fusion_strategy':self.fusion_strategy,'queries':[{'id':q.id,'original':q.original,'expanded':q.expanded,'aspect_ids':list(q.aspect_ids),
                      'dictionary_version':q.dictionary_version,'dictionary_hash':q.dictionary_hash} for q in self.queries],
          'candidates':[{'passage_id':c.passage.id,'release_id':c.release_id,'source_reference':c.source_reference,'linked_hint':c.linked_hint,'supported_slots':[list(s) for s in c.slots],
             'fusion_score':c.rank_score if c.rank_score is not None else c.score,'best_query_rrf_score':c.score,'hits':[{'query_id':h.query_id,'aspect_ids':list(h.aspect_ids),'fts_rank':h.fts_rank,
                 'vector_rank':h.vector_rank,'fusion_score':h.fusion_score,'cosine':h.cosine} for h in c.hits]} for c in self.candidates]}


def _supports(row,aspect,entity):
    hay=' '.join(str(row.get(k) or '') for k in ('text','context','document_title','chapter','section'))
    if not any(phrase(hay,v) for v in forms(entity)):return False
    desc=aspect.description
    for v in forms(entity):
        import re
        desc=re.sub(re.escape(v),' ',desc,flags=re.I)
    generic={'kien','thuc','khai','niem','tong','quan','noi','dung','hoc','tap','ve','cua','cho','cac','va','the','nao','thong','tin'}
    needed=[t for t in tokens(folded(desc)) if t not in STOPWORDS and t not in generic]
    if not needed:return True
    # Known aspect phrases get reviewed additive aliases; no LLM-based admission.
    axes=('dấu hiệu cảnh báo','chống chỉ định','kháng thuốc','liều dùng','biến chứng','triệu chứng','phòng bệnh','chẩn đoán','điều trị')
    for axis in axes:
        if phrase(desc,axis):return any(phrase(hay,v) for v in forms(axis))
    return sum(phrase(hay,t) for t in set(needed))>=max(1,math.ceil(.6*len(set(needed))))


def fuse(queries,aspects,sparse,dense,rows,tok,*,strategy=None,token_limit=None,count_limit=None,degraded=None,timing=None):
    cfg=config();strategy=strategy or cfg['fusion'];limit=token_limit if token_limit is not None else cfg['candidate_tokens'];cap=count_limit if count_limit is not None else cfg['candidate_count']
    if strategy not in ('double_rrf','quota','weighted'):raise ValueError('fusion strategy')
    if not 0<cap<=30 or limit<=0:raise ValueError('candidate budget')
    if rows and (any(not r.get('release_id') for r in rows) or len({str(r['release_id']) for r in rows})!=1):
        raise ApiError(409,'retrieval_mixed_or_unpublished_release','CandidatePool không trộn release hoặc nhận passage chưa publish.')
    start=time.perf_counter();ranks={};qmap={q.id:q for q in queries};amap={a.id:a for a in aspects}
    for kind,ranking in (('fts',sparse),('vector',dense)):
        counters={}
        for r in ranking:
            counters[r['qid']]=counters.get(r['qid'],0)+1
            ranks.setdefault((r['qid'],r['id']),{})[kind]=counters[r['qid']]
            if kind=='vector':ranks[(r['qid'],r['id'])]['cosine']=float(r['cosine'])
    byid={r['id']:r for r in rows};hits={}
    for (qid,pid),v in ranks.items():
        score=sum(1/(cfg['rrf_k']+v[k]) for k in ('fts','vector') if k in v)
        hits.setdefault(pid,[]).append(Hit(qid,qmap[qid].aspect_ids,v.get('fts'),v.get('vector'),score,v.get('cosine')))
    candidates=[]
    for pid,hh in hits.items():
        row=byid[pid];requested={a for h in hh for a in h.aspect_ids}
        slots=tuple((aid,e) for aid in sorted(requested) for e in amap[aid].entities if _supports(row,amap[aid],e))
        from app.chat.evidence_policy import enabled as linked_enabled
        import re
        published=row.get('published_metadata') or {};aug=published.get('augmentation') or {};runtime=published.get('_runtime') or {}
        hint=linked_enabled() and (any(l.get('relation')=='table' for l in runtime.get('links',[])) or bool(aug.get('parent_id') and re.search(r'\bbảng\b',row['text'],re.I)))
        if not slots and not hint:continue  # No unsupported quota fill; lead-ins remain explicitly provisional.
        score=max(h.fusion_score for h in hh)
        candidates.append(Candidate(_passage(row,score),str(row['release_id']) if row.get('release_id') else None,hh,slots,score,source_reference={'release_id':str(row['release_id']) if row.get('release_id') else None,'document_revision':row.get('source_revision_ref') or row['document_id'],'section_anchor':row.get('section'),'source_hash':row.get('source_hash')},linked_hint=hint))
    by={c.passage.id:c for c in candidates};slot_order=list(dict.fromkeys((a.id,e) for a in aspects if a.essential for e in a.entities))
    selected=[];cost=0
    def measure(ids):
        # Full atomic passages and labels, using the actual generator tokenizer.
        return tok.count(json.dumps([{'id':by[i].passage.id,'document':by[i].passage.document_title,
            'chapter':by[i].passage.chapter,'section':by[i].passage.section,'text':by[i].passage.text} for i in ids],ensure_ascii=False,separators=(',',':')))
    def add(c):
        nonlocal cost
        if c.passage.id in selected:return True
        if len(selected)>=cap:return False
        n=measure([*selected,c.passage.id])
        if n>limit:return False
        selected.append(c.passage.id);cost=n;return True
    key=lambda c:(-c.score,c.passage.id)
    ordered=sorted(candidates,key=key)
    if strategy=='double_rrf':
        scores={}
        for q in queries:
            ranking=sorted([c for c in candidates if any(h.query_id==q.id for h in c.hits)],key=lambda c:(-next(h.fusion_score for h in c.hits if h.query_id==q.id),c.passage.id))
            for n,c in enumerate(ranking,1):scores[c.passage.id]=scores.get(c.passage.id,0)+1/(cfg['rrf_k']+n)
        ordered.sort(key=lambda c:(-scores.get(c.passage.id,0),c.passage.id))
    elif strategy=='weighted':
        ordered.sort(key=lambda c:(-(c.score+0.002*len(c.slots)),-len(c.slots),c.passage.id))
    else:
        # Round-robin obligations protect the hard aspect AND each compared entity.
        # A generic passage repeated across many queries gains no accumulated reward.
        for aid in amap:
            lead=next((c for c in ordered if c.linked_hint and any(aid in h.aspect_ids for h in c.hits)),None)
            if lead:add(lead)
        for _ in range(max(1,min(2,cfg['per_slot']))):
            for slot in slot_order:
                if sum(slot in by[i].slots for i in selected)>_:continue
                for c in ordered:
                    if slot in c.slots and c.passage.id not in selected and add(c):break
    for c in ordered:
        c.rank_score=scores.get(c.passage.id,0) if strategy=='double_rrf' else c.score+0.002*len(c.slots) if strategy=='weighted' else c.score
        add(c)
    missing=[s for s in slot_order if not any(s in by[i].slots for i in selected)]
    timer=dict(timing or {});timer['fusion_ms']=(time.perf_counter()-start)*1000
    version=hashlib.sha256(json.dumps({'strategy':strategy,'config':cfg,'dictionary':queries[0].dictionary_hash if queries else None,'tokenizer':tok.version},sort_keys=True).encode()).hexdigest()
    pool=CandidatePool([by[i] for i in selected],missing,cost,limit,degraded,timer,version,queries)
    pool.fusion_strategy=strategy
    return pool
