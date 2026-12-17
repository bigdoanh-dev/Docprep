"""Synthetic Router-v2 boundary audit; requires backend test dependencies.

Run in the Compose test service with PYTHONPATH=/srv/backend. No live model,
user account or database writes. Exit 1 means at least one behavioral mismatch.
"""
import argparse
import json
import os
import unicodedata
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=Path('/artifacts/logs/router-regex-audit-latest.json'))
args = parser.parse_args()

os.environ['PHASE_ROUTER_RESOLVER_ENABLED'] = '1'
# Match the current deployment's full RoutePlan planner, not the opt-in compiler.
os.environ.pop('PHASE_ROUTER_ARCHITECTURE', None)
os.environ.pop('PHASE_ROUTER_PROMPT_VERSION', None)
from app.chat import teaching, reference_resolver as rr, conversation_request as cr
from app.chat.route_plan import dependent, format_only
from tests_phase1.test_router import pack_for, plan_for, invoke

cases = []

def check(group, question, expected, fn, severity='medium'):
    try:
        actual = fn()
        error = None
    except Exception as exc:
        actual = None
        error = type(exc).__name__ + ': ' + str(exc)
    cases.append(dict(group=group, question=question, expected=expected, actual=actual,
                      passed=actual == expected and error is None, severity=severity, error=error))

for question, topic in [
    ('Độ nhạy là gì?', 'sang-loc'), ('do nhay', 'sang-loc'),
    ('Se và Sp', 'sang-loc'), ('Hiện mắc và mới mắc', 'dich-te'),
    ('Lịch tiêm vắc-xin', 'tiem-chung'), ('Dengue', 'sot-xuat-huyet'),
    ('Ngộ độc', 'ngo-doc'), ('Hypertension', 'tang-huyet-ap'),
    ('HbA1c', 'dai-thao-duong'), ('Ô nhiễm nước', 'moi-truong'),
    (unicodedata.normalize('NFD', 'Độ nhạy là gì?'), 'sang-loc')]:
    check('topic_keywords', question, topic, lambda q=question: teaching.route(q).get('id'))
for question in ['SpO2', 'Test là gì?', 'se', 'Tôi muốn học', 'Độ nhạy và lịch tiêm chủng']:
    check('topic_abstention', question, 'needs_clarification', lambda q=question: teaching.route(q)['state'])

for question, expected in [
    ('Theo giáo trình, sốt xuất huyết là gì?', ['sốt xuất huyết']),
    ('Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?', ['tăng huyết áp']),
    ('Giải thích Dengue dựa trên nguồn trong thư viện.', ['Dengue']),
    ('Giải thích “Dengue khi mang thai” dựa trên tài liệu trong thư viện.', ['Dengue khi mang thai']),
    ('Giải thích Dengue đối với phụ nữ mang thai.', ['Dengue']),
    ('Giải thích bệnh này.', []),
    ('Mình chưa hiểu, giải thích đơn giản hơn giúp mình', []),
    ('So sánh Dengue và sốt rét về phòng bệnh.', ['Dengue', 'sốt rét']),
    ('Giai thich Dengue', ['Dengue']),
    (unicodedata.normalize('NFD', 'Giải thích Dengue.'), ['Dengue'])]:
    check('named_extraction', question, expected, lambda q=question: rr.named(q))

for question, name in [
    ('Theo giáo trình, sốt xuất huyết là gì?', 'sốt xuất huyết'),
    ('Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?', 'tăng huyết áp'),
]:
    check('clear_topic_route', question, True,
          lambda q=question, n=name: invoke(q, plan_for(q, (n,)))[0].plan is not None, 'high')

for question, expected in [
    ('Bệnh thứ hai', ('entity_or_topic', 2)),
    ('Câu hỏi thứ mười hai', ('turn', 12)),
    ('Chủ đề đầu tiên', ('topic', 1)),
    ('Giải thích “bệnh thứ hai”', None),
    ('Bệnh thứ 1000', ('entity_or_topic', 0)),
    ('Bệnh thứ hai mươi tư', ('entity_or_topic', 24))]:
    check('ordinal', question, expected, lambda q=question: rr.ordinal_request(q))

for question, expected in [
    ('Mình chưa hiểu, giải thích đơn giản hơn giúp mình', True),
    ('Giải thích chi tiết hơn giúp tôi', True),
    ('Giải thích đơn giản hơn về Dengue', False),
    ('Xin chào, Dengue là gì?', False)]:
    check('explanation_followup', question, expected, lambda q=question: cr.explanation_followup(q))

for question, expected in [
    ('Bệnh đó có biến chứng gì?', True),
    ('Bệnh này có biến chứng gì?', True),
    ('Mũi này tiêm khi nào?', True),
    ('Hai chỉ số này khác nhau thế nào?', True),
    ('Giải thích Dengue.', False)]:
    check('dependent_reference', question, expected, lambda q=question: dependent(q))

for marker in ['nếu có thai', 'trong điều kiện mang thai', 'đối với phụ nữ mang thai',
               'khi mang thai', 'ngoại trừ thể nặng', 'trong trường hợp mang thai']:
    question = 'Giải thích Dengue ' + marker + '.'
    plan = plan_for(question, ('Dengue',), resolved='Giải thích Dengue.')
    check('dropped_condition_route', question, False,
          lambda q=question, p=plan: invoke(q, p)[0].plan is not None, 'high')
    # Contrast: a plan retaining the condition should remain usable.
    good = plan_for(question, ('Dengue',), resolved=question)
    good['search_queries'][0]['text'] += ' ' + marker
    check('preserved_condition_route', question, True,
          lambda q=question, p=good: invoke(q, p)[0].plan is not None)

prior = 'Giải thích Dengue.'
for question, expected in [
    ('Định dạng lại câu trả lời thành gạch đầu dòng.', True),
    ('Định dạng lại câu trả lời và bổ sung chẩn đoán.', False),
    ('Định dạng lại câu trả lời và giải thích lý do.', False),
    ('Trình bày lại câu trả lời và phân tích ý nghĩa.', False),
    ('Trình bày lại câu trả lời cho dễ hiểu hơn.', False)]:
    check('format_only_regex', question, expected, lambda q=question: format_only(q), 'high')
    pack = pack_for(question, [prior])
    plan = plan_for(question, ('Dengue',), ('T1',), 'reformat')
    plan.update(retrieval_required=False, search_queries=[], required_aspects=[])
    check('format_route', question, expected,
          lambda q=question, p=plan, ctx=pack: invoke(q, p, ctx)[0].plan is not None, 'high')

for question in ['Bệnh đó có biến chứng gì?', 'Bệnh này có biến chứng gì?', 'Mũi này tiêm khi nào?']:
    check('invalid_router_ambiguous_fallback', question, 'needs_clarification',
          lambda q=question: invoke(q, {})[0].terminal, 'high')

output = {'date': '2026-12-16', 'live_model': False,
          'total': len(cases), 'passed': sum(c['passed'] for c in cases), 'cases': cases}
dest = args.output
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in output.items() if k != 'cases'}, ensure_ascii=False))
for c in cases:
    if not c['passed']:
        print(json.dumps(c, ensure_ascii=False))
raise SystemExit(0 if all(c['passed'] for c in cases) else 1)
