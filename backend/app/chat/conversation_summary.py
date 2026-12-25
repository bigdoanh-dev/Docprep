"""Source-linked dialogue recap. No generated facts, model calls or medical evidence.

Both sides of the conversation are summarized by selecting complete source sentences.
Offsets refer to cleaned originals, not model-supplied text. Full originals remain the
authority; omissions and historical answer verification are explicit.
"""
import re
from app.privacy import clean
from app.chat.dialogue_memory import authorized_answer
from app.chat.conversation_request import clauses

SCHEMA = 'conversation.summary.v2'
METHOD = 'extractive-dialogue-v2'


def spans_of(text):
    """(start, end) of each sentence or line, without surrounding space."""
    pieces = []
    start = 0
    for match in re.finditer(r'\n+|(?<=[.!?])\s+(?=[A-ZÀ-ỸĐ])', text):
        pieces.append((start, match.start()))
        start = match.end()
    pieces.append((start, len(text)))
    found = []
    for lo, hi in pieces:
        raw = text[lo:hi]
        lo += len(raw) - len(raw.lstrip())
        hi -= len(raw) - len(raw.rstrip())
        if lo < hi:
            found.append((lo, hi))
    return found


def quotes(text, *, budget=600, maximum=3):
    """Keep whole sentences/paragraphs, including negation, numbers and units.

    Never shorten an overlong sentence into a different proposition. In that case
    return an explicit omission and let the caller link to the original turn.
    """
    text = clean(text or '')
    candidates = spans_of(text)
    # The opening frames the answer, the end often preserves qualifications.
    # Middle sentences with conditions/negation/numbers are preferred to filler.
    priority = sorted(range(len(candidates)), key=lambda i: (
        i == 0,
        bool(re.search(r'\b(?:không|chưa|nếu|chỉ|trừ|nhưng)\b|\d', text[slice(*candidates[i])], re.I)),
        i == len(candidates) - 1,
        -i), reverse=True)
    selected = []
    used = 0
    for i in priority:
        lo, hi = candidates[i]
        if len(selected) < maximum and used + hi - lo <= budget:
            selected.append((lo, hi))
            used += hi - lo
    selected.sort()
    spans = [{'text': text[lo:hi], 'start': lo, 'end': hi} for lo, hi in selected]
    return spans, len(selected) < len(candidates)


def key_sentence(question, answer):
    """Answers lead with the answer: the first sentence bringing a number the question did not mention."""
    text = re.sub(r'\s*\[\d+\]', '', clean(answer or ''))
    # Headings ("Trả lời trực tiếp") carry no full stop.
    found = [s for s in (text[lo:hi] for lo, hi in spans_of(text)) if s.endswith(('.', '!', '?'))]
    asked = set(re.findall(r'\d+', question))
    return next((s for s in found if set(re.findall(r'\d+', s)) - asked), found[0] if found else '')


def brief(entries, answers):
    """The 30-second view: one original sentence per turn, grouped by topic.

    Nothing is rewritten, so no number or condition appears that the conversation did not say.
    `answers` holds only the answers the learner may currently reuse.
    """
    groups = {}
    topic = None
    for e in entries:
        correction = e['action'] == 'correct'
        # "Không phải độ 2 mà là độ 3" belongs to the topic it corrects.
        topic = topic if correction and topic else e['topic'] or topic
        said = key_sentence(e['question'], answers.get(e['source_turn_id'])) if e['terminal_state'] == 'answered' else ''
        asked = e['question'] or 'câu hỏi dài, xem trong lịch sử'
        if said:
            said += '' if e['assistant_verification'] == 'historically_corpus_supported' else ' (chưa kiểm chứng)'
        elif e['terminal_state'] in ('needs_clarification', 'insufficient_evidence'):
            said = 'Chưa trả lời được: ' + asked
        else:
            said = 'Bạn hỏi: ' + asked
        groups.setdefault(topic or 'Nội dung khác', []).append(
            {'turn': e['turn'], 'text': (f'Đính chính (bạn nói “{asked.rstrip(".")}”): ' if correction else '') + said})
    return [{'title': title, 'points': points} for title, points in groups.items()]


