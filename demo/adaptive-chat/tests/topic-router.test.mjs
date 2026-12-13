import test from 'node:test';
import assert from 'node:assert/strict';
import { keywordMatches, routeTopic, routingTopics } from '../topic-router.mjs';
import { normalizeProfiles, SAMPLES } from '../profiles.mjs';
import { readFile } from 'node:fs/promises';
import { TEACHING_STANDARDS } from '../profiles.mjs';
import { TOPIC_RULES } from '../topic-router.mjs';

const profiles = normalizeProfiles(SAMPLES[1].snapshot);
const route = extra => routeTopic({ question: '', topicId: 'auto', profiles, ...extra });

test('Python integration consumes exactly the same exported topic and teaching rules', async () => {
  const exported = JSON.parse(await readFile(new URL('../../../backend/config/adaptive-teaching.json', import.meta.url), 'utf8'));
  assert.deepEqual(exported.topics, TOPIC_RULES);
  assert.deepEqual(exported.standards, TEACHING_STANDARDS);
});

test('distinct terminology identifies each supported subject, with accents, English and punctuation variants', () => {
  const cases = [
    ['Độ nhạy và độ đặc hiệu khác nhau thế nào?', 'sang-loc'],
    ['do dac hieu la gi?', 'sang-loc'], ['Specificity / sensitivity?', 'sang-loc'], ['PPV là gì?', 'sang-loc'],
    ['Phân biệt tỷ lệ hiện mắc và mới mắc', 'dich-te'], ['case-control study', 'dich-te'],
    ['Lịch tiêm vắc-xin mũi sơ sinh?', 'tiem-chung'], ['VACCINE', 'tiem-chung'],
    ['Dấu hiệu sốt xuất huyết?', 'sot-xuat-huyet'], ['Dengue', 'sot-xuat-huyet'],
    ['ngo doc thuc pham', 'ngo-doc'], ['Chất độc', 'ngo-doc'],
    ['Tăng huyết áp là gì?', 'tang-huyet-ap'], ['Hypertension', 'tang-huyet-ap'],
    ['Đái tháo đường', 'dai-thao-duong'], ['HbA1c có ý nghĩa gì?', 'dai-thao-duong'],
    ['Sức khỏe môi trường?', 'moi-truong'], ['o nhiem khong khi', 'moi-truong'],
    ['Environmental health', 'moi-truong'], ['Xử lý nước thải?', 'moi-truong'],
  ];
  for (const [question, id] of cases) {
    const result = route({ question });
    assert.equal(result.state, 'resolved', question);
    assert.equal(result.topicId, id, question);
    assert.equal(result.method, 'keywords');
  }
});

test('short ambiguous words, substrings and Vietnamese sẽ are not subject evidence', () => {
  for (const question of ['Test là gì?', 'Tỷ lệ bao nhiêu?', 'Kết quả dương tính', 'Tôi sẽ học gì?', 'toi se hoc gi', 'Selenium', 'SpO2', 'huyết áp', 'đường huyết', 'OR RR']) {
    assert.deepEqual(keywordMatches(question), [], question);
    assert.equal(route({ question }).state, 'needs_clarification');
  }
  for (const question of ['Se và Sp khác gì?', '(Se)?', 'Sp là gì?']) assert.equal(route({ question }).topicId, 'sang-loc');
});

test('multiple subjects require clarification even if one keyword is repeated many times', () => {
  const result = route({ question: 'Độ nhạy, độ đặc hiệu, độ nhạy và lịch tiêm chủng?' });
  assert.equal(result.state, 'needs_clarification');
  assert.equal(result.method, 'ambiguous');
  assert.deepEqual(result.candidates.map(c => c.id), ['sang-loc', 'tiem-chung']);
  assert.equal(result.topicId, undefined);
});

test('generic follow-ups use previous user subject; explicit new terminology drops the old context', () => {
  const history = [{ role: 'user', text: 'Độ nhạy là gì?', topicId: 'sang-loc' },
    { role: 'assistant', text: 'Từ không liên quan: tiêm chủng.' }];
  const next = route({ question: 'Giải thích thêm', history });
  assert.equal(next.topicId, 'sang-loc'); assert.equal(next.method, 'followup');
  assert.equal(next.expandFollowup, true); assert.deepEqual(next.history, history);
  const changed = route({ question: 'Còn lịch tiêm vắc xin thì sao?', history });
  assert.equal(changed.topicId, 'tiem-chung'); assert.equal(changed.expandFollowup, false);
  assert.deepEqual(changed.history, []);
  assert.equal(route({ question: 'Còn thời tiết thì sao?', history }).state, 'needs_clarification');
  assert.equal(route({ question: 'Giải thích thêm' }).state, 'needs_clarification');
  assert.equal(route({ question: 'Giải thích thêm', history: [{ role: 'assistant', text: 'Độ nhạy' }] }).state, 'needs_clarification');
});

test('untagged user context can resolve follow-ups but does not jump past an unrelated question', () => {
  const history = [{ role: 'user', text: 'Độ đặc hiệu là gì?' }, { role: 'user', text: 'Nói rõ hơn' }];
  assert.equal(route({ question: 'Tại sao?', history }).topicId, 'sang-loc');
  history.push({ role: 'user', text: 'Thời tiết hôm nay?' });
  assert.equal(route({ question: 'Tại sao?', history }).state, 'needs_clarification');
});

test('recognized subjects map to imported topic IDs and duplicate scope mappings are not guessed', () => {
  const custom = structuredClone(profiles);
  for (const profile of [custom.learningProfile, custom.mockExamProfile]) profile.topics[0].topicId = 'topic-custom';
  assert.equal(route({ question: 'Độ nhạy?', profiles: custom }).topicId, 'topic-custom');
  assert.ok(routingTopics(custom).some(t => t.id === 'topic-custom'));
  custom.learningProfile.topics.push({ ...custom.learningProfile.topics[0], topicId: 'other-screening' });
  const result = route({ question: 'Độ nhạy?', profiles: custom });
  assert.equal(result.state, 'needs_clarification');
  assert.deepEqual(result.candidates.map(t => t.id), ['topic-custom', 'other-screening']);
});

test('a supported subject without a learner profile remains routable; unsupported imported topics remain manual options', () => {
  assert.equal(route({ question: 'Tiểu đường?', profiles: null }).topicId, 'dai-thao-duong');
  const custom = structuredClone(profiles);
  custom.learningProfile.topics.push({ topicId: 'custom-env', topicLabel: 'Sức khỏe môi trường' });
  assert.ok(routingTopics(custom).some(t => t.id === 'custom-env'));
  assert.equal(route({ question: 'Môi trường?', profiles: custom }).topicId, 'custom-env');
  custom.learningProfile.topics.push({ topicId: 'dinh-duong', topicLabel: 'Dinh dưỡng' });
  assert.ok(routingTopics(custom).some(t => t.id === 'dinh-duong'));
  assert.equal(route({ question: 'Dinh dưỡng?', profiles: custom }).state, 'needs_clarification');
});

test('manual subject overrides automatic matching and does not carry context from another resolved subject', () => {
  const result = route({ question: 'Độ nhạy và lịch tiêm?', topicId: 'tiem-chung',
    history: [{ role: 'user', text: 'Độ nhạy?', topicId: 'sang-loc' }] });
  assert.equal(result.method, 'manual'); assert.equal(result.topicId, 'tiem-chung');
  assert.deepEqual(result.history, []);
});
