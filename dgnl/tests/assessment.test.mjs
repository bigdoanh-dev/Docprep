import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { assessProfiles, InputError, FIXED_POLICY, POLICY_VERSION } from '../index.mjs';
const load = async (name) =>
  JSON.parse(await readFile(new URL('../mock/' + name, import.meta.url), 'utf8'));
const topic = (r, kind = 'learning', id = 'sang-loc') =>
  r.profiles[kind === 'learning' ? 'learningProfile' : 'mockExamProfile'].topics.find(
    (t) => t.topicId === id,
  );
const invalid = (x) =>
  assert.throws(
    () => assessProfiles(x),
    (e) => e instanceof InputError && e.issues.length > 0,
  );
function sample(n, m, runs = 2, level = 'B3') {
  const x = {
    schemaVersion: '3.0',
    learner: { id: 'u' },
    asOf: '2026-11-30T23:59:00Z',
    bank: {
      bloomFrameworkVersion: 'bloom-cognitive-subset-1-5-project-v1',
      topics: [{ id: 'sang-loc' }],
      questions: [],
    },
    activities: [],
    responses: [],
  };
  for (let k = 0; k < runs; k++)
    x.activities.push({
      id: 'a' + k,
      learnerId: 'u',
      mode: 'quiz',
      origin: 'business',
      sourceVerified: true,
      runId: 'run' + k,
      startedAt: `2026-11-${String(k + 1).padStart(2, '0')}T08:00:00Z`,
      submittedAt: `2026-11-${String(k + 1).padStart(2, '0')}T09:00:00Z`,
      questionRefs: [],
    });
  for (let i = 0; i < n; i++) {
    const id = 'q' + String(i).padStart(3, '0'),
      a = x.activities[i % runs];
    x.bank.questions.push({
      id,
      version: 1,
      topicId: 'sang-loc',
      bloomLevel: level,
      difficultyLabel: 'medium',
      familyId: id,
      validity: 'approved',
      format: 'single_choice',
      options: [{ id: 'a' }, { id: 'b' }],
      correctOptionId: 'a',
    });
    a.questionRefs.push({ id, version: 1 });
    x.responses.push({
      id: 'r' + id,
      eventId: 'e' + id,
      revision: 1,
      activityId: a.id,
      questionId: id,
      questionVersion: 1,
      status: 'submitted',
      selectedOptionId: i < m ? 'a' : 'b',
      submittedAt: new Date(Date.parse(a.startedAt) + (i + 1) * 1000).toISOString(),
      supportEvents: [],
      supportLogStatus: 'complete',
      historyCoverage: 'complete',
      priorExposure: 'none_known',
    });
  }
  return x;
}

