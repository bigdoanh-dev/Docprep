import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { loadSeedCorpus, retrieve } from '../corpus.mjs';
import { normalizeProfiles, teachingPolicy, SAMPLES } from '../profiles.mjs';
import { runChat, lexicalCheck, validateQuestion } from '../engine.mjs';
import { createDemoServer, timeoutLimits } from '../server.mjs';
import { VerifiedBaseCache } from '../base-cache.mjs';
import { ollamaComplete, probeOllama, validateConnection } from '../ollama.mjs';
import { lessonFixture, groundedLessonFixture, reasoningFixture } from './lesson-fixture.mjs';
import { basicWording, foundationReferences } from '../pedagogy.mjs';

const corpus = await loadSeedCorpus(new URL('../../../backend/seed/content/documents.yaml', import.meta.url));
const question = 'Độ nhạy và độ đặc hiệu khác nhau thế nào?';
const passage = retrieve(corpus, question, 'sang-loc').passages[0];
const quote = passage.text.split('. ')[0];
const baseClaim = { text: quote, passage_ids: [passage.id] };
const prompts = { answer: 'answer', check: 'check', render: 'render' };
function fakeModel(overrides = {}) {
  const calls = [];
  const complete = async request => {
    calls.push(request);
    if (overrides[request.task]) return { text: await overrides[request.task](request), tokensIn: 10, tokensOut: 10 };
    const data = request.task === 'answer' ? { claims: [baseClaim], evidence: [{ passage_id: passage.id, quote }] }
      : request.task === 'render' ? request.schema?.properties.lesson ? groundedLessonFixture(passage, quote) : reasoningFixture(passage, quote)
        : { verdicts: [...request.user.matchAll(/^Claim (\d+):/gm)].map(m => ({ i: Number(m[1]), verdict: 'yes' })) };
    return { text: JSON.stringify(data), tokensIn: 10, tokensOut: 10 };
  };
  return { complete, calls };
}
const body = (extra = {}) => ({ question, topicId: 'sang-loc', profileKind: 'learning', profiles: SAMPLES[1].snapshot, ...extra });
const deps = model => ({ corpus, prompts, complete: model.complete });

test('automatic topic routing precedes retrieval, lower-profile selection and cache; direct Bloom stays explicit', async () => {
  const model = fakeModel();
  const dependencies = { ...deps(model), baseCache: new VerifiedBaseCache(), modelIdentity: { model: 'controlled' } };
  const automatic = await runChat(body({ topicId: undefined, profileKind: 'lower' }), dependencies);
  assert.equal(automatic.topicId, 'sang-loc');
  assert.equal(automatic.topicRouting.method, 'keywords');
  assert.equal(automatic.answers[0].policy.bloom, 'B2');
  assert.equal(automatic.answers[0].policy.profileKind, 'mock_exam');
  assert.ok(automatic.passages.every(p => p.documentId === 'DT-DEMO' && p.chapter.includes('Sàng lọc')));
  const manual = await runChat(body({ profileKind: 'lower' }), dependencies);
  assert.equal(manual.baseCache.hit, true);
  const comparison = await runChat(body({ topicId: 'auto', compare: ['B1', 'B4'] }), dependencies);
  assert.equal(comparison.baseCache.hit, true);
  assert.deepEqual(comparison.answers.map(a => a.policy.bloom), ['B1', 'B4']);
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
});

test('unmatched or ambiguous automatic topics stop without model calls or cache writes; manual choice can resume', async () => {
  const model = fakeModel(), events = [];
  const dependencies = { ...deps(model), baseCache: { get: () => assert.fail('no cache lookup'), set: () => assert.fail('no cache write') },
    modelIdentity: { model: 'controlled' }, publish: (event, data) => events.push({ event, data }) };
  for (const question of ['Tỷ lệ là gì?', 'Độ nhạy và lịch tiêm chủng có ý nghĩa gì?']) {
    const result = await runChat(body({ question, topicId: 'auto', expandFollowup: true,
      topicRouting: { state: 'resolved', topicId: 'sang-loc' } }), dependencies);
    assert.equal(result.state, 'needs_clarification'); assert.deepEqual(result.answers, []);
    assert.equal(result.totalModelCalls, 0);
    assert.equal(events.at(-1).event, 'topic');
  }
  assert.equal(model.calls.length, 0);
  assert.equal((await runChat(body(), deps(model))).answers[0].state, 'answered');
  const declined = await runChat(body({ question: 'Tôi bị đau bụng nên uống thuốc gì?', topicId: 'auto' }), deps(model));
  assert.equal(declined.answers[0].state, 'declined');
});

