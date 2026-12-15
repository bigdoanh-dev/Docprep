"""Batch hydration only from published Runtime DB; never connects to authoring Content DB."""
from dataclasses import dataclass,field
import json
from app.repo import corpus
from app.chat.retrieval import _COLUMNS,_passage
from app.content.evidence_metadata import envelope,table_headers
from app.errors import ApiError

@dataclass
class Block:
    passage: object
    release_id: str
    revision: str
    source_chunk_id: str
    context: str
    tags: dict
    meta: dict
    source_hash: str

@dataclass
class Hydrated:
    roots: tuple[str,...]
    blocks: dict
    edges: dict
    issues: dict
    version: str
    module_id: str | None


def fetch(conn,ids,version,module_id):
    if not ids:return {}
    if len(ids)>24:raise ApiError(422,'evidence_node_limit','Quá nhiều khối bằng chứng.')
    corpus.recheck(conn,version);corpus.scope(conn,version,index=False)
    conn.execute("select set_config('statement_timeout','5000ms',true)")
    scope='' if module_id is None else 'and p.competency_code=any(select unnest(competency_codes) from module where id=%s)'
    rows=conn.execute(f"""select {_COLUMNS},p.release_id,p.context,m.source_revision_ref,m.source_chunk_ref,
        m.source_hash,m.classification_snapshot from passage p join document d on d.id=p.document_id
        join corpus_release_member m on m.release_id=p.release_id and m.passage_id=p.id
        where p.id=any(%s) and p.corpus_version=%s and corpus_passage_visible(p.id) and not d.is_synthetic {scope}""",
        [list(ids),version,*([module_id] if module_id is not None else [])]).fetchall()
    if {r['id'] for r in rows}!=set(ids):raise ApiError(403,'evidence_scope_invalid','Bằng chứng ngoài release/module được phép.')
    legacy=[r for r in rows if not r['classification_snapshot'].get('_runtime')];old={}
    if legacy:
        # A single JSON-array scan for the selected IDs, not an authoring DB read or N+1.
        members=conn.execute("""select c->>'id' source_id,c->'location' location,c->'document' document,c->'kind' kind,
          c->'taxonomy_version' taxonomy_version,c->'mapping' mapping,c->'page_map' page_map
          from corpus_release r cross join lateral jsonb_array_elements(r.manifest->'chunks') c
          where r.id=%s and c->>'id'=any(%s)""",(rows[0]['release_id'],[str(r['source_chunk_ref']) for r in legacy])).fetchall()
        old={r['source_id']:r for r in members}
    result={}
    for r in rows:
        tags=r['classification_snapshot'];meta=tags.get('_runtime')
        aug=tags.get('augmentation') or {}
        if not meta:
            prior=old.get(str(r['source_chunk_ref']),{})
            chunk={'source_chunk_id':aug.get('source_chunk_id') or str(r['source_chunk_ref']),'text':r['text'],
                   'location':prior.get('location') or {'augmentation':aug},'document':prior.get('document') or {},
                   'kind':prior.get('kind') or 'text','taxonomy_version':prior.get('taxonomy_version'),
                   'mapping':prior.get('mapping') or {},'page_map':prior.get('page_map') or {}}
            meta=envelope(chunk);meta['metadata_origin']='published_legacy_manifest';meta['quality_metadata_available']=False
        result[r['id']]=Block(_passage(r,0),str(r['release_id']),str(r['source_revision_ref']),
              meta['source_chunk_id'],r['context'],{k:v for k,v in tags.items() if k not in ('_runtime','augmentation')},meta,r['source_hash'])
    return result


