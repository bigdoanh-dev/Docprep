"""Versioned additive medical query expansion. Never a drug-equivalence engine."""
from dataclasses import dataclass
from pathlib import Path
import json,hashlib,re,unicodedata
from functools import lru_cache
from app.chat.normalise import normalise,tokens,STOPWORDS
from app.chat.route_plan import privacy_guard
from app.text import unaccent
from app.errors import ApiError

DICTIONARY=Path(__file__).resolve().parents[2]/'config/retrieval-terms.json'

@lru_cache(maxsize=8)
def _dictionary(path,mtime_ns,size):
    raw=Path(path).read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()

def dictionary():
    stat=DICTIONARY.stat()
    return _dictionary(str(DICTIONARY),stat.st_mtime_ns,stat.st_size)

def folded(text):return ' '.join(unaccent(unicodedata.normalize('NFC',text)).casefold().split())
def phrase(text,term):return bool(re.search(r'(?<!\w)'+re.escape(folded(term))+r'(?!\w)',folded(text)))
def forms(term):
    data,_=dictionary()
    for entry in data['terms']:
        values=[entry['term'],*entry['aliases']]
        if any(folded(term)==folded(v) for v in values):return values
    return [term]

@dataclass(frozen=True)
class Query:
    id: str
    original: str
    expanded: str
    aspect_ids: tuple[str,...]
    tsquery: str
    dictionary_version: str
    dictionary_hash: str


def build(plan,tokenizer,*,max_queries=6,per_query_tokens=128,total_tokens=512):
    data,digest=dictionary();glossary=[{'term':v['term'],'synonyms':v['aliases']} for v in data['terms']]
    aspects={a.id for a in plan.required_aspects};result=[];used=0
    if not plan.retrieval_required or not aspects:raise ApiError(422,'retrieval_plan_required','Cần kế hoạch Retrieval hợp lệ.')
    if not 0<len(plan.search_queries)<=max_queries:raise ApiError(422,'retrieval_query_budget','Vượt giới hạn query.')
    for i,q in enumerate(plan.search_queries,1):
        privacy_guard(q.text)
        if not q.aspect_ids or not set(q.aspect_ids)<=aspects:raise ApiError(422,'retrieval_mapping_invalid','Query không thuộc aspect đã kiểm tra.')
        additions=[]
        for entry in data['terms']:
            if any(phrase(q.text,f) for f in [entry['term'],*entry['aliases']]) and not phrase(q.text,entry['term']):additions.append(entry['term'])
        expanded=q.text+(' — Thuật ngữ: '+'; '.join(additions) if additions else '')
        privacy_guard(expanded);n=tokenizer.count(expanded);used+=n
        if n>per_query_tokens or used>total_tokens:raise ApiError(422,'retrieval_embedding_budget','Query vượt ngân sách tokenizer embedding; không cắt âm thầm.')
        lexical=normalise(q.text+' '+' '.join(additions),glossary)
        # Keep negation, values and units in original/expanded text; add negation to FTS
        # lexemes too. FTS is candidate recall, not logical proof of a negative claim.
        terms=list(dict.fromkeys(lexical.terms+[t for t in tokens(expanded) if t in ('không','khong','chưa','chua')]))
        result.append(Query(f'q{i}',q.text,expanded,tuple(dict.fromkeys(q.aspect_ids)),' | '.join(terms),data['version'],digest))
    if aspects-{a for q in result for a in q.aspect_ids}:raise ApiError(422,'retrieval_aspect_unmapped','Không được bỏ aspect vì ngân sách.')
    return result