test('follow-up retrieval uses earlier user question while a subject switch removes it from the model context', async () => {
  const history = [{ role: 'user', text: question, topicId: 'sang-loc' }, { role: 'assistant', text: quote, topicId: 'sang-loc' }];
  const model = fakeModel();
  const followup = await runChat(body({ question: 'Giải thích thêm', topicId: 'auto', history }), deps(model));
  assert.equal(followup.topicRouting.method, 'followup');
  assert.equal(followup.passages[0].documentId, 'DT-DEMO');
  assert.ok(model.calls.find(c => c.task === 'answer').user.includes(question));
  const switchedModel = fakeModel({ answer: request => {
    assert.ok(!request.user.includes(question));
    assert.ok(request.user.includes('Tiêm chủng')); return JSON.stringify({ insufficient: true });
  } });
  const switched = await runChat(body({ question: 'Còn lịch tiêm vắc xin thì sao?', topicId: 'auto', history,
    expandFollowup: true }), deps(switchedModel));
  assert.equal(switched.topicId, 'tiem-chung');
  assert.equal(switched.answers[0].policy.topicId, 'tiem-chung');
});

test('invalid topic labels and history topic tags fail validation rather than reaching routing or model calls', () => {
  for (const extra of [{ topicId: {} }, { topicId: '' }, { topicLabel: {} }, { history: [{ role: 'user', text: 'x', topicId: {} }] }]) {
    assert.throws(() => validateQuestion(body(extra)));
  }
  assert.equal(validateQuestion(body({ topicId: undefined })).topicId, 'auto');
});

test('local model deadlines stay bounded and preserve defaults when not configured', () => {
  assert.deepEqual(timeoutLimits(), { modelTimeoutMs: 90000, baseTimeoutMs: 90000, variantTimeoutMs: 120000 });
  assert.deepEqual(timeoutLimits({ DEMO_MODEL_TIMEOUT_MS: '180000', DEMO_BASE_TIMEOUT_MS: '180000', DEMO_VARIANT_TIMEOUT_MS: '300000' }),
    { modelTimeoutMs: 180000, baseTimeoutMs: 180000, variantTimeoutMs: 300000 });
  for (const value of ['NaN', 'Infinity', '-1', '0', '999', '600001', '2000.5']) {
    assert.throws(() => timeoutLimits({ DEMO_VARIANT_TIMEOUT_MS: value }), /DEMO_VARIANT_TIMEOUT_MS/);
  }
});

test('chat defaults to the lower topic profile, reuses a checked base and preserves direct Bloom comparisons', async () => {
  const model = fakeModel();
  const dependencies = { ...deps(model), baseCache: new VerifiedBaseCache(), modelIdentity: { model: 'controlled' } };
  const manual = await runChat(body({ profileKind: 'learning' }), dependencies);
  assert.equal(manual.answers[0].policy.bloom, 'B4');
  for (const profileKind of ['lower', undefined]) {
    const result = await runChat(body({ profileKind }), dependencies);
    assert.equal(result.answers[0].policy.bloom, 'B2');
    assert.equal(result.answers[0].policy.profileKind, 'mock_exam');
    assert.equal(result.answers[0].adapted, true);
    assert.equal(result.baseCache.hit, true);
  }
  const direct = await runChat(body({ profileKind: 'lower', compare: ['B1', 'B4'] }), dependencies);
  assert.deepEqual(direct.answers.map(a => a.policy.bloom), ['B1', 'B4']);
  assert.ok(direct.answers.every(a => a.policy.selectionSource === 'manual_bloom' && a.adapted));
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
});

test('changing Bloom reuses the verified base and citations but still renders and checks new teaching', async () => {
  const model = fakeModel(), events = [];
  const dependencies = { ...deps(model), baseCache: new VerifiedBaseCache(), modelIdentity: { model: 'qwen', url: 'http://localhost' },
    publish: (event, data) => events.push({ event, data }) };
  const first = await runChat(body({ compare: ['B1'] }), dependencies);
  const before = model.calls.length;
  const second = await runChat(body({ compare: ['B4'], profileKind: 'mock_exam', preference: 'concise' }), dependencies);
  assert.equal(first.baseCache.hit, false);
  assert.equal(second.baseCache.hit, true);
  assert.deepEqual(second.base, first.base);
  assert.deepEqual(second.passages, first.passages);
  assert.deepEqual(second.answers[0].citations, first.answers[0].citations);
  assert.equal(second.answers[0].policy.bloom, 'B4');
  assert.equal(second.answers[0].adapted, true);
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
  assert.deepEqual(model.calls.slice(before).map(c => c.task), ['render', 'check']);
  assert.equal(second.totalModelCalls, 2);
  assert.ok(events.filter(e => e.event === 'base').at(-1).data.baseCache.hit);
});

