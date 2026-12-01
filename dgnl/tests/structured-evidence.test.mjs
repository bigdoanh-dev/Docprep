import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { assessProfiles } from '../src/profile-engine.mjs';

const load = async () =>
  JSON.parse(await readFile(new URL('../mock/on-tot-thi-thap.json', import.meta.url), 'utf8'));
const scoped = (r, kind = 'learning', id = 'sang-loc') =>
  r.profiles[kind === 'learning' ? 'learningProfile' : 'mockExamProfile'].topics.find(
    (t) => t.topicId === id,
  );
const first = (r) =>
  r.evidence.find((e) => e.selected && e.topicId === 'sang-loc' && e.profileKind === 'learning');
const expectInvalid = (x) =>
  assert.throws(
    () => assessProfiles(x),
    (e) => e.name === 'InputError' && e.issues.length > 0,
  );

test('structured: correct conclusion can have wrong reason and partially correct steps', async () => {
  const r = assessProfiles(await load()),
    e = first(r),
    s = e.structuredEvidence;
  assert.equal(e.grade, 'correct');
  assert.equal(s.conclusionCorrect, true);
  assert.equal(s.reasonSelection.status, 'incorrect');
  assert.equal(s.reasonSelection.earnedPoints, 0);
  assert.deepEqual(
    s.steps.map((p) => p.earnedPoints),
    [0, 1, 1],
  );
  assert.equal(s.includedInProfile, true);
  assert.match(s.definitionHash, /^[a-f0-9]{64}$/);
  assert.equal(scoped(r).bloomEstimate.estimatedBloomLevel, 'B3');
});
test('structured: missing parts remain null and are reported alongside observed denominators', async () => {
  const x = await load();
  for (const a of x.responses) delete a.structuredAnswer;
  const r = assessProfiles(x),
    s = first(r).structuredEvidence;
  assert.equal(s.reasonSelection.earnedPoints, null);
  assert.ok(s.steps.every((p) => p.earnedPoints === null));
  for (const g of scoped(r).structuredEvidence.byRuleVersion) {
    assert.equal(g.reasonSelection.observedRate, null);
    assert.equal(g.steps.observedRate, null);
    assert.equal(g.reasonSelection.answeredCount, 0);
    assert.equal(g.reasonSelection.completionRate, 0);
    assert.ok(g.steps.offeredMaxPoints > 0);
    assert.equal(g.steps.answeredMaxPoints, 0);
  }
});
test('structured: hint-only answers keep observations but do not enter profile aggregates', async () => {
  const x = await load();
  for (const a of x.responses)
    a.supportEvents = [{ kind: 'hint', at: new Date(Date.parse(a.submittedAt) - 1).toISOString() }];
  const r = assessProfiles(x);
  assert.equal(scoped(r).structuredEvidence.tasksWithApprovedRule, 0);
  assert.equal(scoped(r).structuredEvidence.byRuleVersion.length, 0);
  assert.ok(
    r.evidence
      .filter((e) => e.structuredEvidence.status === 'scored_components')
      .every((e) => !e.structuredEvidence.includedInProfile),
  );
});
test('structured: Chat Quiz and copied chatbot-origin tasks have no component scores', async () => {
  const r = assessProfiles(await load()),
    excluded = r.evidence.filter((e) => e.reasons.includes('chat'));
  assert.equal(excluded.length, 2);
  for (const e of excluded) {
    assert.equal(e.structuredEvidence.status, 'ungraded');
    assert.equal(e.structuredEvidence.includedInProfile, false);
    assert.equal(e.structuredEvidence.reasonSelection.earnedPoints, null);
  }
});
test('structured: grouping keeps topic, source and exact rule version separate', async () => {
  const r = assessProfiles(await load());
  for (const p of [r.profiles.learningProfile, r.profiles.mockExamProfile])
    for (const t of p.topics) {
      for (const g of t.structuredEvidence.byRuleVersion)
        for (const id of g.evidenceRefs) {
          const e = r.evidence.find((v) => v.id === id);
          assert.equal(e.topicId, t.topicId);
          assert.equal(e.profileKind, p.profileKind);
          assert.deepEqual(e.structuredEvidence.ruleRef, g.ruleRef);
        }
    }
  const groups = scoped(r).structuredEvidence.byRuleVersion;
  assert.ok(groups.some((g) => g.ruleRef.version === 1));
  assert.ok(groups.some((g) => g.ruleRef.version === 2));
  assert.equal(
    scoped(r).structuredEvidence.knowledgeComponents.find((c) => c.id.endsWith('-critique'))
      .selectedTaskCount,
    0,
  );
});
test('structured: optional extension preserves old schema3 inputs and all main metrics', async () => {
  const x = await load(),
    old = structuredClone(x),
    r = assessProfiles(x);
  delete old.bank.knowledgeComponents;
  delete old.bank.scoringRules;
  old.bank.questions.forEach((q) => {
    delete q.knowledgeComponentIds;
    delete q.scoringRuleRef;
  });
  old.responses.forEach((a) => delete a.structuredAnswer);
  const before = assessProfiles(old);
  assert.deepEqual(scoped(r).metrics, scoped(before).metrics);
  assert.deepEqual(scoped(r, 'mock_exam').metrics, scoped(before, 'mock_exam').metrics);
  assert.equal(scoped(before).structuredEvidence.tasksWithApprovedRule, 0);
  assert.ok(before.evidence.every((e) => e.structuredEvidence.status === 'not_collected'));
});
test('structured: invalid and duplicate IDs, cross-topic mappings and unknown answers fail validation', async () => {
  const edits = [
    (x) => (x.bank.questions[0].knowledgeComponentIds = ['dich-te-ratio']),
    (x) => (x.bank.questions[0].scoringRuleRef.version = 99),
    (x) => x.bank.scoringRules.push(structuredClone(x.bank.scoringRules[0])),
    (x) => (x.responses[0].structuredAnswer.selectedReasonIds = ['not-an-option']),
    (x) => (x.responses[0].structuredAnswer.selectedReasonIds = ['reverse', 'reverse']),
    (x) =>
      x.responses[0].structuredAnswer.stepResponses.push(
        structuredClone(x.responses[0].structuredAnswer.stepResponses[0]),
      ),
    (x) => (x.responses[0].structuredAnswer.stepResponses[0].selectedOptionId = 'not-an-option'),
    (x) => (x.responses[0].structuredAnswer.score = 100),
    (x) => (x.responses[0].structuredAnswer.stepResponses[0].score = 100),
    (x) => (x.bank.scoringRules[0].bloomLevel = 'B5'),
    (x) => (x.bank.knowledgeComponents = {}),
    (x) => (x.bank.scoringRules[0].reason.options = [null, null]),
    (x) => (x.bank.scoringRules[0].steps = [null]),
  ];
  for (const edit of edits) {
    const x = await load();
    edit(x);
    expectInvalid(x);
  }
});
test('structured: draft/retired rules cannot contribute or silently switch to another version', async () => {
  const x = await load();
  x.bank.scoringRules.forEach((r) => (r.status = 'retired'));
  const r = assessProfiles(x);
  assert.equal(scoped(r).metrics.independentUnitCount, 12);
  assert.equal(scoped(r).structuredEvidence.tasksWithApprovedRule, 0);
  assert.equal(first(r).structuredEvidence.status, 'ungraded');
  assert.equal(
    first(r).structuredEvidence.ruleRef.version,
    x.bank.questions[0].scoringRuleRef.version,
  );
});
test('structured: exact-set reason scoring gives zero for selecting both right and wrong reasons', async () => {
  const x = await load();
  x.responses[0].structuredAnswer.selectedReasonIds = ['part_over_whole', 'reverse'];
  const s = first(assessProfiles(x)).structuredEvidence;
  assert.equal(s.reasonSelection.status, 'incorrect');
  assert.equal(s.reasonSelection.earnedPoints, 0);
});
test('structured: replay and new revisions replace observations instead of adding points', async () => {
  const x = await load(),
    before = assessProfiles(x);
  x.responses.push(structuredClone(x.responses[0]));
  assert.deepEqual(scoped(assessProfiles(x)).structuredEvidence, scoped(before).structuredEvidence);
  const revision = structuredClone(x.responses[0]);
  revision.revision++;
  revision.eventId += '-revision';
  revision.structuredAnswer.selectedReasonIds = ['part_over_whole'];
  x.responses.push(revision);
  const r = assessProfiles(x);
  assert.equal(scoped(r).metrics.independentUnitCount, 12);
  assert.equal(first(r).structuredEvidence.reasonSelection.status, 'correct');
});
test('structured: rule content and version are traceable, output deterministic and input untouched', async () => {
  const x = await load(),
    copy = structuredClone(x),
    r = assessProfiles(x);
  assert.deepEqual(x, copy);
  assert.deepEqual(r, assessProfiles(x));
  const q = x.bank.questions[0];
  x.bank.scoringRules.find(
    (rule) => rule.id === q.scoringRuleRef.id && rule.version === q.scoringRuleRef.version,
  ).reason.maxPoints++;
  const newer = assessProfiles(x);
  assert.notEqual(
    first(r).structuredEvidence.definitionHash,
    first(newer).structuredEvidence.definitionHash,
  );
  assert.notEqual(
    r.profiles.learningProfile.profileVersion,
    newer.profiles.learningProfile.profileVersion,
  );
});
