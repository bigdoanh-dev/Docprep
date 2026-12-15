"""Offline, stable-locator regression and operator-attested activation gate. No LLM judge."""
import hashlib,json,math,os
from psycopg.types.json import Jsonb
from app.config import settings
from app.repo import embeddings

CHECKS=('chunk_structure','ocr','headings_tables','citations','tags','multi_turn','aspect_coverage',
        'reranking','grounding','numeric_units','authorization','performance','medical_review')
LOCATOR=('document_id','revision','section_anchor','page','span')


def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def evaluate(dataset, ranked, k=10):
    """Labelled retrieval metrics. Medical correctness is NOT inferred from these scores."""
    if not dataset or not 1<=k<=100:raise ValueError('invalid_golden_dataset')
    recalls=[];rrs=[];ndcgs=[];aspects=[];seen=set()
    for q in dataset:
        if not q.get('id') or q['id'] in seen:raise ValueError('duplicate_golden_query')
        seen.add(q['id']);expected=q.get('expected') or []
        if not expected or any(not all(x.get(key) is not None for key in LOCATOR if key!='page') or not x.get('aspect_id') for x in expected):
            raise ValueError('golden_locator_incomplete')
        hits=ranked.get(q['id'],[])[:k];matched=set();dcg=0.;first=0;aspect_hit=set()
        for rank,hit in enumerate(hits,1):
            found={i for i,e in enumerate(expected) if all(hit.get(key)==e.get(key) for key in LOCATOR)}-matched
            if found:
                matched|=found;aspect_hit|={expected[i]['aspect_id'] for i in found}
                if not first:first=rank
                dcg+=1/math.log2(rank+1)
        ideal=sum(1/math.log2(i+2) for i in range(min(len({tuple(e.get(key) for key in LOCATOR) for e in expected}),k)))
        recalls.append(len(matched)/len(expected));rrs.append(1/first if first else 0)
        ndcgs.append(min(1,dcg/ideal) if ideal else 0)
        aspects.append(len(aspect_hit)/len({e['aspect_id'] for e in expected}))
    return {'dataset_sha256':digest(dataset),'cases':len(dataset),'k':k,
            'recall':sum(recalls)/len(recalls),'mrr':sum(rrs)/len(rrs),'ndcg':sum(ndcgs)/len(ndcgs),
            'aspect_recall':sum(aspects)/len(aspects)}