test('question, topic, context, source metadata, source text, any prompt and model configuration invalidate the base', async () => {
  const model = fakeModel(), baseCache = new VerifiedBaseCache();
  const dependencies = { ...deps(model), baseCache, modelIdentity: { model: 'qwen', url: 'http://localhost', options: { num_ctx: 4096 } } };
  const original = body({ compare: ['baseline'] });
  await runChat(original, dependencies);
  const changedCorpus = structuredClone(corpus);
  changedCorpus.find(p => p.id === passage.id).text += ' Thông tin bổ sung.';
  const changedMetadata = structuredClone(corpus);
  changedMetadata.find(p => p.id === passage.id).document += ' (bản mới)';
  const cases = [
    [{ ...original, question: question + ' Giải thích thêm.' }, dependencies],
    [{ ...original, topicId: 'moi-truong' }, dependencies],
    [{ ...original, topicLabel: 'Sàng lọc mới' }, dependencies],
    [{ ...original, history: [{ role: 'user', text: 'Câu hỏi trước' }] }, dependencies],
    [original, { ...dependencies, corpus: changedCorpus }],
    [original, { ...dependencies, corpus: changedMetadata }],
    ...['answer', 'check', 'render', 'foundation'].map(key => [original, { ...dependencies, prompts: { ...prompts, [key]: 'new prompt ' + key } }]),
    [original, { ...dependencies, modelIdentity: { ...dependencies.modelIdentity, model: 'other' } }],
    [original, { ...dependencies, modelIdentity: { ...dependencies.modelIdentity, url: 'http://other' } }],
    [original, { ...dependencies, modelIdentity: { ...dependencies.modelIdentity, options: { num_ctx: 2048 } } }],
  ];
  for (const [input, deps] of cases) assert.equal((await runChat(input, deps)).baseCache.hit, false);
  assert.equal((await runChat(original, dependencies)).baseCache.hit, true);
});

test('failed verification, checker errors and cancelled base generation cannot poison the cache', async () => {
  for (const failure of ['rejected', 'error', 'cancelled']) {
    const controller = new AbortController();
    const dependencies = { corpus, prompts, baseCache: new VerifiedBaseCache(), modelIdentity: { model: 'qwen' } };
    const bad = fakeModel({ check: () => {
      if (failure === 'error') throw new Error('checker unavailable');
      if (failure === 'cancelled') controller.abort();
      return JSON.stringify({ verdicts: { 0: failure === 'rejected' ? 'no' : 'yes' } });
    } });
    const input = body({ compare: ['baseline'] });
    const failed = runChat(input, { ...dependencies, complete: bad.complete, signal: controller.signal });
    if (failure === 'rejected') assert.equal((await failed).answers[0].state, 'insufficient_evidence');
    else await assert.rejects(failed);
    const good = fakeModel();
    const retry = await runChat(input, { ...dependencies, complete: good.complete });
    assert.equal(retry.baseCache.hit, false);
    assert.deepEqual(good.calls.map(c => c.task), ['answer', 'check']);
  }
});

test('a reused base remains isolated from mutations to previously returned citations and cached sources', async () => {
  const model = fakeModel();
  const dependencies = { ...deps(model), corpus: structuredClone(corpus), baseCache: new VerifiedBaseCache(), modelIdentity: { model: 'qwen' } };
  const input = body({ compare: ['baseline'] });
  const first = await runChat(input, dependencies);
  const expected = structuredClone(first);
  first.answers[0].citations[0].quote = 'corrupted';
  const second = await runChat(input, dependencies);
  assert.equal(second.baseCache.hit, true);
  assert.deepEqual(second.answers[0].citations, expected.answers[0].citations);
  second.passages[0].text = 'corrupted';
  const third = await runChat(input, dependencies);
  assert.equal(third.baseCache.hit, true);
  assert.deepEqual(third.passages, expected.passages);
});

test('seed corpus preserves six document sources and has screening passages', () => {
  assert.equal(new Set(corpus.map(p => p.documentId)).size, 6);
  assert.equal(corpus.length, 42);
  assert.ok(passage.text.includes('độ nhạy'));
  assert.ok(corpus.every(p => p.document && p.id && p.text));
});

test('retrieval respects topic boundaries and Vietnamese without diacritics', () => {
  assert.ok(retrieve(corpus, 'Do nhay va do dac hieu khac nhau the nao?', 'sang-loc').passages.length);
  assert.ok(retrieve(corpus, 'tỷ lệ hiện mắc mới mắc', 'dich-te').passages.length);
  assert.ok(retrieve(corpus, 'Viêm gan B mũi sơ sinh khi nào?', 'tiem-chung').passages.some(p => p.id === 'tc-p02'));
  assert.equal(retrieve(corpus, question, 'moi-truong', 'Môi trường').passages.length, 0);
  assert.ok(retrieve(corpus, question, 'sang-loc').passages.every(p => p.chapter.includes('Sàng lọc')));
});

test('imports full assessment output, profiles.json and one standalone profile', () => {
  for (const input of [SAMPLES[1].snapshot, { profiles: SAMPLES[1].snapshot }, SAMPLES[1].snapshot.learningProfile]) {
    assert.equal(normalizeProfiles(input).learningProfile.topics[0].estimatedBloomLevel, 'B4');
  }
  const normalized = normalizeProfiles(SAMPLES[1].snapshot);
  assert.deepEqual(normalizeProfiles(normalized), normalized);
});

