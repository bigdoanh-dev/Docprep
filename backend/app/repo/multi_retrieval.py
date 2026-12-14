"""Batch retrieval with mandatory release/module filters, exact dense search, one hydration."""
import json,math,time
from app.errors import ApiError
from app.repo import corpus,embeddings
from app.chat.retrieval import _COLUMNS


def index_info(conn,model,revision,version,*,statement_ms=5000):
    if not 1<=statement_ms<=30000:raise ValueError('SQL deadline bound')
    conn.execute("select set_config('statement_timeout',%s,true)",(f'{statement_ms}ms',))
    corpus.recheck(conn,version)
    release=conn.execute('select id,status from corpus_release where version=%s',(version,)).fetchone()
    if not release or (release['status']!='ready' and not (release['status']=='candidate' and corpus.evaluating(version))):
        raise ApiError(503,'retrieval_release_required','Multi-query chỉ đọc release đã publish và activate hợp lệ, không dùng legacy seed.')
    row=conn.execute('select * from embedding_index where model=%s and revision=%s and corpus_version=%s',(model,revision,version)).fetchone()
    if not row or not row['completed_at'] or not embeddings.ready(conn,model,revision,version):
        raise ApiError(503,'retrieval_index_mismatch','Model/revision hoặc chỉ mục corpus không khớp; không tự re-embed hay đổi model.')
    corpus.scope(conn,version,index=False)
    return row


def _scope(module):
    return (' and p.competency_code=any(select unnest(competency_codes) from module where id=%s)',[module]) if module is not None else ('',[])


def fts_sql(module):
    scope,params=_scope(module)
    sql=f"""select q.qid,h.id,h.fts_score from unnest(%s::text[],%s::text[]) q(qid,tsq)
      cross join lateral (
        select p.id,ts_rank_cd(p.tsv,to_tsquery('simple',q.tsq),1) fts_score
        from passage p join document d on d.id=p.document_id
        join corpus_release_member m on m.passage_id=p.id and m.release_id=p.release_id
        where q.tsq<>'' and p.tsv@@to_tsquery('simple',q.tsq) and p.corpus_version=%s
          and not d.is_synthetic and corpus_passage_visible(p.id) {scope}
        order by fts_score desc,p.id limit %s
      ) h order by q.qid,h.fts_score desc,h.id"""
    return sql,params


def dense_sql(module):
    scope,params=_scope(module)
    # Materialize the authorized subset BEFORE ranking. This stays exact even if an
    # operator later adds HNSW to the embedding table; ANN post-filter cannot hide K.
    sql=f"""with scoped as materialized (
      select p.id,e.embedding from passage_embedding e join passage p on p.id=e.passage_id
      join document d on d.id=p.document_id
      join corpus_release_member m on m.passage_id=p.id and m.release_id=p.release_id
      where e.model=%s and e.revision=%s and e.corpus_version=%s and p.corpus_version=%s
        and vector_dims(e.embedding)=%s and e.content_hash={embeddings.HASH}
        and not d.is_synthetic and corpus_passage_visible(p.id) {scope}
    ) select q.qid,h.id,h.cosine from unnest(%s::text[],%s::text[]) q(qid,vec)
      cross join lateral (select id,1-(embedding<=>q.vec::vector) cosine from scoped
        where 1-(embedding<=>q.vec::vector)>0
        order by embedding<=>q.vec::vector,id limit %s) h
      order by q.qid,h.cosine desc,h.id"""
    return sql,params


def collect(conn,queries,result,metadata,version,module_id,*,branch_k=30,statement_ms=5000):
    if not 1<=branch_k<=30 or not 1<=statement_ms<=30000:raise ValueError('retrieval SQL budget bound')
    corpus.recheck(conn,version);corpus.scope(conn,version,index=False)
    conn.execute("select set_config('statement_timeout',%s,true)",(f'{statement_ms}ms',))
    qids=[q.id for q in queries];timing={};start=time.perf_counter()
    sql,scope=fts_sql(module_id)
    sparse=conn.execute(sql,[qids,[q.tsquery for q in queries],version,*scope,branch_k]).fetchall()
    timing['fts_ms']=(time.perf_counter()-start)*1000;dense=[]
    if result is not None:
        if result.model!=metadata['model'] or result.revision!=metadata['revision'] or len(result.vectors)!=len(queries):
            raise ApiError(503,'retrieval_embedding_mismatch','Embedding query không khớp model/revision corpus.')
        if any(not isinstance(v,list) or len(v)!=metadata['dimensions'] or not any(v) or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in v) for v in result.vectors):
            raise ApiError(503,'retrieval_embedding_mismatch','Vector sai dimension hoặc giá trị.')
        sql,scope=dense_sql(module_id);start=time.perf_counter()
        dense=conn.execute(sql,[metadata['model'],metadata['revision'],version,version,metadata['dimensions'],*scope,
                                qids,[json.dumps(v) for v in result.vectors],branch_k]).fetchall()
        timing['vector_ms']=(time.perf_counter()-start)*1000
    else:timing['vector_ms']=None
    ids=list(dict.fromkeys(r['id'] for r in [*sparse,*dense]));scope,params=_scope(module_id)
    start=time.perf_counter()
    rows=conn.execute(f"""select {_COLUMNS},p.release_id,p.corpus_version,m.source_revision_ref,m.source_hash,m.classification_snapshot published_metadata from passage p join document d on d.id=p.document_id
        join corpus_release_member m on m.passage_id=p.id and m.release_id=p.release_id
        where p.id=any(%s) and p.corpus_version=%s and not d.is_synthetic and corpus_passage_visible(p.id) {scope}""",[ids,version,*params]).fetchall() if ids else []
    if set(ids)!={r['id'] for r in rows}:raise ApiError(409,'retrieval_scope_changed','Phạm vi corpus thay đổi trong khi truy xuất.')
    timing['hydrate_ms']=(time.perf_counter()-start)*1000
    return sparse,dense,rows,timing
