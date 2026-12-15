"""Runtime-only evidence envelope derived from approved, immutable publication input."""
import re
from copy import deepcopy

RELATIONS={'table','context','footnote','condition','continuation','heading','exception'}

def table_headers(text):
    lines=[s.strip() for s in text.splitlines() if s.strip()]
    for i,line in enumerate(lines[:-1]):
        if '|' in line and re.fullmatch(r'[| :\-]+',lines[i+1]) and '-' in lines[i+1]:
            headers=[v.strip() for v in line.strip('|').split('|')]
            return headers if headers and all(headers) else []
    return []


def envelope(chunk):
    loc=chunk.get('location') or {};aug=loc.get('augmentation') or {};extra=loc.get('evidence') or {}
    links=[]
    for link in extra.get('links',[]):
        if set(link)-{'source_chunk_id','relation','required'} or link.get('relation') not in RELATIONS or not isinstance(link.get('source_chunk_id'),str) or not link['source_chunk_id'] or len(link['source_chunk_id'])>300 or not isinstance(link.get('required',True),bool):
            raise ValueError('Invalid approved evidence link')
        links.append({'source_chunk_id':link['source_chunk_id'],'relation':link['relation'],'required':link.get('required',True)})
    if len(links)>16:raise ValueError('Too many source evidence links')
    if aug.get('context_child_id'):
        links.append({'source_chunk_id':aug['context_child_id'],'relation':'context','required':True})
    headers=table_headers(chunk['text']) if chunk.get('kind')=='table' else []
    return {'schema':'runtime.evidence.v1','source_chunk_id':chunk['source_chunk_id'],'kind':chunk.get('kind','text'),
      'section_path':deepcopy(loc.get('section_path') or []),'anchor':loc.get('anchor'),
      'printed_pages':deepcopy(loc.get('printed_pages') or (chunk.get('page_map') or {}).get('printed_pages') or []),
      'image_indices':deepcopy(loc.get('image_indices') or []),'page_map_version':(chunk.get('page_map') or {}).get('version'),
      'caption':aug.get('caption') or chunk.get('caption'), 'contextual_header':aug.get('contextual_header'),
      'document':deepcopy(chunk.get('document') or {}),'taxonomy_version':chunk.get('taxonomy_version'),
      'mapping_version':(chunk.get('mapping') or {}).get('version'),
      'quality_flags':list(chunk.get('needs_review') or aug.get('quality_flags') or []),
      'quality_metadata_available':'needs_review' in chunk or 'quality_flags' in aug,
      'unresolved_text_refs':list(chunk.get('refs') or []),'links':links,
      'table':{'column_headers':headers,'footnotes_expected':extra.get('footnotes_expected'),
               'ocr_resolved':extra.get('ocr_resolved',False)},'metadata_origin':'approved_release_manifest'}


def release_envelopes(chunks):
    result={c['id']:envelope(c) for c in chunks}
    # Existing Rechunk table -> preceding context relation is published already.
    # Add its inverse to the context envelope so hydration sees the table BEFORE rerank.
    sources={(c['revision'],c['source_chunk_id']):c for c in chunks}
    for child in chunks:
        aug=(child.get('location') or {}).get('augmentation') or {}
        parent=sources.get((child['revision'],aug.get('context_child_id')))
        paug=((parent or {}).get('location') or {}).get('augmentation') or {}
        if child.get('kind')=='table' and parent and aug.get('parent_id') and aug['parent_id']==paug.get('parent_id'):
            result[parent['id']]['links'].append({'source_chunk_id':child['source_chunk_id'],'relation':'table','required':True})
    return result