test('retrieval avoids adjacent indices but keeps sources for a cross-section comparison', () => {
  const focused = retrieve(corpus, `${question} Giải thích cả bỏ sót người bệnh và dương tính giả`, 'sang-loc');
  assert.deepEqual(focused.passages.map(p => p.id), ['dt-p13']);
  const comparison = retrieve(corpus, 'Độ nhạy và giá trị dự đoán dương khác nhau thế nào?', 'sang-loc');
  assert.ok(comparison.passages.some(p => p.id === 'dt-p13'));
  assert.ok(comparison.passages.some(p => p.id === 'dt-p14'));
});

test('rejects raw response inputs, duplicate topics and B6 without guessing', () => {
  assert.throws(() => normalizeProfiles({ bank: {}, responses: [] }), /profiles.json/);
  const input = structuredClone(SAMPLES[1].snapshot);
  input.learningProfile.topics[0].bloomEstimate.estimatedBloomLevel = 'B6';
  assert.throws(() => normalizeProfiles(input), /B1–B5/);
  input.learningProfile.topics[0].bloomEstimate.estimatedBloomLevel = 'B4';
  input.learningProfile.topics.push(input.learningProfile.topics[0]);
  assert.throws(() => normalizeProfiles(input), /không trùng/);
});

test('selects separate learning and exam policies, not an average', () => {
  const p = normalizeProfiles(SAMPLES[1].snapshot);
  assert.equal(teachingPolicy(p, 'learning', 'sang-loc').depth, 'advanced');
  assert.equal(teachingPolicy(p, 'mock_exam', 'sang-loc').depth, 'foundation');
  assert.equal(teachingPolicy(p, 'learning', 'missing').depth, 'neutral');
});

test('exported mock JSON files import as separate profiles with consistent evidence counts', async () => {
  for (const sample of SAMPLES) {
    const raw = JSON.parse(await readFile(new URL(`../mock-profiles/${sample.id}.json`, import.meta.url), 'utf8'));
    assert.equal(raw.mockData.synthetic, true);
    const normalized = normalizeProfiles(raw);
    assert.deepEqual(normalized, normalizeProfiles(sample.snapshot));
    for (const profile of [normalized.learningProfile, normalized.mockExamProfile]) {
      assert.equal(profile.topics.length, 3);
      for (const topic of profile.topics) for (const level of topic.levels) {
        assert.ok(level.correct <= level.n);
        assert.equal(level.rate, level.n ? level.correct / level.n : null);
      }
    }
  }
});

test('mixed mock profile never transfers ability between topics or profile kinds', () => {
  const p = normalizeProfiles(SAMPLES.find(s => s.id === 'mixed').snapshot);
  const depth = (kind, topic) => teachingPolicy(p, kind, topic).depth;
  assert.equal(depth('learning', 'sang-loc'), 'advanced');
  assert.equal(depth('learning', 'dich-te'), 'foundation');
  assert.equal(depth('learning', 'tiem-chung'), 'application');
  assert.equal(depth('mock_exam', 'sang-loc'), 'foundation');
  assert.equal(depth('mock_exam', 'tiem-chung'), 'neutral');
  assert.equal(depth('learning', 'missing'), 'neutral');
});

test('unknown mock evidence stays unknown even with a correct first answer', () => {
  const p = normalizeProfiles(SAMPLES.find(s => s.id === 'insufficient').snapshot);
  assert.equal(p.learningProfile.topics[0].levels[0].rate, 1);
  for (const kind of ['learning', 'mock_exam']) {
    const policy = teachingPolicy(p, kind, 'sang-loc');
    assert.equal(policy.bloom, null);
    assert.equal(policy.depth, 'neutral');
  }
});

test('insufficient, stale and absent evidence do not imply low ability', () => {
  const input = structuredClone(SAMPLES[1].snapshot);
  input.learningProfile.topics[0].bloomEstimate = { estimatedBloomLevel: null, status: 'insufficient_evidence' };
  input.learningProfile.topics[0].bloomEvidence.levels.forEach(l => { l.independentTaskCount = 1; l.measurementRunCount = 1; });
  assert.equal(teachingPolicy(normalizeProfiles(input), 'learning', 'sang-loc').depth, 'neutral');
  input.learningProfile.topics[0].bloomEstimate = { estimatedBloomLevel: 'B4', status: 'estimated_demo', currentValidity: 'needs_reassessment' };
  assert.equal(teachingPolicy(normalizeProfiles(input), 'learning', 'sang-loc').depth, 'neutral');
});

test('conflicts preserve advanced depth; explicit requests take priority without mutation', () => {
  const input = structuredClone(SAMPLES[2].snapshot), before = JSON.stringify(input), p = normalizeProfiles(input);
  assert.equal(teachingPolicy(p, 'learning', 'sang-loc').depth, 'advanced');
  assert.deepEqual(teachingPolicy(p, 'learning', 'sang-loc').conflicts, ['B1']);
  assert.equal(teachingPolicy(p, 'learning', 'sang-loc', 'basic').depth, 'foundation');
  assert.equal(JSON.stringify(input), before);
});

