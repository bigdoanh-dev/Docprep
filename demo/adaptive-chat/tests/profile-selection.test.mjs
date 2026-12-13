import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeProfiles, teachingPolicy, SAMPLES } from '../profiles.mjs';
import { selectTeachingProfile } from '../profile-selection.mjs';

function pair(learning = 'B4', exam = 'B2') {
  const topic = bloom => ({ topicId: 'sang-loc', bloomEstimate: { estimatedBloomLevel: bloom,
    status: bloom ? 'estimated_demo' : 'insufficient_evidence', currentValidity: 'recent_evidence' } });
  return normalizeProfiles({
    learningProfile: { topics: [topic(learning)] },
    mockExamProfile: { topics: [topic(exam)] },
  });
}

test('lower-profile selection chooses either direction across B1–B5, resolves ties and never mutates snapshots', () => {
  for (let learning = 1; learning <= 5; learning++) for (let exam = 1; exam <= 5; exam++) {
    const profiles = pair(`B${learning}`, `B${exam}`), original = structuredClone(profiles);
    const policy = teachingPolicy(profiles, 'lower', 'sang-loc');
    assert.equal(policy.bloom, `B${Math.min(learning, exam)}`);
    assert.equal(policy.profileKind, learning <= exam ? 'learning' : 'mock_exam');
    assert.deepEqual(profiles, original);
    assert.deepEqual(policy.profileSelection.blooms, { learning: `B${learning}`, mock_exam: `B${exam}` });
  }
  assert.match(teachingPolicy(pair('B3', 'B3'), 'lower', 'sang-loc').reason, /cùng B3/);
});

test('automatic selection stays topic-specific, with explicit manual selection still available', () => {
  const profiles = normalizeProfiles(SAMPLES.find(s => s.id === 'mixed').snapshot);
  assert.equal(teachingPolicy(profiles, 'lower', 'sang-loc').profileKind, 'mock_exam');
  assert.equal(teachingPolicy(profiles, 'lower', 'sang-loc').bloom, 'B2');
  assert.equal(teachingPolicy(profiles, 'lower', 'dich-te').profileKind, 'learning');
  assert.equal(teachingPolicy(profiles, 'lower', 'dich-te').bloom, 'B1');
  assert.equal(teachingPolicy(profiles, 'learning', 'sang-loc').bloom, 'B4');
  assert.equal(teachingPolicy(profiles, 'mock_exam', 'sang-loc').bloom, 'B2');
  assert.equal(teachingPolicy(profiles, 'lower', 'unknown').bloom, null);
});

test('a single usable profile is used without labelling an unknown or stale profile as lower', () => {
  for (const invalid of ['missing', 'insufficient', 'stale', 'needs_reassessment', 'pending', 'unsupported-status']) {
    const profiles = pair('B4', 'B1');
    const exam = profiles.mockExamProfile.topics[0];
    if (invalid === 'missing') delete profiles.mockExamProfile;
    else if (invalid === 'insufficient') exam.estimatedBloomLevel = null;
    else if (invalid === 'unsupported-status') exam.status = 'insufficient_evidence';
    else exam.currentValidity = invalid;
    const policy = teachingPolicy(profiles, 'lower', 'sang-loc');
    assert.equal(policy.bloom, 'B4', invalid);
    assert.equal(policy.profileKind, 'learning');
    assert.match(policy.reason, /chưa đủ căn cứ so sánh/);
    assert.equal(policy.profileSelection.blooms.mock_exam, null);
  }
  assert.equal(teachingPolicy(pair(null, 'B3'), 'lower', 'sang-loc').profileKind, 'mock_exam');
});

test('no usable levels remain neutral even with low-rate foundation evidence; explicit basic still works', () => {
  const profiles = pair(null, null);
  profiles.learningProfile.topics[0].levels[0] = { level: 'B1', n: 8, k: 2, rate: 0.25 };
  const policy = teachingPolicy(profiles, 'lower', 'sang-loc');
  assert.equal(policy.bloom, null);
  assert.equal(policy.profileKind, null);
  assert.equal(policy.strategy, 'neutral');
  assert.equal(teachingPolicy(null, 'lower', 'sang-loc').strategy, 'neutral');
  assert.equal(teachingPolicy(profiles, 'lower', 'sang-loc', 'basic').strategy, 'foundation');
  assert.throws(() => selectTeachingProfile(profiles, 'invalid', 'sang-loc'), /Hồ sơ/);
});

test('explicit teaching preferences preserve the lower measured Bloom and selected profile evidence', () => {
  const profiles = pair('B5', 'B2');
  profiles.mockExamProfile.topics[0].conflicts = ['B1'];
  const original = structuredClone(profiles);
  for (const preference of ['auto', 'basic', 'concise', 'detailed']) {
    const policy = teachingPolicy(profiles, 'lower', 'sang-loc', preference);
    assert.equal(policy.bloom, 'B2');
    assert.equal(policy.strategy, preference === 'basic' ? 'foundation' : 'understanding');
    assert.deepEqual(policy.conflicts, ['B1']);
    assert.match(policy.reason, /Test B2/);
  }
  assert.deepEqual(profiles, original);
});
