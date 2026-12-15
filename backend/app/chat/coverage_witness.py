"""Literal obligation witnesses: structural grounding, never medical entailment proof.
The full atomic source stays in the EvidencePack; a quote never replaces it.
"""
import os,re
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from app.chat.query_normalization import forms,phrase
from app.chat import numeric_guard

VERSION='coverage-witness-v1'
Relation=Literal['fact','necessary_condition','sufficient_condition','enabling_condition','exception','negation','quantity']
class Witness(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    evidence_id:str
    quote:str=Field(min_length=1,max_length=1200)
    relation:Relation

def enabled():return os.environ.get('PHASE_COVERAGE_WITNESS_ENABLED','0')=='1'

def relation(description):
    # Classify only explicit request wording. Do not guess medical necessity from relevance.
    if re.search(r'ngoại lệ|chống chỉ định|exception|unless',description,re.I):return 'exception'
    if re.search(r'điều kiện cần|necessary condition|only if',description,re.I):return 'necessary_condition'
    if re.search(r'điều kiện đủ|sufficient condition',description,re.I):return 'sufficient_condition'
    if re.search(r'điều kiện (?:áp dụng|kích hoạt)|enabling condition',description,re.I):return 'enabling_condition'
    if re.search(r'\b(?:không|chưa|not|never)\b',description,re.I):return 'negation'
    if any(q.dimension not in ('scalar','unknown') for q in numeric_guard.quantities(description)):return 'quantity'
    return 'fact'

MARKERS={
 'necessary_condition':r'chỉ\s+(?:[^.!?;]{0,100}\s+)?khi\b|\bcần\b[^.!?;]{0,100}\bđể\b|\bphải\b[^.!?;]{0,100}\bmới\b|only if|necessary',
 'sufficient_condition':r'đủ\b[^.!?;]{0,100}\bđể\b|nếu\b[^.!?;]{0,150}\bthì\b|sufficient|whenever',
 'enabling_condition':r'\b(?:khi|nếu|when|if)\b',
 'exception':r'\btrừ\b|ngoại lệ|không áp dụng|chống chỉ định|except|unless|tuy nhiên',
 'negation':r'\b(?:không|chưa|not|never)\b'
}

def validate_cell(cell,slot,valid):
    """Return a conservative rejection reason or None. None is NOT an entailment verdict."""
    if cell.status!='supported':return None
    if not cell.witnesses:return 'coverage_witness_missing'
    evidence=set(cell.evidence_ids);grounded=set();typed_grounded=set();texts=[];wanted=slot['obligation_relation']
    for w in cell.witnesses:
        if w.evidence_id not in evidence or w.evidence_id not in valid:return 'witness_foreign_evidence'
        full=valid[w.evidence_id]['citable_text']
        if w.quote not in full:return 'witness_not_in_published_evidence'
        if w.relation not in (wanted,'fact'):return 'witness_relation_mismatch'
        if w.relation==wanted:
            if wanted in MARKERS and not re.search(MARKERS[wanted],w.quote,re.I):return 'required_relation_not_witnessed'
            if wanted=='necessary_condition' and re.search(r'không cần|không phải điều kiện cần|not necessary|not required',w.quote,re.I):return 'required_relation_contradicted'
            if wanted=='sufficient_condition' and re.search(r'không đủ|not sufficient',w.quote,re.I):return 'required_relation_contradicted'
            typed_grounded.add(w.evidence_id)
        # Heading/context may carry the entity, so use the original citable source too.
        # Only approved dictionary aliases are used; failure stays unverified.
        if not any(phrase(full,f) for f in forms(slot['entity'])):return 'witness_subject_not_grounded'
        grounded.add(w.evidence_id);texts.append(w.quote)
    if any(not set(group)<=grounded for group in cell.sufficient_sets):return 'witness_sufficient_set_incomplete'
    if any(not set(group)&typed_grounded for group in cell.sufficient_sets):return 'required_relation_not_witnessed'
    quantities=[q for q in numeric_guard.quantities(slot['description']) if q.dimension not in ('scalar','unknown')]
    if quantities:
        ok,why=numeric_guard.check(slot['description'],texts)
        if not ok:return 'witness_'+why
    # Narrow literal polarity guard after removing the explicit entity surface.
    from app.chat.grounded_answer import negation_flip
    for text in texts:
        for name in forms(slot['entity']):text=re.sub(re.escape(name),'',text,flags=re.I)
        if negation_flip(slot['description'],[text]):return 'witness_polarity_mismatch'
    return None