test('base claims require real quotations and supported figures', () => {
  const evidence = [{ passage_id: passage.id, quote }];
  assert.equal(lexicalCheck([baseClaim], evidence, [passage]).length, 1);
  assert.equal(lexicalCheck([{ ...baseClaim, text: 'Một con số 999999999 không có trong nguồn.' }], evidence, [passage]).length, 0);
  assert.equal(lexicalCheck([baseClaim], [{ passage_id: passage.id, quote: 'trích dẫn bịa không có' }], [passage]).length, 0);
});

test('compares two policies using exactly the same base answer and retrieval', async () => {
  const model = fakeModel(), result = await runChat(body({ compare: ['foundation', 'advanced'] }), deps(model));
  assert.equal(result.answers.length, 2);
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
  assert.equal(result.answers[0].policy.depth, 'foundation');
  assert.equal(result.answers[1].policy.depth, 'advanced');
  assert.ok(result.answers.every(a => a.adapted));
  assert.equal(result.totalModelCalls, 7);
  assert.deepEqual(result.answers[0].citations.map(c => c.id), result.answers[1].citations.map(c => c.id));
});

test('direct Bloom selection uses every level for either profile kind without mutating the imported profile', async () => {
  const snapshot = structuredClone(SAMPLES[1].snapshot);
  for (const profileKind of ['learning', 'mock_exam']) for (const bloom of ['B1', 'B2', 'B3', 'B4', 'B5']) {
    const model = fakeModel({ render: request => {
      if (request.schema.properties.lesson) return JSON.stringify(groundedLessonFixture(passage, quote));
      const data = reasoningFixture(passage, quote);
      if (request.schema.properties.sentences.required.includes('explain')) data.sentences[1].section = 'explain';
      return JSON.stringify(data);
    } });
    const result = await runChat(body({ profiles: snapshot, profileKind, preference: 'basic', compare: [bloom] }), deps(model));
    const answer = result.answers[0];
    assert.equal(answer.policy.bloom, bloom);
    assert.equal(answer.policy.preference, 'auto');
    assert.equal(answer.policy.selectionSource, 'manual_bloom');
    assert.match(answer.policy.reason, /mô phỏng/);
    assert.equal(answer.adapted, true, `${profileKind} ${bloom}: ${answer.fallbackReason}`);
    assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
  }
  assert.deepEqual(snapshot, SAMPLES[1].snapshot);
});

test('publishes the checked base and each finished variant before the comparison completes', async () => {
  const events = [];
  const model = fakeModel({ render: request => {
    if (request.schema?.properties.lesson) {
      assert.equal(events.at(-1).event, 'base');
      assert.ok(events.at(-1).data.text.includes(quote));
      return JSON.stringify(groundedLessonFixture(passage, quote));
    }
    assert.equal(events.at(-1).event, 'answer');
    assert.equal(events.at(-1).data.index, 0);
    return JSON.stringify(reasoningFixture(passage, quote));
  } });
  const result = await runChat(body({ compare: ['foundation', 'advanced'] }), {
    ...deps(model), publish: (event, data) => events.push({ event, data }),
  });
  assert.deepEqual(events.map(e => e.event), ['topic', 'base', 'answer', 'answer']);
  assert.deepEqual(events.filter(e => e.event === 'answer').map(e => e.data.answer), result.answers);
});

test('an adaptation deadline cancels work and returns the checked base without retrying', async () => {
  const events = [];
  const model = fakeModel({ render: request => new Promise((resolve, reject) => {
    const watchdog = setTimeout(() => reject(new Error('deadline did not cancel')), 1000);
    request.signal.addEventListener('abort', () => { clearTimeout(watchdog); reject(request.signal.reason); }, { once: true });
  }) });
  const result = await runChat(body({ compare: ['foundation'] }), {
    ...deps(model), variantTimeoutMs: 20, publish: (event, data) => events.push({ event, data }),
  });
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /vượt thời gian/);
  assert.equal(result.answers[0].text, result.base.text);
  assert.equal(model.calls.filter(c => c.task === 'render').length, 1);
  assert.deepEqual(events.map(e => e.event), ['topic', 'base', 'answer']);
});

test('user cancellation stops the request instead of publishing a fallback as success', async () => {
  const controller = new AbortController(), events = [];
  const model = fakeModel({ render: request => { controller.abort(); request.signal.throwIfAborted(); } });
  await assert.rejects(runChat(body({ compare: ['foundation'] }), {
    ...deps(model), signal: controller.signal, publish: event => events.push(event),
  }));
  assert.deepEqual(events, ['topic', 'base']);
});