def fingerprint():
    from app.config import BACKEND_DIR
    from app.chat.production import runtime_inputs
    return digest({'settings':settings(),
        'runtime_inputs':runtime_inputs(),
        'assets':{str(p.relative_to(BACKEND_DIR)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted([*(BACKEND_DIR/'app/prompts').glob('*.txt'),*(BACKEND_DIR/'app').rglob('*.py'),*(BACKEND_DIR/'config').rglob('*.json'),*(BACKEND_DIR/'config').rglob('*.yaml'),*(BACKEND_DIR/'migrations/versions').glob('*.py')])}})


def validate(report,manifest_sha):
    cfg=settings()['release_gate']
    if not cfg['policy_approved']:raise ValueError('release_policy_not_approved')
    if report.get('policy_version')!=cfg['policy_version'] or report.get('manifest_sha256')!=manifest_sha:
        raise ValueError('release_evaluation_version_mismatch')
    if report.get('configuration_version')!=fingerprint():raise ValueError('release_configuration_changed')
    mode=report.get('evaluation_mode','regression')
    if mode not in ('initial','regression'):raise ValueError('invalid_evaluation_mode')
    old,new=report.get('baseline',{}),report.get('candidate',{})
    if mode=='initial':
        approval=report.get('initial_release_review',{})
        if (report.get('baseline') or report.get('baseline_release_id') or approval.get('approved') is not True
                or not isinstance(approval.get('reviewer_ref'),str) or not approval['reviewer_ref'].strip()
                or not isinstance(approval.get('evidence_ref'),str) or not approval['evidence_ref'].strip()):
            raise ValueError('initial_release_review_required')
    elif (not old.get('dataset_sha256') or old.get('dataset_sha256')!=new.get('dataset_sha256')
            or old.get('cases')!=new.get('cases') or old.get('k')!=new.get('k')):
        raise ValueError('golden_comparison_mismatch')
    for metrics in ((new,) if mode=='initial' else (old,new)):
        if (not isinstance(metrics.get('dataset_sha256'),str) or len(metrics['dataset_sha256'])!=64
                or any(c not in '0123456789abcdef' for c in metrics['dataset_sha256'])
                or type(metrics.get('cases')) is not int or metrics['cases']<=0
                or type(metrics.get('k')) is not int or not 1<=metrics['k']<=100):
            raise ValueError('invalid_golden_dataset')
        for name in ('recall','mrr','ndcg','aspect_recall'):
            v=metrics.get(name)
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1:raise ValueError('invalid_golden_metric')
    if (new['recall']<cfg['recall_min'] or new['aspect_recall']<cfg['aspect_recall_min']
            or (mode=='regression' and new['recall']+cfg['max_recall_drop']<old['recall'])):raise ValueError('release_regression')
    if any(report.get('checks',{}).get(k) is not True for k in CHECKS):raise ValueError('release_safety_check_failed')
    review=report.get('clinical_review',{})
    if not review.get('reviewer_ref') or not review.get('evidence_ref') or review.get('approved') is not True:
        raise ValueError('clinical_review_missing')
    if mode=='regression' and not report.get('baseline_release_id'):raise ValueError('baseline_release_missing')
    return new


def record(conn,version,report,reviewer):
    if not reviewer.strip():raise ValueError('reviewer_required')
    # Same mutex as activate/revoke; the evaluation cannot attest a different manifest.
    conn.execute('select pg_advisory_xact_lock(7419004)')
    row=conn.execute('select * from corpus_release where version=%s for update',(version,)).fetchone()
    if not row or row['status']=='revoked':raise ValueError('release_unavailable')
    new=validate(report,row['manifest_sha256'])
    if report.get('evaluation_mode','regression')=='initial':
        # Serialized with activate/revoke: two candidates cannot bootstrap over a ready baseline.
        if conn.execute("select 1 from corpus_release r where id<>%s and (status='ready' or exists(select 1 from corpus_activation_event a where a.to_release_id=r.id and a.action='activate')) limit 1",(row['id'],)).fetchone():
            raise ValueError('initial_release_baseline_exists')
    else:
        base=conn.execute('select status from corpus_release where id=%s',(report['baseline_release_id'],)).fetchone()
        if not base or base['status']!='ready' or str(report['baseline_release_id'])==str(row['id']):
            raise ValueError('baseline_release_not_valid')
    index=report.get('embedding',{})
    if not index.get('model') or not index.get('revision') or not embeddings.ready(conn,index['model'],index['revision'],version):
        raise ValueError('release_index_not_ready')
    conn.execute('''insert into corpus_evaluation(release_id,manifest_sha256,policy_version,dataset_sha256,report,reviewer_ref)
        values(%s,%s,%s,%s,%s,%s) on conflict(release_id) do update set manifest_sha256=excluded.manifest_sha256,
        policy_version=excluded.policy_version,dataset_sha256=excluded.dataset_sha256,report=excluded.report,
        reviewer_ref=excluded.reviewer_ref,created_at=clock_timestamp()''',
        (row['id'],row['manifest_sha256'],report['policy_version'],new['dataset_sha256'],Jsonb(report),reviewer))


def require(conn,release):
    # Explicit isolated fixture escape hatch, impossible in staging/production.
    if os.environ.get('APP_ENV') in ('dev','test') and os.environ.get('PHASE_RELEASE_GATE_REQUIRED')=='0':return
    conn.execute('select pg_advisory_xact_lock(7419004)')
    current=conn.execute('select * from corpus_release where id=%s for update',(release['id'],)).fetchone()
    if not current or current['status']=='revoked' or current['manifest_sha256']!=release['manifest_sha256']:
        raise ValueError('release_unavailable')
    release=current
    row=conn.execute('select * from corpus_evaluation where release_id=%s for share',(release['id'],)).fetchone()
    if not row:raise ValueError('release_evaluation_required')
    validate(row['report'],release['manifest_sha256'])
    if (str(row['release_id'])!=str(release['id']) or row['manifest_sha256']!=release['manifest_sha256']
            or row['dataset_sha256']!=row['report']['candidate']['dataset_sha256']
            or row['policy_version']!=row['report']['policy_version']):
        raise ValueError('release_attestation_mismatch')
    if row['report'].get('evaluation_mode','regression')=='regression':
        baseline_id=row['report']['baseline_release_id']
        base=conn.execute('select * from corpus_release where id=%s for share',(baseline_id,)).fetchone()
        if not base or base['status']!='ready' or str(base['id'])==str(release['id']):
            raise ValueError('baseline_release_not_valid')
    if row['report'].get('evaluation_mode')=='initial' and release['status']=='candidate':
        if conn.execute("select 1 from corpus_release r where id<>%s and (status='ready' or exists(select 1 from corpus_activation_event a where a.to_release_id=r.id and a.action='activate')) limit 1",(release['id'],)).fetchone():
            raise ValueError('initial_release_baseline_exists')
    index=row['report'].get('embedding',{})
    if not embeddings.ready(conn,index.get('model'),index.get('revision'),release['version']):raise ValueError('release_index_not_ready')
