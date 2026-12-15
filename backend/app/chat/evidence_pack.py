"""RankedPool -> atomic full EvidencePack. Preview never becomes citable evidence."""
from dataclasses import dataclass,field,replace
import json,re
from app.chat import evidence_policy,multi_query
from app.chat.retrieval import Found
from app.content.evidence_metadata import table_headers

@dataclass
class EvidencePack:
    entries: list
    missing_slots: list
    token_count: int
    token_limit: int
    blocked_roots: dict
    rerank_degraded: bool
    gate_status: str='pending'
    def found(self):return Found([e['passage'] for e in self.entries])
    def metadata(self):
        return {'schema':'evidence.pack.v1','gate_status':self.gate_status,'rerank_degraded':self.rerank_degraded,
          'missing_slots':[list(s) for s in self.missing_slots],'token_count':self.token_count,'token_limit':self.token_limit,
          'blocked_roots':self.blocked_roots,
          'entries':[{k:v for k,v in e.items() if k not in ('passage','citable_text')} for e in self.entries]}


def group(hydrated,root):
    visited=set();pending=[root];issues=[]
    while pending:
        pid=pending.pop()
        if pid in visited:continue
        if pid not in hydrated.blocks:issues.append('required_link_unavailable');continue
        visited.add(pid);issues+=hydrated.issues.get(pid,[])
        b=hydrated.blocks[pid]
        if b.meta.get('kind')!='table' and re.search(r'(?i)\b(?:xem|theo|ở|trong)\s+bảng|\bbảng\s+(?:sau|dưới)',b.passage.text) and not any(hydrated.blocks.get(e['target']) and hydrated.blocks[e['target']].meta.get('kind')=='table' for e in hydrated.edges.get(pid,[])):
            issues.append('table_link_not_published')
        for edge in hydrated.edges.get(pid,[]):
            if edge['target'] not in hydrated.blocks:
                if edge['required']:issues.append('required_link_unavailable')
            else:pending.append(edge['target'])
    for pid in visited:
        b=hydrated.blocks[pid];m=b.meta;table=m.get('table') or {}
        if m.get('kind')=='table':
            if not table_headers(b.passage.text):issues.append('table_column_header_missing')
            flags=m.get('quality_flags',[])
            if not table.get('ocr_resolved') and set(flags)&{'ocr_table_unresolved','ocr_table_layout_requires_review'}:issues.append('table_ocr_unresolved')
            expected=table.get('footnotes_expected') is True or bool(re.search(r'\(\*\)|[†‡]',b.passage.text))
            has_note=bool(re.search(r'(?im)^\s*(?:\*|†|‡|ghi chú|chú thích|lưu ý)\s*[: .]',b.passage.text)) or any(e['relation']=='footnote' and e['target'] in visited for e in hydrated.edges.get(pid,[]))
            if expected and not has_note:issues.append('table_footnote_missing')
    return sorted(visited),list(dict.fromkeys(issues))


def citable(block):
    # Literal published context/caption + full raw body, never an LLM preview or inferred header.
    parts=[block.context]
    if block.meta.get('caption') and block.meta['caption'] not in block.context:parts.append(block.meta['caption'])
    parts.append(block.passage.text)
    return '\n\n'.join(p for p in parts if p)


def build(hydrated,ranked,aspects,tok,*,token_limit=None,count_limit=None):
    cfg=evidence_policy.config();limit=token_limit if token_limit is not None else cfg['evidence_tokens'];cap=count_limit if count_limit is not None else cfg['evidence_count']
    def score(root,aid,entity):
        key=next((k for k,v in ranked.slot_map.items() if tuple(v)==(aid,entity)),aid)
        return ranked.scores.get(root,{}).get(key,0)
    expected=list(dict.fromkeys((a.id,e) for a in aspects if a.essential for e in a.entities));groups={};blocked={};support={}
    for root in ranked.ordered_ids:
        ids,issues=group(hydrated,root)
        if issues:blocked[root]=issues;continue
        groups[root]=ids;joined={'text':'\n'.join(citable(hydrated.blocks[p]) for p in ids)}
        support[root]=[(a.id,e) for a in aspects for e in a.entities
            if (ranked.rerank_degraded or score(root,a.id,e)>=cfg['min_score']) and multi_query._supports(joined,a,e)]
    selected=[];chosen_roots=[];count=0
    def cost(ids):return tok.count(json.dumps([{'id':i,'text':citable(hydrated.blocks[i])} for i in ids],ensure_ascii=False,separators=(',',':')))
    def add(root):
        nonlocal count
        if root in chosen_roots:return True
        ids=list(dict.fromkeys([*selected,*groups[root]]));n=cost(ids)
        if len(ids)>cap or n>limit:return False
        chosen_roots.append(root);selected[:]=ids;count=n;return True
    # Greedy per-slot ranking by that aspect's own score, not the whole question.
    for slot in expected:
        if any(slot in support[r] for r in chosen_roots):continue
        ranked_roots=sorted([r for r in groups if slot in support[r]],key=lambda r:(-score(r,slot[0],slot[1]),ranked.ordered_ids.index(r)))
        for root in ranked_roots:
            if add(root):break
    for root in ranked.ordered_ids:
        if root in groups and support[root]:add(root)
    missing=[s for s in expected if not any(s in support[r] for r in chosen_roots)];entries=[]
    for i,pid in enumerate(selected,1):
        b=hydrated.blocks[pid];aspect_ids=sorted({a for r in chosen_roots if pid in groups[r] for a,_ in support[r]})
        links=sorted({e['target'] for e in hydrated.edges.get(pid,[]) if e['target'] in selected})
        entries.append({'evidence_id':f'E{i}','passage_id':pid,'aspect_ids':aspect_ids,'document_id':b.passage.document_id,
           'document':b.passage.document_title,'document_revision':b.revision,'release_id':b.release_id,'source_hash':b.source_hash,'source_metadata':b.meta.get('document',{}),
           'citation_locator':{'page':b.passage.page_start,'printed_pages':b.meta.get('printed_pages',[]),'section_anchor':b.passage.section,
                               'heading_path':b.meta.get('section_path',[]),'article':b.passage.article,'page_map_version':b.meta.get('page_map_version'),'image_indices_not_pages':b.meta.get('image_indices',[])},
           'linked_passage_ids':links,'support_scope':'linked_group','root_passage_ids':[r for r in chosen_roots if pid in groups[r]],'quality_flags':b.meta.get('quality_flags',[]),'quality_metadata_available':b.meta.get('quality_metadata_available',False),
           'verification':'published_snapshot; relevance_unverified' if ranked.rerank_degraded else 'published_snapshot; reranked_relevance_only',
           'citable_text':citable(b),'passage':replace(b.passage,text=citable(b))})
    return EvidencePack(entries,missing,count,limit,blocked,ranked.rerank_degraded)


def check_gate(pack):
    # This is the existing minimum gate boundary, not Stage 6 entailment/rescue.
    if pack.rerank_degraded:pack.gate_status='blocked_unverified_rerank'
    elif not pack.entries or pack.missing_slots:pack.gate_status='blocked_missing_aspect_or_budget'
    else:pack.gate_status='structural_coverage_pass; medical_postcheck_required'
    return pack.gate_status.startswith('structural_coverage_pass')