test('a stalled base request has a deadline and cannot publish an unchecked preview', async () => {
  const events = [];
  const model = fakeModel({ answer: request => new Promise((resolve, reject) => {
    const watchdog = setTimeout(() => reject(new Error('deadline did not cancel')), 1000);
    request.signal.addEventListener('abort', () => { clearTimeout(watchdog); reject(request.signal.reason); }, { once: true });
  }) });
  await assert.rejects(runChat(body(), { ...deps(model), baseTimeoutMs: 20,
    publish: event => events.push(event) }), /0\.02 giây/);
  assert.deepEqual(events, ['topic']);
});

test('does not send learner identifiers, names or raw profile JSON to the model', async () => {
  const input = structuredClone(SAMPLES[1].snapshot); input.learnerId = 'SECRET-LEARNER'; input.learnerName = 'PRIVATE-NAME';
  const model = fakeModel(); await runChat(body({ profiles: input }), deps(model));
  const transmitted = JSON.stringify(model.calls);
  assert.ok(!transmitted.includes('SECRET-LEARNER') && !transmitted.includes('PRIVATE-NAME') && !transmitted.includes('learningProfile'));
});

test('failed rewrite restores checked base answer with an explicit reason', async () => {
  const model = fakeModel({ render: () => JSON.stringify({ sentences: [{ text: 'Đổi thành 99999.', claims: [0] }] }) });
  const result = await runChat(body(), deps(model));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /con số/);
  assert.ok(result.answers[0].text.includes(quote));
});

test('a definition with a copied calculation cannot pass as an explained B1 lesson', async () => {
  const model = fakeModel({ render: () => JSON.stringify({ sentences: [
    { section: 'answer', text: quote, claims: [0], evidence: [] },
  ] }) });
  const result = await runChat(body({ compare: ['foundation'] }), deps(model));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /giải thích|Ví dụ|ghi nhớ/);
  assert.equal(model.calls.filter(c => c.task === 'render').length, 2);
});

test('a B1 lesson is repaired once and preserves citable sections', async () => {
  let attempts = 0;
  const model = fakeModel({ render: () => JSON.stringify(++attempts === 1
    ? { sentences: [{ section: 'answer', text: quote, claims: [0], evidence: [] }] }
    : groundedLessonFixture(passage, quote)) });
  const result = await runChat(body({ compare: ['foundation'] }), deps(model));
  const answer = result.answers[0];
  assert.equal(answer.adapted, true);
  assert.equal(answer.adaptationAttempts, 2);
  assert.deepEqual(answer.sections.map(s => s.id), ['answer', 'explain', 'example', 'takeaway']);
  assert.equal(answer.sections.find(s => s.id === 'example').paragraphs.length, 2);
  assert.equal(answer.pedagogy.passed, true);
});

test('compact B1 evidence references resolve only to server-owned exact source quotes', async () => {
  const refs = foundationReferences([passage]);
  assert.ok(refs.length);
  assert.ok(refs.every(r => passage.text.includes(r.quote)));
  const model = fakeModel({ render: () => {
    const data = groundedLessonFixture(passage, quote);
    for (const units of Object.values(data.lesson)) for (const unit of units) {
      const ref = /\b(200|180|90)\b/u.test(unit.text) ? refs.find(r => r.quote.includes('200')) : refs[0];
      unit.evidence = [{ reference: ref.reference }];
    }
    return JSON.stringify(data);
  } });
  const result = await runChat(body({ compare: ['foundation'] }), deps(model));
  assert.equal(result.answers[0].adapted, true);
  assert.deepEqual(result.answers[0].citations.map(c => c.id), [passage.id]);
  const modelBad = fakeModel({ render: () => {
    const data = groundedLessonFixture(passage, quote);
    for (const unit of data.lesson.example) unit.evidence = [{ reference: 'invented-source-reference' }];
    return JSON.stringify(data);
  } });
  const bad = await runChat(body({ compare: ['foundation'] }), deps(modelBad));
  assert.equal(bad.answers[0].adapted, false);
  assert.match(bad.answers[0].fallbackReason, /hai bước/);
});

test('rejected example steps cannot satisfy the B1 teaching contract', async () => {
  const model = fakeModel({ check: request => JSON.stringify({ verdicts: [...request.user.matchAll(/^Claim (\d+):/gm)]
    .map(m => ({ i: Number(m[1]), verdict: Number(m[1]) === 3 ? 'no' : 'yes' })) }) });
  const result = await runChat(body({ compare: ['foundation'] }), deps(model));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /hai bước/);
});

test('a grounded B1 explanation must also preserve every verified base fact', async () => {
  const model = fakeModel({ check: request => JSON.stringify({ verdicts: [...request.user.matchAll(/^Claim (\d+):/gm)]
    .map(m => ({ i: Number(m[1]), verdict: request.user.includes(`Cited passages:\n${basicWording(quote)}\n`) ? 'no' : 'yes' })) }) });
  const result = await runChat(body({ compare: ['foundation'] }), deps(model));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /chưa giữ đủ ý/);
  const retry = model.calls.filter(c => c.task === 'render')[1];
  assert.ok(retry.user.includes(`Cần diễn đạt rõ: ${baseClaim.text}`), 'Repair must identify the missing fact, not merely report a generic failure');
});