def build(sources, authorization, *, pending=None):
    entries = []
    topics = {}
    corrections = []
    unresolved = {}
    active = None
    for row in sources:
        ident = str(row['id'])
        obs = row.get('observation') or {}
        permitted = authorized_answer(row, authorization)
        # A personalized annotation is subject to the same historical grant as
        # its answer. Never reveal private topic labels after revoke/regrant.
        if obs.get('scope') == 'personalization' and not permitted:
            obs = {}
        topic = clean(obs.get('topic') or '') or active
        if topic:
            active = topic
            topics.setdefault(topic, []).append(ident)
        question = clean(row['question'])
        qquotes, qtruncated = quotes(question, budget=450, maximum=2)
        aquotes, atruncated = quotes(row.get('answer'), budget=650) if permitted else ([], False)
        checked = row.get('state') == 'answered' and bool(row.get('claims_checked')) and bool(row.get('citations'))
        conditions = clauses(question)[1]
        entry = {
            'source_turn_id': ident, 'turn': str(row.get('session_ordinal', row['seq'])), 'topic': topic,
            'question': ' '.join(q['text'] for q in qquotes), 'question_quotes': qquotes,
            'assistant': '\n'.join(q['text'] for q in aquotes) if permitted else None,
            'assistant_quotes': aquotes, 'conditions': conditions,
            'action': obs.get('action', 'continue'), 'terminal_state': row.get('state'),
            'truncated': qtruncated, 'assistant_truncated': atruncated,
            'verification': 'learner_statement',
            'assistant_verification': 'historically_corpus_supported' if checked else 'unverified_ai_claim',
            'personalized_answer_omitted': not permitted, 'medical_evidence': False,
        }
        entries.append(entry)
        if obs.get('action') == 'correct':
            corrections.append({'source_turn_id': ident, 'question': entry['question'], 'topic': topic})
        key = topic or ident
        if row.get('state') in ('needs_clarification', 'insufficient_evidence'):
            unresolved[key] = {'source_turn_id': ident, 'question': entry['question'],
                               'status': row['state'], 'topic': topic}
        elif row.get('state') == 'answered':
            unresolved.pop(key, None)
        if obs.get('action') == 'cancel':
            unresolved.clear()
    return {
        'schema': SCHEMA, 'method': METHOD, 'entries': entries,
        'topics': [{'title': title, 'source_turn_ids': ids} for title, ids in topics.items()],
        'corrections': corrections, 'open_items': list(unresolved.values()),
        'pending': pending, 'covered_turn_ids': [str(r['id']) for r in sources],
        'verification': 'conversation_only', 'medical_evidence': False,
    }


def page(conn, learner_id, session_id, *, after=0, limit=20, state_version=None, memory_revision=None):
    from app.chat.dialogue_memory import recover
    from app.repo import dialogue, memory_control
    from app.errors import ApiError
    session, auth, state, _, rows, _, _ = recover(conn, learner_id, session_id)
    revision = memory_control.revision(conn, learner_id)
    if ((state_version is not None and state_version != session['state_version']) or
            (memory_revision is not None and memory_revision != revision)):
        raise ApiError(409, 'summary_changed', 'Hội thoại hoặc bộ nhớ đã thay đổi. Hãy tải lại bản tóm tắt.')
    remaining = [r for r in rows if r['seq'] > after]
    chosen = remaining[:limit]
    sources = dialogue.original(conn, learner_id, session_id, [str(r['id']) for r in chosen])
    if len(sources) != len(chosen):
        raise ApiError(409, 'summary_source_missing', 'Nguồn hội thoại đã thay đổi; hãy tải lại.')
    positions = {str(r['id']):r['session_ordinal'] for r in chosen}
    for source in sources:
        source['session_ordinal'] = positions[str(source['id'])]
    data = build(sources, auth, pending=state.pending_clarification)
    data['brief'] = brief(data['entries'], {str(r['id']): r['answer'] for r in sources if authorized_answer(r, auth)})
    return {'summary': data, 'state_version': session['state_version'], 'memory_revision': revision,
            'total_visible_turns': len(rows), 'next_cursor': chosen[-1]['seq'] if len(remaining) > limit else None}