test('default mock resolves six independent topic/profile Bloom outputs', async () => {
  const x = await load('hai-ho-so-bloom-ro-rang.json'),
    saved = structuredClone(x),
    r = assessProfiles(x);
  for (const [id, a, b] of [
    ['sang-loc', 'B4', 'B2'],
    ['dich-te', 'B3', 'B1'],
    ['moi-truong', 'B5', 'B3'],
  ]) {
    assert.equal(topic(r, 'learning', id).bloomEstimate.estimatedBloomLevel, a);
    assert.equal(topic(r, 'mock_exam', id).bloomEstimate.estimatedBloomLevel, b);
  }
  assert.equal(r.diagnostics.selectedCount, 180);
  assert.deepEqual(x, saved);
  assert.deepEqual(r, assessProfiles(x));
});
test('policy is fixed, nested constants immutable and result mutation cannot change later runs', () => {
  assert.equal(FIXED_POLICY.maxIndependentUnits, 40);
  assert.equal(FIXED_POLICY.bloomSummary.minCorrectRate, 0.8);
  assert.throws(() => (FIXED_POLICY.bloomSummary.minCorrectRate = 0.1), TypeError);
  const x = sample(6, 5),
    r = assessProfiles(x);
  assert.equal(r.meta.policyVersion, POLICY_VERSION);
  assert.equal(r.meta.policySource, 'hardcoded');
  r.meta.policy.bloomSummary.minCorrectRate = 0.1;
  assert.equal(assessProfiles(x).meta.policy.bloomSummary.minCorrectRate, 0.8);
});
test('any input policy override, even matching values, is rejected', () => {
  for (const policy of [
    {},
    { maxIndependentUnits: 100 },
    { bloomSummary: { minCorrectRate: 0.1 } },
    null,
  ]) {
    const x = sample(6, 5);
    x.policy = policy;
    invalid(x);
  }
});
for (const [n, m, runs, state, level] of [
  [5, 4, 2, 'estimated_demo', 'B3'],
  [4, 4, 2, 'insufficient_evidence', null],
  [8, 8, 1, 'insufficient_evidence', null],
  [5, 3, 2, 'threshold_not_met', null],
  [0, 0, 2, 'no_evidence', null],
]) {
  test(`threshold boundary N=${n}, M=${m}, K=${runs}`, () => {
    const b = topic(assessProfiles(sample(n, m, runs))).bloomEstimate;
    assert.equal(b.status, state);
    assert.equal(b.estimatedBloomLevel, level);
    assert.equal(b.probabilities, null);
  });
}
test('B3 below threshold never becomes an unobserved B2 or B1', () => {
  const b = topic(assessProfiles(sample(12, 6))).bloomEstimate;
  assert.equal(b.estimatedBloomLevel, null);
  assert.deepEqual(b.unobservedLevels, ['B1', 'B2', 'B4', 'B5']);
});
test('40-sample window is enforced without input configuration', () => {
  const r = assessProfiles(sample(45, 45));
  assert.equal(topic(r).metrics.independentUnitCount, 40);
  assert.equal(r.evidence.filter((e) => e.reasons.includes('outside_window')).length, 5);
});
test('new learner keeps two empty logical profiles without manufactured B1', async () => {
  const r = assessProfiles(await load('nguoi-hoc-moi.json'));
  assert(r.profiles.learningProfile);
  assert(r.profiles.mockExamProfile);
  for (const p of [r.profiles.learningProfile, r.profiles.mockExamProfile])
    for (const t of p.topics) {
      assert.equal(t.metrics.observedRate, null);
      assert.equal(t.bloomEstimate.estimatedBloomLevel, null);
    }
});
test('changing answers changes Bloom rather than reading the mock title/expected result', async () => {
  const x = await load('hai-ho-so-bloom-ro-rang.json'),
    qs = new Map(x.bank.questions.map((q) => [q.id, q]));
  for (const r of x.responses)
    if (r.questionId.startsWith('mock_exam-sang-loc-'))
      r.selectedOptionId = ['B1', 'B2', 'B3'].includes(qs.get(r.questionId).bloomLevel) ? 'a' : 'b';
  assert.equal(topic(assessProfiles(x), 'mock_exam').bloomEstimate.estimatedBloomLevel, 'B3');
});
test('whole exams span three topics while each topic still has exactly two runs', async () => {
  const x = await load('hai-ho-so-bloom-ro-rang.json'),
    r = assessProfiles(x);
  assert.equal(x.activities.filter((a) => a.mode === 'mock_exam').length, 2);
  assert.equal(r.profiles.mockExamProfile.examPerformance.recentExamSummaries.length, 2);
  for (const t of r.profiles.mockExamProfile.topics) assert.equal(t.metrics.measurementRunCount, 2);
});
test('Chat, copied chatbot origin and AI grades are outside competency evidence', async () => {
  const x = await load('on-tot-thi-thap.json');
  x.responses[0].gradingOrigin = 'ai';
  const r = assessProfiles(x);
  assert.equal(r.diagnostics.sourceExcludedCount, 3);
  assert.equal(r.evidence.find((e) => e.id === x.responses[0].id).selected, false);
});
test('hint or unknown history cannot inflate independent samples', async () => {
  for (const file of ['dung-sau-goi-y.json', 'thieu-nhat-ky.json']) {
    const r = assessProfiles(await load(file));
    assert.equal(r.diagnostics.selectedCount, 0);
    assert.equal(topic(r).bloomEstimate.estimatedBloomLevel, null);
  }
});
test('repeat exposure is shared between learning and test', async () => {
  const x = await load('hai-ho-so-bloom-ro-rang.json'),
    first = x.bank.questions[0],
    q = x.bank.questions.find((q) => q.id.startsWith('mock_exam-sang-loc-'));
  q.familyId = first.familyId;
  const r = assessProfiles(x),
    e = r.evidence.find((e) => e.questionId === q.id);
  assert.equal(e.exposure, 'repeat');
  assert.equal(e.selected, false);
});
test('duplicate event is merged, conflicting revision is rejected', () => {
  const x = sample(6, 5);
  x.responses.push(structuredClone(x.responses[0]));
  const r = assessProfiles(x);
  assert.equal(r.diagnostics.mergedCount, 1);
  assert.equal(topic(r).metrics.independentUnitCount, 6);
  x.responses.at(-1).selectedOptionId = 'b';
  invalid(x);
});
test('higher revision replaces a result without counting a new response', () => {
  const x = sample(6, 6);
  x.responses.push({
    ...x.responses[0],
    eventId: 'replacement',
    revision: 2,
    selectedOptionId: 'b',
  });
  const r = assessProfiles(x);
  assert.equal(topic(r).metrics.independentUnitCount, 6);
  assert.equal(topic(r).metrics.metCount, 5);
});
test('cutoff excludes unfinished activities and baseline is not counted twice', async () => {
  const x = await load('sai-mot-cau-co-ban.json'),
    r = assessProfiles(x);
  assert.equal(topic(r).metrics.independentUnitCount, 13);
  assert.equal(topic(r).baseline.observedRate, 1);
  const y = sample(6, 6);
  y.asOf = '2026-11-01T08:30:00Z';
  assert.equal(assessProfiles(y).diagnostics.effectiveCount, 0);
});
test('blank, technical error and not presented do not become knowledge errors', () => {
  const x = sample(6, 6);
  ['blank', 'technical_error', 'not_presented'].forEach((v, i) => (x.responses[i].status = v));
  const r = assessProfiles(x);
  assert.equal(r.diagnostics.gradedCount, 3);
  assert.equal(topic(r).metrics.notMetCount, 0);
});
test('source question difficulty does not relabel Bloom or change Bloom answers', () => {
  const x = sample(6, 5),
    a = topic(assessProfiles(x)).bloomEstimate;
  x.bank.questions.forEach((q) => (q.difficultyLabel = 'hard'));
  assert.deepEqual(topic(assessProfiles(x)).bloomEstimate, a);
});
test('old schema and self-declared result fields are rejected', () => {
  const x = sample(6, 5);
  x.schemaVersion = '1.0';
  invalid(x);
  x.schemaVersion = '3.0';
  x.responses[0].estimatedBloomLevel = 'B5';
  invalid(x);
});
test('malformed records produce InputError, not accidental internal TypeError', () => {
  for (const value of [null, [], {}, { schemaVersion: '3.0', bank: { topics: null } }])
    invalid(value);
  const a = sample(6, 5);
  a.activities[0].questionRefs = {};
  invalid(a);
  const b = sample(6, 5);
  b.bank.questions[0].options = null;
  invalid(b);
});
test('all bundled mock scenarios are readable with the same fixed policy', async () => {
  const catalog = await load('scenarios.json');
  assert.equal(catalog.length, 14);
  for (const s of catalog) {
    const x = await load(s.file);
    assert(!Object.hasOwn(x, 'policy'));
    const r = assessProfiles(x);
    assert.equal(r.meta.policy.maxIndependentUnits, 40);
    assert.equal(r.meta.policy.bloomSummary.minCorrectRate, 0.8);
  }
});