test('adaptation cannot add facts from retrieved passages outside the verified answer sources', async () => {
  const multiQuestion = 'Độ nhạy và giá trị dự đoán dương khác nhau thế nào?';
  const extra = retrieve(corpus, multiQuestion, 'sang-loc').passages.find(p => p.id !== passage.id);
  assert.ok(extra);
  const extraQuote = extra.text.split('. ')[0];
  const model = fakeModel({ render: () => JSON.stringify({ sentences: [
    ...reasoningFixture(passage, quote).sentences,
    { text: extraQuote, claims: [], evidence: [{ passage_id: extra.id, quote: extraQuote }] },
  ] }) });
  const result = await runChat(body({ question: multiQuestion }), deps(model));
  assert.equal(result.answers[0].adapted, true);
  assert.deepEqual(result.answers[0].citations.map(c => c.id), [passage.id]);
  assert.ok(!result.answers[0].text.includes(extraQuote));
});

test('semantic rejection cannot publish a source-looking but unsupported answer', async () => {
  const model = fakeModel({ check: () => JSON.stringify({ verdicts: [{ i: 0, verdict: 'no' }] }) });
  const result = await runChat(body(), deps(model));
  assert.equal(result.answers[0].state, 'insufficient_evidence');
  assert.deepEqual(result.answers[0].citations, []);
});

test('an unsolicited illustration is optional, while a requested numeric example remains a core fact', async () => {
  const exampleClaim = { text: 'Ví dụ với số liệu giả định, độ nhạy của test là 90%.', passage_ids: [passage.id] };
  const model = fakeModel({ answer: () => JSON.stringify({ claims: [baseClaim, exampleClaim],
    evidence: [{ passage_id: passage.id, quote: passage.text }] }) });
  const focused = await runChat(body({ compare: ['baseline'] }), deps(model));
  assert.ok(!focused.base.text.includes('90%'));
  const requested = await runChat(body({ question: `${question} Cho ví dụ số liệu.`, compare: ['baseline'] }), deps(model));
  assert.ok(requested.base.text.includes('90%'));
});

test('keyed source verdicts cover every claim and an unsupported final comparison still fails', async () => {
  for (const rejectComparison of [false, true]) {
    const model = fakeModel({ check: request => {
      const claims = [...request.user.matchAll(/^Claim (\d+): (.*)$/gm)];
      assert.deepEqual(request.schema.properties.verdicts.required, claims.map(m => m[1]));
      return JSON.stringify({ verdicts: Object.fromEntries(claims.map(m => [m[1],
        rejectComparison && /Độ nhạy xét|Độ nhạy đánh|Độ nhạy là|độ đặc hiệu/.test(m[2]) && m[2] !== quote ? 'no' : 'yes'])) });
    } });
    const result = await runChat(body(), deps(model));
    assert.equal(result.answers[0].adapted, !rejectComparison);
  }
});

test('an uncertain source verdict is checked in isolation once and still needs an explicit yes', async () => {
  for (const resolution of ['yes', 'partial', 'no']) {
    let checks = 0;
    const model = fakeModel({ check: () => JSON.stringify({ verdicts: { 0: ++checks === 1 ? 'partial' : resolution } }) });
    const result = await runChat(body({ compare: ['baseline'] }), deps(model));
    assert.equal(checks, 2);
    assert.equal(result.answers[0].state, resolution === 'yes' ? 'answered' : 'insufficient_evidence');
    if (resolution !== 'yes') assert.equal(result.answers[0].citations.length, 0);
  }
});

test('checker outage remains a technical error before any base answer is published', async () => {
  const model = fakeModel({ check: () => { throw new Error('checker unavailable'); } });
  await assert.rejects(runChat(body(), deps(model)), /checker unavailable/);
});

test('unknown topics and individual patient advice stop before calling a model', async () => {
  const model = fakeModel();
  assert.equal((await runChat(body({ topicId: 'moi-truong' }), deps(model))).answers[0].state, 'insufficient_evidence');
  assert.equal((await runChat(body({ question: 'Con tôi bị sốt, uống thuốc gì?' }), deps(model))).answers[0].state, 'declined');
  assert.equal(model.calls.length, 0);
});

async function listen(t, server) {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => { server.closeAllConnections(); server.close(resolve); }));
  return `http://127.0.0.1:${server.address().port}`;
}

