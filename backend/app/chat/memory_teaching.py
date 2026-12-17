"""Compile authorized presentation preferences; raw notes never become instructions."""
from dataclasses import replace
from app.chat.teaching import TeachingPolicy, folded


HINTS = {
    'concise': 'Ưu tiên diễn đạt ngắn gọn, giữ đủ ý và bước hỗ trợ cần cho mức Bloom hiện tại.',
    'detailed': 'Ưu tiên diễn giải chi tiết và làm rõ các bước khi phù hợp câu hỏi, giữ khung Bloom hiện tại.',
    'examples': 'Ưu tiên làm rõ bằng ví dụ có sẵn trong nguồn; không tạo ví dụ hoặc số liệu mới.',
}


def preferences(context):
    if not context.get('policy', {}).get('personalization_allowed'):
        return ()
    # Match whole, simple preference statements only. Unknown/compound/negative
    # notes remain data for the Router, not instructions to the answer generator.
    forms = {
        'toi thich cau tra loi ngan': 'concise',
        'toi thich giai thich chi tiet': 'detailed',
        'toi thich vi du minh hoa': 'examples',
    }
    selected = []
    dimensions = set()
    for item in context.get('authorized_learner_preferences', []):
        if (item.get('verification') != 'user_preference' or item.get('medical_evidence') is not False
                or item.get('source') != 'explicit_user_note'):
            continue
        hint = forms.get(folded(item.get('content', '')).strip(' .!?'))
        dimension = 'length' if hint in ('concise', 'detailed') else hint
        if hint and dimension not in dimensions:
            selected.append(hint)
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
