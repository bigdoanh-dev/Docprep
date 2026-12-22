"""Source-bound teaching input; it never invents facts or infers an assessment.

Base claims are preserved with their original passage IDs. Extra retrieved
passages may support explanation only when their topic metadata agrees. Sentence
splitting records explicit question clauses, not a semantic intent classifier.
"""
import re
from app.chat import teaching
from app.chat.postcheck import numbers_in


def requirements(question):
    clauses = list(dict.fromkeys(s.strip() for s in re.split(r'(?<=[.!?])\s+', question.strip()) if s.strip()))
    out = []
    for text in clauses:
        # Split only an explicit request to explain BOTH items. Keep the full
        # clause as context; ordinary comparisons must remain comparisons.
        explicit = re.search(r'\bgiải thích\s+cả\s+(.+?)\s+và\s+(.+?)[.!?]*$', text, re.I)
        focuses = [part.strip(' “”.!?') for part in explicit.groups()] if explicit else []
        for focus in focuses or [None]:
            requirement = {'id': f'q{len(out)}', 'text': text}
            if focus:
                requirement['focus'] = focus
            out.append(requirement)
    return out


def sources(passages, claims, policy):
    cited = {pid for c in claims for pid in c.passage_ids}
    base = [p for p in passages if p.id in cited]
    topic = {'id': policy.topic_id or '', 'label': policy.topic_label or ''}
    topic['scope'] = teaching.topic_scope(topic)
    support = [p for p in passages if p.id not in cited and policy.topic_id and teaching.on_topic(topic, p)]
    return base, support


def packet(question, claims, refs):
    base = []
    for i, claim in enumerate(claims):
        # Suggestions retain provenance and all numbers; they are not semantic certification.
        candidates = [key for key, ref in refs.items() if ref['passage_id'] in claim.passage_ids
                      and numbers_in(claim.text) <= numbers_in(ref['quote'])]
        base.append({'id': f'c{i}', 'text': claim.text, 'passage_ids': claim.passage_ids,
                     'reference_candidates': candidates})
    return {'version': 'teaching-content-v1', 'question_requirements': requirements(question),
            'base_claims': base,
            'rule': 'Mỗi yêu cầu phải được trả lời hoặc nêu rõ phần thiếu căn cứ. Mã gợi ý chưa chứng minh đúng nghĩa; chọn đủ trích đoạn hỗ trợ từng ý.'}