test('Ollama adapter uses a real local HTTP request, JSON output and model metadata', async t => {
  const formats = [];
  const upstream = http.createServer(async (req, res) => {
    if (req.url === '/api/tags') return res.end(JSON.stringify({ models: [{ name: 'test-model:latest' }] }));
    let input = ''; for await (const chunk of req) input += chunk;
    const payload = JSON.parse(input);
    assert.equal(payload.model, 'test-model'); assert.equal(payload.stream, false); formats.push(payload.format);
    assert.ok(payload.options.num_ctx <= 4096, 'Local demo must stay within the laptop context budget');
    res.end(JSON.stringify({ done: true, message: { content: '{"ok":true}' }, prompt_eval_count: 12, eval_count: 4 }));
  });
  const url = await listen(t, upstream), connection = { url, model: 'test-model' };
  assert.deepEqual((await probeOllama(connection)).models, ['test-model:latest']);
  const reply = await ollamaComplete(connection)({ system: 'system', user: 'question' });
  assert.equal(reply.tokensIn, 12); assert.equal(reply.text, '{"ok":true}');
  await ollamaComplete(connection)({ task: 'render', system: 'system', user: 'question' });
  assert.equal(formats[0], 'json');
  assert.ok(formats[1].properties.sentences.items.required.includes('section'));
  assert.deepEqual(formats[1].properties.sentences.items.properties.section.enum, ['answer', 'explain', 'example', 'takeaway']);
  assert.throws(() => validateConnection({ url: 'file:///etc/passwd', model: 'test-model' }), /HTTP/);
});

test('Ollama timeout also covers a response body stalled after HTTP headers', async t => {
  const upstream = http.createServer((req, res) => {
    req.resume(); res.writeHead(200, { 'Content-Type': 'application/json' }); res.write('{"done":');
  });
  const url = await listen(t, upstream);
  await assert.rejects(ollamaComplete({ url, model: 'test-model' }, 40)({ task: 'answer', system: 's', user: 'q' }), /thời gian chờ/);
});

test('HTTP demo serves UI, validates imports, streams results, and refuses cross-origin requests', async t => {
  const model = fakeModel(), server = await createDemoServer({ corpus, prompts, complete: model.complete });
  const url = await listen(t, server);
  const page = await fetch(url); assert.equal(page.status, 200); assert.match(await page.text(), /Nạp hồ sơ JSON/);
  const selectionModule = await fetch(url + '/profile-selection.mjs');
  assert.match(selectionModule.headers.get('content-type'), /javascript/);
  assert.match(await selectionModule.text(), /export function selectTeachingProfile/);
  const post = (path, value, headers = {}) => fetch(url + path, { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(value) });
  assert.equal((await post('/api/profile', SAMPLES[1].snapshot)).status, 200);
  assert.equal((await post('/api/profile', { bank: {}, responses: [] })).status, 422);
  assert.equal((await post('/api/profile', {}, { Origin: 'https://example.com' })).status, 403);
  assert.equal((await fetch(url + '/.env')).status, 404);
  const result = await post('/api/chat', body()); assert.match(result.headers.get('content-type'), /ndjson/);
  const events = (await result.text()).trim().split('\n').map(JSON.parse);
  assert.ok(events.some(e => e.event === 'progress'));
  assert.ok(events.findIndex(e => e.event === 'base') < events.findIndex(e => e.event === 'answer'));
  assert.ok(events.findIndex(e => e.event === 'answer') < events.findIndex(e => e.event === 'result'));
  assert.equal(events.at(-1).event, 'result'); assert.equal(events.at(-1).data.answers[0].state, 'answered');
  assert.equal((await post('/api/chat', body({ compare: ['invalid'] }))).status, 422);
  assert.equal((await post('/api/chat', body({ compare: ['B6'] }))).status, 422);
  const bloomResult = await post('/api/chat', body({ compare: ['B2', 'B5'], profileKind: 'mock_exam' }));
  assert.equal(bloomResult.status, 200);
  const bloomEvents = (await bloomResult.text()).trim().split('\n').map(JSON.parse);
  assert.deepEqual(bloomEvents.at(-1).data.answers.map(a => a.policy.bloom), ['B2', 'B5']);
  assert.equal(bloomEvents.at(-1).data.baseCache.hit, true);
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 1);
  const changedModel = await post('/api/chat', body({ compare: ['baseline'], connection: { url: 'http://127.0.0.1:11434', model: 'other-model' }, baseCache: { hit: true } }));
  const changedEvents = (await changedModel.text()).trim().split('\n').map(JSON.parse);
  assert.equal(changedEvents.at(-1).data.baseCache.hit, false, 'identity comes from validated connection, not client cache flags');
  assert.equal(model.calls.filter(c => c.task === 'answer').length, 2);
  const automatic = await post('/api/chat', body({ profileKind: 'lower' }));
  const automaticEvents = (await automatic.text()).trim().split('\n').map(JSON.parse);
  assert.equal(automaticEvents.at(-1).data.answers[0].policy.profileKind, 'mock_exam');
  assert.equal(automaticEvents.at(-1).data.answers[0].policy.bloom, 'B2');
});

test('all browser assets are local and include JSON upload, scope and comparison controls', async () => {
  const html = await readFile(new URL('../public/index.html', import.meta.url), 'utf8');
  assert.ok(!/<(?:script|link)[^>]+(?:src|href)="https?:/i.test(html));
  for (const id of ['profile-file', 'profile-kind', 'topic', 'mode-compare', 'compare-a', 'compare-b']) assert.ok(html.includes(`id="${id}"`));
});
