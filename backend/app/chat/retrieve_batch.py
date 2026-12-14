"""One embedding batch, bounded SQL batches, then provenance-preserving fusion."""
import time,hashlib,json
from app.chat import multi_query,query_normalization
from app.repo import multi_retrieval,corpus
from app.gateway import GatewayError,ModelUnavailable
from app.ollama_gateway import ModelCallUncertain
from app.errors import ApiError


def run(connect,plan,queries,metadata,embed,tok,version,module_id,*,token_limit=None,guard=None):
    cfg=multi_query.config();started=time.perf_counter();degraded=None
    try:result=embed([q.expanded for q in queries])
    except ModelCallUncertain:raise  # no overlapping model work after an uncertain request
    except (GatewayError,ModelUnavailable):
        if not cfg['fts_fallback']:raise
        result=None;degraded='embedding_unavailable_fts_only'
    embedding_ms=(time.perf_counter()-started)*1000
    with connect() as conn:
        if guard is not None:guard(conn)
        check_start=time.perf_counter()
        if result is not None:
            fresh=multi_retrieval.index_info(conn,metadata['model'],metadata['revision'],version,statement_ms=cfg['statement_ms'])
            if fresh['dimensions']!=metadata['dimensions']:raise ApiError(503,'retrieval_embedding_mismatch','Index dimension thay đổi trong lượt.')
        index_ms=(time.perf_counter()-check_start)*1000
        sparse,dense,rows,timing=multi_retrieval.collect(conn,queries,result,metadata,version,module_id,
                         branch_k=cfg['branch_k'],statement_ms=cfg['statement_ms'])
    timing['embedding_ms']=embedding_ms;timing['index_validation_ms']=index_ms
    pool=multi_query.fuse(queries,plan.required_aspects,sparse,dense,rows,tok,token_limit=token_limit,degraded=degraded,timing=timing)
    spec={k:metadata[k] for k in ('model','revision','dimensions')};spec['corpus_version']=version;spec['tokenizer_version']=metadata.get('tokenizer_version')
    pool.embedding_spec=spec
    pool.configuration_version=hashlib.sha256(json.dumps({'fusion':pool.configuration_version,'embedding':spec},sort_keys=True).encode()).hexdigest()
    return pool
