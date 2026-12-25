"""Compile authorized presentation preferences; raw notes never become instructions."""
import re
from dataclasses import replace
from app.chat.teaching import TeachingPolicy, folded


HINTS = {
    'concise': 'Người học muốn câu trả lời ngắn: mỗi ý một câu gọn, chỉ giữ số ý giải thích tối thiểu, bỏ chi tiết câu hỏi không cần. '
               'Vẫn giữ đủ mọi ý nền, mọi mức phân loại, ngưỡng, nhóm và điều kiện được hỏi; giữ khung Bloom hiện tại.',
    'detailed': 'Ưu tiên diễn giải chi tiết và làm rõ các bước khi phù hợp câu hỏi, giữ khung Bloom hiện tại.',
    'examples': 'Ưu tiên làm rõ bằng ví dụ có sẵn trong nguồn; không tạo ví dụ hoặc số liệu mới.',
}


# Whole, simple statements only (folded text): a negation, a second clause or a question never matches.
_WISH = r'(?:(?:hay|vui long) )?(?:(?:toi|minh|em) (?:thich|muon) )?(?:cau )?'
_VERB = r'(?:tra loi|giai thich)(?: cho)?(?: (?:toi|minh|em))?(?: that)? '
FORMS = {
    'concise': _WISH + _VERB + r'(?:ngan gon|ngan|gon)(?: (?:thoi|nhe|hon))*',
    'detailed': _WISH + _VERB + r'chi tiet(?: (?:nhe|hon))*',
    'examples': r'(?:toi|minh|em) (?:thich|muon)(?: co)? vi du(?: minh hoa)?',
}


def hint(content):
    text = folded(content)
    return next((name for name, form in FORMS.items() if re.fullmatch(form, text)), None)


def preferences(context):
    if not context.get('policy', {}).get('personalization_allowed'):
        return ()
    # Match whole, simple preference statements only. Unknown/compound/negative
    # notes remain data for the Router, not instructions to the answer generator.
    selected = []
    dimensions = set()
    for item in context.get('authorized_learner_preferences', []):
        if (item.get('verification') != 'user_preference' or item.get('medical_evidence') is not False
                or item.get('source') != 'explicit_user_note'):
            continue
        name = hint(item.get('content', ''))
        dimension = 'length' if name in ('concise', 'detailed') else name
        if name and dimension not in dimensions:
            selected.append(name)
            dimensions.add(dimension)
    return tuple(selected)


def with_preferences(policy, hints, payload):
    # An explicit presentation request on this turn takes priority over Memory.
    if not isinstance(policy, TeachingPolicy):
        return policy
    mode = payload.get('mode', 'auto')
    if mode in ('don_gian', 'ngan_gon'):
        # Apply after Router/retrieval preparation too: those paths create a new
        # policy with preference=auto. Never change the measured Bloom/profile.
        return replace(policy, preference='basic' if mode == 'don_gian' else 'concise', memory_hints=())
    if payload.get('detail') or mode != 'auto':
        return replace(policy, memory_hints=())
    if not hints:
        return policy
    return replace(policy, memory_hints=tuple(h for h in hints if h in HINTS))


def apply(prepared, hints, payload):
    # Grounded prompts are packed/budgeted earlier in evidence_stage.
    if prepared.grounded is not None:
        return
    prepared.policy = with_preferences(prepared.policy, hints, payload)
    if not isinstance(prepared.policy, TeachingPolicy):
        return
    prepared.teaching = {**(prepared.teaching or {}), **prepared.policy.metadata()}
    # The base answer follows the preference too: it is what the learner reads when no lesson passes its checks.
    if prepared.policy.memory_hints and prepared.system:
        prepared.system += '\n\n' + '\n'.join(HINTS[h] for h in prepared.policy.memory_hints)