def resolve(conn,blocks,version,module_id):
    """Resolve declared source IDs within same release AND document revision, plus legacy inverse links."""
    if not blocks:return {},{}
    corpus.recheck(conn,version);corpus.scope(conn,version,index=False)
    q=[];edges={i:[] for i in blocks};issues={i:[] for i in blocks}
    for pid,b in blocks.items():
        links=b.meta.get('links',[])
        if len(links)>16:issues[pid].append('link_limit');continue
        for link in links:q.append((pid,link['source_chunk_id'],link['relation'],link['required']))
    scope='' if module_id is None else 'and target.competency_code=any(select unnest(competency_codes) from module where id=%s)'
    if q:
        params=[[v[i] for v in q] for i in range(4)]
        rows=conn.execute(f"""select q.origin,q.raw,q.relation,q.required,t.id from
          unnest(%s::text[],%s::text[],%s::text[],%s::boolean[]) q(origin,raw,relation,required)
          join passage root on root.id=q.origin
          join corpus_release_member rm on rm.release_id=root.release_id and rm.passage_id=root.id
          left join lateral (select target.id from corpus_release_member tm join passage target on target.id=tm.passage_id
            where tm.release_id=rm.release_id and tm.source_revision_ref=rm.source_revision_ref and target.document_id=root.document_id
             and coalesce(tm.classification_snapshot->'_runtime'->>'source_chunk_id',tm.classification_snapshot->'augmentation'->>'source_chunk_id',tm.source_chunk_ref)=q.raw
             and target.corpus_version=%s and corpus_passage_visible(target.id) {scope} order by target.id limit 2) t on true""",
             [*params,version,*([module_id] if module_id is not None else [])]).fetchall()
        grouped={}
        for r in rows:grouped.setdefault((r['origin'],r['raw'],r['relation'],r['required']),[]).append(r['id'])
        for (pid,raw,relation,required),targets in grouped.items():
            valid=[t for t in targets if t]
            if len(valid)!=1:
                if required:issues[pid].append('required_link_unavailable')
            else:edges[pid].append({'target':valid[0],'relation':relation,'required':required})
    # Reverse of already-published Rechunk context_child_id. No inference from section proximity.
    rows=conn.execute(f"""select root.id origin,target.id from passage root
      join corpus_release_member rm on rm.release_id=root.release_id and rm.passage_id=root.id
      join corpus_release_member tm on tm.release_id=rm.release_id and tm.source_revision_ref=rm.source_revision_ref
      join passage target on target.id=tm.passage_id and target.document_id=root.document_id
      where root.id=any(%s) and target.corpus_version=%s and corpus_passage_visible(target.id) {scope}
       and coalesce(rm.classification_snapshot->'augmentation'->>'parent_id','')<>''
       and rm.classification_snapshot->'augmentation'->>'parent_id'=tm.classification_snapshot->'augmentation'->>'parent_id'
       and tm.classification_snapshot->'augmentation'->>'context_child_id'=rm.classification_snapshot->'augmentation'->>'source_chunk_id'
      order by root.id,target.id limit 193""",[list(blocks),version,*([module_id] if module_id is not None else [])]).fetchall()
    for r in rows:
        edge={'target':r['id'],'relation':'table','required':True}
        if edge not in edges[r['origin']]:edges[r['origin']].append(edge)
    if len(rows)>=193:
        for pid in blocks:issues[pid].append('link_limit')
    return edges,issues


def hydrate(conn,roots,version,module_id,*,max_depth=2,max_nodes=24,max_links=8):
    roots=tuple(sorted(set(roots)))
    if len(roots)>12 or len(roots)>max_nodes or not 0<=max_depth<=3 or not 1<=max_nodes<=24 or not 1<=max_links<=16:raise ApiError(422,'evidence_budget_invalid','Giới hạn hydration không hợp lệ.')
    blocks=fetch(conn,roots,version,module_id);edges={};issues={p:[] for p in roots};frontier=list(roots)
    for depth in range(max_depth+1):
        current={p:blocks[p] for p in frontier};new_edges,new_issues=resolve(conn,current,version,module_id);next_ids=[]
        for pid in frontier:
            issues.setdefault(pid,[]).extend(new_issues[pid]);all_edges=new_edges[pid]
            if len(all_edges)>max_links:
                issues[pid].append('link_limit');all_edges=[]
            edges[pid]=all_edges
            for edge in all_edges:
                target=edge['target']
                if target in blocks or target in next_ids:continue
                if depth==max_depth:
                    if edge['required']:issues[pid].append('linked_depth_limit')
                    continue
                if len(blocks)+len(set(next_ids))>=max_nodes:
                    if edge['required']:issues[pid].append('linked_node_limit')
                    continue
                next_ids.append(target)
        frontier=list(dict.fromkeys(next_ids))
        if not frontier:break
        blocks.update(fetch(conn,frontier,version,module_id))
    return Hydrated(roots,blocks,edges,issues,version,module_id)
