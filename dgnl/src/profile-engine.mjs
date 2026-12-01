import { createHash } from 'node:crypto';
import { InputError } from './errors.mjs';
import { FIXED_POLICY, FIXED_LIMITS, POLICY_VERSION } from './policy.mjs';
import { summarizeBloomByRule } from './bloom-rule-summary.mjs';
import { validBloom, validateQuestionBloom, summarizeQuestionBloom } from './question-bloom.mjs';
import {
  validateStructuredInput,
  attachStructuredEvidence,
  summarizeStructuredEvidence,
} from './structured-evidence.mjs';

export const LEVELS = ['Nhớ', 'Hiểu', 'Vận dụng', 'Phân tích', 'Đánh giá'];
const time = (s) => Date.parse(s);
const ref = (id, version) => `${id}@${version}`;
const canonical = (o) =>
  Array.isArray(o)
    ? o.map(canonical)
    : o && typeof o === 'object'
      ? Object.fromEntries(
          Object.keys(o)
            .sort()
            .map((k) => [k, canonical(o[k])]),
        )
      : o;
const fingerprint = (x) =>
  createHash('sha256')
    .update(JSON.stringify(canonical(x)))
    .digest('hex')
    .slice(0, 12);
const take = (o, keys) =>
  Object.fromEntries(keys.filter((k) => o[k] !== undefined).map((k) => [k, o[k]]));
const ordered = (a, b) => time(a.performedAt) - time(b.performedAt) || a.id.localeCompare(b.id);
export const REASONS = {
  selected: 'Được chọn: câu mới, tự làm và nằm trong cửa sổ.',
  repeat: 'Đã gặp câu hoặc nhóm câu này; giữ ở lịch sử luyện lại.',
  hint: 'Có gợi ý trước lúc nộp; giữ ở nhóm có trợ giúp.',
  solution: 'Đã xem lời giải trước lúc nộp; không dùng như tự làm mới.',
  unknown: 'Nhật ký hỗ trợ hoặc lịch sử chưa đầy đủ.',
  chat: 'Nguồn Chat hoặc Quiz chatbot; không dùng đánh giá.',
  source: 'Chưa xác minh được nguồn nghiệp vụ hoặc chuỗi nguồn không hợp lệ.',
  ai: 'Kết quả có nguồn chấm AI; giữ ngoài đánh giá.',
  invalid_question: 'Câu chưa được duyệt hoặc đáp án không hợp lệ.',
  format: 'Bộ chấm hiện chưa hỗ trợ định dạng này.',
  no_answer: 'Chưa có câu trả lời chấm được; không tự coi là sai kiến thức.',
  invalid_option: 'Phương án đã chọn không thuộc phiên bản câu được giao.',
  dependent: 'Cùng nhóm phụ thuộc đã có đại diện.',
  outside_window: 'Đại diện cũ nằm ngoài cửa sổ gần nhất.',
};

export function prepareProfileInput(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input))
    throw new InputError([{ path: '$', message: 'Cần một object JSON.' }]);
  const x = structuredClone(input);
  const issues = [],
    add = (path, message) => issues.push({ path, message });
  if (x.schemaVersion !== '3.0') add('schemaVersion', 'Module DGNL chỉ nhận input 3.0.');
  if (Object.hasOwn(x, 'policy'))
    add('policy', 'Các chỉ số đã cố định trong mã nguồn; bỏ policy khỏi input.');
  if (!x.learner?.id || typeof x.learner.id !== 'string') add('learner.id', 'Cần mã người học.');
  if (!Number.isFinite(time(x.asOf))) add('asOf', 'Cần ngày giờ có múi giờ hợp lệ.');
  if (
    x.baselineAsOf &&
    (!Number.isFinite(time(x.baselineAsOf)) || time(x.baselineAsOf) >= time(x.asOf))
  )
    add('baselineAsOf', 'Mốc cũ phải trước mốc hiện tại.');
  for (const [name, value] of [
    ['bank.topics', x.bank?.topics],
    ['bank.questions', x.bank?.questions],
    ['activities', x.activities],
    ['responses', x.responses],
  ])
    if (!Array.isArray(value)) add(name, 'Cần một mảng.');
  for (const block of ['presentation', 'reporting']) {
    if (
      x[block] !== undefined &&
      (!x[block] || typeof x[block] !== 'object' || Array.isArray(x[block]))
    )
      add(block, 'Cần object dữ liệu đi kèm.');
    for (const name of ['topics', 'questions', 'activities'])
      if (
        x[block]?.[name] !== undefined &&
        (!Array.isArray(x[block][name]) || x[block][name].some((r) => !r || typeof r !== 'object'))
      )
        add(`${block}.${name}`, 'Cần mảng object.');
  }
  if (x.presentation?.questions && Array.isArray(x.presentation.questions))
    for (const q of x.presentation.questions)
      if (
        q &&
        q.options !== undefined &&
        (!Array.isArray(q.options) || q.options.some((o) => !o || typeof o !== 'object'))
      )
        add('presentation.questions.options', 'Cần mảng phương án hiển thị.');
  if (issues.length) throw new InputError(issues);
  if (
    x.responses.length > FIXED_LIMITS.maxResponses ||
    x.bank.questions.length > FIXED_LIMITS.maxQuestions ||
    x.activities.length > FIXED_LIMITS.maxActivities
  )
    add('$', 'Giới hạn demo: 5.000 bản trả lời, 2.500 câu, 1.000 hoạt động.');
  if (x.bank.criteria || x.assessmentFramework)
    add(
      'bank',
      'Không nhận bảng tiêu chí/ánh xạ cũ trong input mới; khai báo bloomLevel trực tiếp trên câu.',
    );
  const unique = (rows, path, get = (r) => r.id) => {
    const seen = new Set();
    rows.forEach((r, i) => {
      if (!r || typeof r !== 'object' || typeof r.id !== 'string' || !r.id) {
        add(`${path}[${i}]`, 'Cần ID dạng chuỗi.');
        return;
      }
      const id = get(r);
      if (seen.has(id)) add(`${path}[${i}]`, 'Trùng ID/phiên bản.');
      seen.add(id);
    });
  };
  unique(x.bank.topics, 'bank.topics');
  unique(x.bank.questions, 'bank.questions', (q) => ref(q.id, q.version));
  unique(x.activities, 'activities');
  if (issues.length) throw new InputError(issues);
  const topics = new Set(x.bank.topics.map((t) => t.id)),
    qs = new Map(x.bank.questions.map((q) => [ref(q.id, q.version), q])),
    acts = new Map(x.activities.map((a) => [a.id, a]));
  x.bank.questions.forEach((q, i) => {
    const p = `bank.questions[${i}]`;
    if (
      !Number.isInteger(q.version) ||
      q.version < 1 ||
      typeof q.familyId !== 'string' ||
      !q.familyId
    )
      add(p, 'Cần phiên bản nguyên dương và họ câu.');
    if (!topics.has(q.topicId)) add(p + '.topicId', 'Chủ đề không thuộc danh mục.');
    if (!['easy', 'medium', 'hard', 'unknown'].includes(q.difficultyLabel))
      add(p + '.difficultyLabel', 'Chọn easy, medium, hard hoặc unknown; không tự suy từ tên câu.');
    if (['criterionId', 'taskBloom', 'bloomMappingId', 'cognitiveLevel'].some((k) => k in q))
      add(
        p,
        'Dùng bloomLevel trực tiếp; không nhận tên trường thay thế hoặc liên kết tiêu chí cũ.',
      );
    if (!q.format || typeof q.format !== 'string')
      add(p + '.format', 'Cần định dạng để chọn bộ chấm.');
    if (
      !Array.isArray(q.options) ||
      q.options.some((o) => !o || typeof o.id !== 'string' || !o.id) ||
      new Set(q.options.map((o) => o?.id)).size !== q.options.length
    )
      add(p + '.options', 'Phương án cần các ID khác nhau.');
  });
  if (issues.length) throw new InputError(issues);
  const runs = new Set();
  x.activities.forEach((a, i) => {
    const p = `activities[${i}]`;
    if (a.learnerId !== x.learner.id)
      add(p + '.learnerId', 'Bài làm không thuộc người học của snapshot.');
    if (typeof a.runId !== 'string' || !a.runId || runs.has(a.runId))
      add(p + '.runId', 'Mỗi hoạt động cần mã lượt đo riêng.');
    runs.add(a.runId);
    if (
      !Number.isFinite(time(a.startedAt)) ||
      !Number.isFinite(time(a.submittedAt)) ||
      time(a.startedAt) > time(a.submittedAt)
    )
      add(p, 'Thời điểm bắt đầu/nộp chưa hợp lệ.');
    if (!Array.isArray(a.questionRefs)) add(p + '.questionRefs', 'Cần tập câu đã giao.');
    else {
      const seen = new Set();
      for (const r of a.questionRefs) {
        const k = r && ref(r.id, r.version);
        if (!qs.has(k) || seen.has(k))
          add(p + '.questionRefs', 'Có câu không tồn tại hoặc giao trùng phiên bản.');
        seen.add(k);
      }
    }
  });
  if (issues.length) throw new InputError(issues);
  const revisions = new Map(),
    events = new Map();
  x.responses.forEach((r, i) => {
    const p = `responses[${i}]`;
    if (!r || typeof r !== 'object') {
      add(p, 'Cần object trả lời.');
      return;
    }
    if (
      typeof r.id !== 'string' ||
      !r.id ||
      typeof r.eventId !== 'string' ||
      !r.eventId ||
      !Number.isInteger(r.revision) ||
      r.revision < 1
    )
      add(p, 'Cần id, eventId dạng chuỗi và revision nguyên dương.');
    const a = acts.get(r.activityId),
      q = qs.get(ref(r.questionId, r.questionVersion));
    if (
      !a ||
      !q ||
      !a.questionRefs?.some((z) => z?.id === r.questionId && z.version === r.questionVersion)
    )
      add(p, 'Câu trả lời phải thuộc đúng bài và phiên bản câu đã giao.');
    if (
      !Number.isFinite(time(r.submittedAt)) ||
      (a && (time(r.submittedAt) < time(a.startedAt) || time(r.submittedAt) > time(a.submittedAt)))
    )
      add(p + '.submittedAt', 'Thời điểm trả lời phải nằm trong bài.');
    if (!['submitted', 'blank', 'technical_error', 'not_presented'].includes(r.status))
      add(p + '.status', 'Trạng thái trả lời chưa hỗ trợ.');
    if (r.supportEvents !== undefined && !Array.isArray(r.supportEvents))
      add(p + '.supportEvents', 'Cần mảng nhật ký.');
    for (const e of Array.isArray(r.supportEvents) ? r.supportEvents : [])
      if (
        !e ||
        !['hint', 'solution', 'accessibility'].includes(e.kind) ||
        !Number.isFinite(time(e.at))
      )
        add(p + '.supportEvents', 'Nhật ký cần loại hỗ trợ và thời điểm hợp lệ.');
    if (
      [
        'score',
        'correct',
        'bloomLevel',
        'cognitiveLevel',
        'estimatedBloomLevel',
        'selected',
        'accepted',
      ].some((k) => k in r)
    )
      add(p, 'Điểm/kết luận phải do bộ tính tạo, không nhận giá trị tự khai.');
    const { eventId, ...rest } = r,
      value = JSON.stringify(canonical(rest)),
      id = ref(r.id, r.revision);
    if (revisions.has(id) && revisions.get(id) !== value)
      add(p, 'Cùng id/revision có nội dung mâu thuẫn.');
    if (events.has(eventId) && events.get(eventId) !== value)
      add(p, 'Cùng eventId có nội dung mâu thuẫn.');
    revisions.set(id, value);
    events.set(eventId, value);
  });
  validateQuestionBloom(x, add);
  validateStructuredInput(x, add);
  if (issues.length) throw new InputError(issues);
  x.policy = structuredClone(FIXED_POLICY);
  const unknown = x.bank.questions.filter((q) => q.difficultyLabel === 'unknown').length;
  return {
    input: x,
    warnings: [
      ...(x.bank.questions.some((q) => !validBloom(q.bloomLevel))
        ? ['Có câu chưa được phân loại Bloom B1–B5; giữ riêng, không suy từ độ khó.']
        : []),
      ...(unknown
        ? [`${unknown} câu chưa có độ khó xác định; giữ riêng, không mặc định là trung bình.`]
        : []),
    ],
  };
}

function groupsOf(questions) {
  const parent = new Map();
  const find = (k) => {
    if (!parent.has(k)) parent.set(k, k);
    if (parent.get(k) !== k) parent.set(k, find(parent.get(k)));
    return parent.get(k);
  };
  for (const q of questions) {
    const f = 'family:' + q.familyId;
    find(f);
    if (q.caseGroupId) parent.set(find(f), find('case:' + q.caseGroupId));
  }
  return new Map(questions.map((q) => [ref(q.id, q.version), find('family:' + q.familyId)]));
}
function route(a, activities) {
  const seen = new Set();
  let p = a;
  while (p) {
    if (seen.has(p.id)) return { reason: 'source' };
    seen.add(p.id);
    if (['chat', 'chat_quiz'].includes(p.mode) || p.origin === 'chatbot') return { reason: 'chat' };
    if (p.sourceVerified !== true || p.origin !== 'business') return { reason: 'source' };
    if (!p.parentActivityId) break;
    p = activities.get(p.parentActivityId);
    if (!p) return { reason: 'source' };
  }
  return ['quiz', 'review'].includes(a.mode)
    ? { kind: 'learning' }
    : a.mode === 'mock_exam'
      ? { kind: 'mock_exam' }
      : { reason: 'source' };
}

function calculate(x, cutoff) {
  const acts = new Map(x.activities.map((a) => [a.id, a])),
    qs = new Map(x.bank.questions.map((q) => [ref(q.id, q.version), q])),
    groups = groupsOf(x.bank.questions);
  const qView = new Map((x.presentation?.questions ?? []).map((q) => [ref(q.id, q.version), q])),
    aView = new Map((x.presentation?.activities ?? []).map((a) => [a.id, a]));
  const current = new Map();
  let received = 0;
  for (const r of x.responses) {
    if (time(r.submittedAt) > cutoff || time(acts.get(r.activityId).submittedAt) > cutoff) continue;
    received++;
    if (!current.has(r.id) || current.get(r.id).revision < r.revision) current.set(r.id, r);
  }
  const rows = [...current.values()].sort(
      (a, b) => time(a.submittedAt) - time(b.submittedAt) || a.id.localeCompare(b.id),
    ),
    support = new Map();
  for (const r of rows) {
    const k = JSON.stringify([r.activityId, groups.get(ref(r.questionId, r.questionVersion))]);
    if (!support.has(k)) support.set(k, []);
    support.get(k).push(...(r.supportEvents ?? []));
  }
  const exposure = new Set(),
    evidence = [];
  for (const r of rows) {
    const a = acts.get(r.activityId),
      q = qs.get(ref(r.questionId, r.questionVersion)),
      g = groups.get(ref(q.id, q.version)),
      source = route(a, acts),
      view = qView.get(ref(q.id, q.version));
    const e = {
      ...take(r, [
        'id',
        'revision',
        'activityId',
        'questionId',
        'questionVersion',
        'status',
        'selectedOptionId',
      ]),
      performedAt: r.submittedAt,
      runId: a.runId,
      sourceMode: a.mode,
      profileKind: source.kind ?? null,
      topicId: q.topicId,
      difficulty: q.difficultyLabel,
      bloomLevel: validBloom(q.bloomLevel) ? q.bloomLevel : null,
      dependencyUnitId: g,
      questionText: view?.text ?? `Câu ${q.id}`,
      activityLabel: aView.get(a.id)?.label ?? a.id,
      optionText:
        view?.options?.find((o) => o.id === r.selectedOptionId)?.text ??
        r.selectedOptionId ??
        'Chưa có lựa chọn',
      grade: 'ungraded',
      gradeable: false,
      condition: 'unknown',
      exposure: 'unknown',
      candidate: false,
      representative: false,
      selected: false,
      reasons: [],
    };
    if (source.reason) e.reasons.push(source.reason);
    else if (r.gradingOrigin === 'ai') e.reasons.push('ai');
    else if (q.validity !== 'approved' || !q.options.some((o) => o.id === q.correctOptionId))
      e.reasons.push('invalid_question');
    else if (q.format !== 'single_choice') e.reasons.push('format');
    else if (r.status !== 'submitted') e.reasons.push('no_answer');
    else if (!q.options.some((o) => o.id === r.selectedOptionId)) e.reasons.push('invalid_option');
    else {
      e.gradeable = true;
      e.grade = r.selectedOptionId === q.correctOptionId ? 'correct' : 'incorrect';
    }
    if (!source.reason) {
      const events = (support.get(JSON.stringify([a.id, g])) ?? []).filter(
        (z) => time(z.at) <= time(r.submittedAt),
      );
      e.condition = events.some((z) => z.kind === 'solution')
        ? 'solution'
        : events.some((z) => z.kind === 'hint')
          ? 'assisted'
          : r.supportLogStatus === 'complete'
            ? 'independent'
            : 'unknown';
      e.exposure =
        r.priorExposure === 'known' || exposure.has(g)
          ? 'repeat'
          : r.historyCoverage === 'complete' && r.priorExposure === 'none_known'
            ? 'new'
            : 'unknown';
      e.candidate = e.gradeable && e.condition === 'independent' && e.exposure === 'new';
      if (e.gradeable && !e.candidate) {
        if (e.condition === 'solution') e.reasons.push('solution');
        else if (e.condition === 'assisted') e.reasons.push('hint');
        else if (e.condition === 'unknown' || e.exposure === 'unknown') e.reasons.push('unknown');
        else e.reasons.push('repeat');
      }
      if (r.status !== 'not_presented') exposure.add(g);
    }
    evidence.push(e);
  }
  for (const kind of ['learning', 'mock_exam'])
    for (const t of x.bank.topics) {
      const seen = new Set();
      const candidates = evidence
        .filter((e) => e.profileKind === kind && e.topicId === t.id && e.candidate)
        .sort(ordered);
      for (const e of candidates) {
        if (seen.has(e.dependencyUnitId)) e.reasons.push('dependent');
        else {
          seen.add(e.dependencyUnitId);
          e.representative = true;
        }
      }
      const reps = candidates.filter((e) => e.representative).reverse();
      reps.forEach((e, i) => {
        e.selected = i < x.policy.maxIndependentUnits;
        e.reasons.push(e.selected ? 'selected' : 'outside_window');
      });
    }
  for (const e of evidence) e.explanation = e.reasons.map((k) => REASONS[k]).join(' ');
  return { evidence, received, acts, qs };
}

function metrics(rows, policy) {
  const selected = rows.filter((e) => e.selected),
    n = selected.length,
    m = selected.filter((e) => e.grade === 'correct').length,
    k = new Set(selected.map((e) => e.runId)).size;
  const difficultyBreakdown = ['easy', 'medium', 'hard', 'unknown'].map((d) => {
    const es = selected.filter((e) => e.difficulty === d),
      correct = es.filter((e) => e.grade === 'correct').length;
    return {
      difficulty: d,
      count: es.length,
      correct,
      incorrect: es.length - correct,
      rate: es.length ? correct / es.length : null,
      evidenceRefs: es.map((e) => e.id),
    };
  });
  const enough =
    n >= policy.minIndependentUnitsForDisplay && k >= policy.minMeasurementRunsForDisplay;
  return {
    independentUnitCount: n,
    metCount: m,
    notMetCount: n - m,
    measurementRunCount: k,
    observedRate: n ? m / n : null,
    dataStatus: !n
      ? 'no_evidence'
      : enough
        ? 'sufficient_for_description'
        : 'insufficient_evidence',
    difficultyKnownCount: selected.filter((e) => e.difficulty !== 'unknown').length,
    difficultyBreakdown,
    evidenceRefs: selected.map((e) => e.id),
    practice: {
      repeatedCount: rows.filter((e) => e.gradeable && e.exposure === 'repeat').length,
      assistedCount: rows.filter(
        (e) => e.gradeable && ['assisted', 'solution'].includes(e.condition),
      ).length,
      unknownCount: rows.filter(
        (e) => e.gradeable && (e.condition === 'unknown' || e.exposure === 'unknown'),
      ).length,
    },
    gradeableCount: rows.filter((e) => e.gradeable).length,
  };
}

function reports(x, calc) {
  const points = new Map(
      (x.reporting?.questions ?? []).map((q) => [ref(q.id, q.version), q.points]),
    ),
    limits = new Map((x.reporting?.activities ?? []).map((a) => [a.id, a.timeLimitSeconds])),
    labels = new Map((x.presentation?.activities ?? []).map((a) => [a.id, a.label]));
  return x.activities
    .filter((a) => time(a.submittedAt) <= time(x.asOf) && route(a, calc.acts).kind)
    .map((a) => {
      const rows = calc.evidence.filter((e) => e.activityId === a.id);
      let eligible = 0,
        correct = 0,
        incorrect = 0,
        score = 0,
        maxScore = 0,
        weighted = true;
      const completion = {
        submitted: 0,
        blank: 0,
        technical_error: 0,
        not_presented: 0,
        missing: 0,
        invalid: 0,
      };
      const byTopic = new Map();
      for (const r of a.questionRefs) {
        const q = calc.qs.get(ref(r.id, r.version));
        if (
          q.validity !== 'approved' ||
          q.format !== 'single_choice' ||
          !q.options.some((o) => o.id === q.correctOptionId)
        )
          continue;
        eligible++;
        if (!byTopic.has(q.topicId))
          byTopic.set(q.topicId, { topicId: q.topicId, total: 0, correct: 0 });
        byTopic.get(q.topicId).total++;
        const e = rows
          .filter((z) => z.questionId === q.id && z.questionVersion === q.version)
          .sort(ordered)
          .at(-1);
        const p = points.get(ref(q.id, q.version));
        if (!Number.isFinite(p) || p <= 0) weighted = false;
        else maxScore += p;
        if (!e) completion.missing++;
        else if (e.gradeable) {
          completion.submitted++;
          if (e.grade === 'correct') {
            correct++;
            byTopic.get(q.topicId).correct++;
            if (Number.isFinite(p) && p > 0) score += p;
          } else incorrect++;
        } else if (['blank', 'technical_error', 'not_presented'].includes(e.status))
          completion[e.status]++;
        else completion.invalid++;
      }
      const elapsedSeconds = (time(a.submittedAt) - time(a.startedAt)) / 1000,
        raw = limits.get(a.id),
        limit = Number.isFinite(raw) && raw > 0 ? raw : null;
      return {
        activityId: a.id,
        runId: a.runId,
        profileKind: route(a, calc.acts).kind,
        label: labels.get(a.id) ?? a.id,
        submittedAt: a.submittedAt,
        eligibleCount: eligible,
        correctCount: correct,
        incorrectCount: incorrect,
        rate: eligible ? correct / eligible : null,
        score: weighted && eligible ? score : null,
        maxScore: weighted && eligible ? maxScore : null,
        completion,
        elapsedSeconds,
        timeLimitSeconds: limit,
        withinTimeLimit: limit === null ? null : elapsedSeconds <= limit,
        byTopic: [...byTopic.values()],
        requiresDataReview: completion.technical_error + completion.invalid > 0,
      };
    });
}

export function assessProfiles(raw) {
  const { input: x, warnings } = prepareProfileInput(raw),
    calc = calculate(x, time(x.asOf)),
    old = x.baselineAsOf ? calculate(x, time(x.baselineAsOf)) : null;
  attachStructuredEvidence(x, calc.evidence);
  const topicLabels = new Map((x.presentation?.topics ?? []).map((t) => [t.id, t.label]));
  const build = (kind) => {
    const topics = x.bank.topics.map((t) => {
      const rows = calc.evidence.filter((e) => e.profileKind === kind && e.topicId === t.id),
        m = metrics(rows, x.policy),
        be = summarizeQuestionBloom(rows),
        baseline = old
          ? metrics(
              old.evidence.filter((e) => e.profileKind === kind && e.topicId === t.id),
              x.policy,
            )
          : null;
      return {
        topicId: t.id,
        topicLabel: topicLabels.get(t.id) ?? t.id,
        metrics: m,
        bloomEvidence: be,
        structuredEvidence: summarizeStructuredEvidence(x, rows, t.id),
        baseline: baseline
          ? {
              observedRate: baseline.observedRate,
              independentUnitCount: baseline.independentUnitCount,
              deltaRate:
                baseline.observedRate !== null && m.observedRate !== null
                  ? m.observedRate - baseline.observedRate
                  : null,
            }
          : null,
        bloomEstimate: summarizeBloomByRule(be),
      };
    });
    return {
      schemaVersion: '3.0',
      learnerId: x.learner.id,
      profileKind: kind,
      asOf: x.asOf,
      topics,
      profileVersion: fingerprint({
        kind,
        asOf: x.asOf,
        policy: x.policy,
        topics: topics.map((t) => ({
          topicId: t.topicId,
          metrics: t.metrics,
          bloomEvidence: t.bloomEvidence,
          structuredEvidence: t.structuredEvidence,
          bloomEstimate: t.bloomEstimate,
        })),
      }),
    };
  };
  const profiles = {
    schemaVersion: '3.0',
    learnerId: x.learner.id,
    learnerName: x.presentation?.learnerName ?? x.learner.id,
    bloomFrameworkVersion: 'bloom-cognitive-subset-1-5-project-v1',
    learningProfile: build('learning'),
    mockExamProfile: build('mock_exam'),
  };
  const comparisons = x.bank.topics.map((t) => {
    const a = profiles.learningProfile.topics.find((z) => z.topicId === t.id).metrics,
      b = profiles.mockExamProfile.topics.find((z) => z.topicId === t.id).metrics;
    const enough =
        a.dataStatus === 'sufficient_for_description' &&
        b.dataStatus === 'sufficient_for_description',
      known =
        a.independentUnitCount > 0 &&
        b.independentUnitCount > 0 &&
        a.difficultyKnownCount === a.independentUnitCount &&
        b.difficultyKnownCount === b.independentUnitCount;
    const mix =
      known &&
      ['easy', 'medium', 'hard'].every(
        (d) =>
          Math.abs(
            a.difficultyBreakdown.find((z) => z.difficulty === d).count / a.independentUnitCount -
              b.difficultyBreakdown.find((z) => z.difficulty === d).count / b.independentUnitCount,
          ) <= FIXED_POLICY.mixTolerance,
      );
    const ba = profiles.learningProfile.topics.find((z) => z.topicId === t.id).bloomEvidence,
      bb = profiles.mockExamProfile.topics.find((z) => z.topicId === t.id).bloomEvidence;
    const bloomKnown =
      ba.selectedTaskCount > 0 &&
      bb.selectedTaskCount > 0 &&
      !ba.unlabelledTaskCount &&
      !bb.unlabelledTaskCount;
    const bloomMix =
      bloomKnown &&
      ba.levels.every(
        (l, i) =>
          Math.abs(
            l.independentTaskCount / ba.selectedTaskCount -
              bb.levels[i].independentTaskCount / bb.selectedTaskCount,
          ) <= FIXED_POLICY.mixTolerance,
      );
    const comparable = !!(enough && known && mix && bloomMix),
      gap = comparable ? a.observedRate - b.observedRate : null;
    const title = !enough
      ? 'Bổ sung dữ liệu ở phía còn thiếu'
      : !known
        ? 'Cần bổ sung độ khó trước khi đối chiếu'
        : !bloomKnown
          ? 'Cần bổ sung Bloom của câu trước khi đối chiếu'
          : !mix
            ? 'Hai phía đang dùng cơ cấu độ khó khác nhau'
            : !bloomMix
              ? 'Hai phía đang kiểm tra cơ cấu Bloom khác nhau'
              : gap >= FIXED_POLICY.adviceGapThreshold
                ? 'Ưu tiên luyện trong điều kiện kiểm tra'
                : gap <= -FIXED_POLICY.adviceGapThreshold
                  ? 'Đối chiếu lại các lượt ôn tập'
                  : 'Tiếp tục luyện đều theo chủ đề';
    const advice = !enough
      ? 'Làm thêm câu mới, tự trả lời trước gợi ý ở nhiều lượt. Chưa dùng tỷ lệ ít mẫu để kết luận trình độ.'
      : !known
        ? 'Giữ nhóm chưa rõ độ khó riêng; không tự đổi từ tên câu hoặc Bloom cũ.'
        : !bloomKnown
          ? 'Gắn nhãn B1–B5 cho các câu chưa được phân loại; không tự suy từ độ khó.'
          : !mix
            ? 'Chọn các lượt có cơ cấu dễ/trung bình/khó tương đồng trước khi diễn giải chênh lệch.'
            : !bloomMix
              ? 'Đối chiếu theo cùng mức Bloom của câu hoặc chọn các lượt có cơ cấu Bloom tương đồng; chưa diễn giải chênh lệch tổng.'
              : gap >= FIXED_POLICY.adviceGapThreshold
                ? 'Chọn câu mới ở cùng chủ đề và nhóm độ khó còn thấp trong Test; sau đó thử một bài tổng hợp. Dữ liệu chưa xác định nguyên nhân của chênh lệch.'
                : 'Xem nhóm độ khó có kết quả thấp, bổ sung nhiệm vụ mới rồi đối chiếu lại ở điều kiện tương đồng.';
    return {
      topicId: t.id,
      comparable,
      gapPercentagePoints: gap === null ? null : gap * 100,
      title,
      advice,
      mixTolerance: FIXED_POLICY.mixTolerance,
      bloomMixComparable: !!bloomMix,
      interpretation: 'Chênh lệch mô tả mẫu; không phải phép đo Bloom hoặc kết luận nguyên nhân.',
    };
  });
  const evidence = calc.evidence,
    activityReports = reports(x, calc);
  profiles.mockExamProfile.examPerformance = {
    scope: 'whole_exam_execution_only',
    recentExamSummaries: activityReports
      .filter((a) => a.profileKind === 'mock_exam')
      .sort((a, b) => time(b.submittedAt) - time(a.submittedAt))
      .slice(0, FIXED_POLICY.maxRecentExamReports),
  };
  profiles.mockExamProfile.profileVersion = fingerprint({
    version: profiles.mockExamProfile.profileVersion,
    examPerformance: profiles.mockExamProfile.examPerformance,
  });
  const diagnostics = {
    inputCount: x.responses.length,
    receivedCount: calc.received,
    effectiveCount: evidence.length,
    mergedCount: calc.received - evidence.length,
    afterCutoffCount: x.responses.length - calc.received,
    sourceExcludedCount: evidence.filter((e) => !e.profileKind || e.reasons.includes('ai')).length,
    gradedCount: evidence.filter((e) => e.gradeable).length,
    candidateCount: evidence.filter((e) => e.candidate).length,
    representativeCount: evidence.filter((e) => e.representative).length,
    selectedCount: evidence.filter((e) => e.selected).length,
  };
  return {
    schemaVersion: '3.0',
    meta: {
      asOf: x.asOf,
      learnerName: profiles.learnerName,
      policy: x.policy,
      warnings,
      mode: 'deterministic-experimental-bloom-rules',
      structuredEvidenceVersion: '1.0',
      questionBloomVersion: '1.0',
      bloomValidationStatus: 'experimental_not_validated',
      policyVersion: POLICY_VERSION,
      policySource: 'hardcoded',
    },
    profiles,
    comparisons,
    activityReports,
    evidence,
    diagnostics,
    steps: [
      {
        id: 'input',
        title: 'Nhận dữ liệu',
        count: diagnostics.effectiveCount,
        unit: 'bản có hiệu lực',
        rule: `${diagnostics.receivedCount} dòng trước mốc → ${diagnostics.effectiveCount} bản sau gộp.`,
        description:
          'Giữ revision cao nhất của một bản trả lời, kiểm câu đã giao, người học và thời điểm.',
      },
      {
        id: 'source',
        title: 'Chấm đúng nguồn',
        count: diagnostics.gradedCount,
        unit: 'bản chấm được',
        rule: `${diagnostics.sourceExcludedCount} bản bị loại ở nguồn. Câu sai hợp lệ vẫn được giữ.`,
        description:
          'Quiz/Ôn vào hồ sơ Ôn, Test vào hồ sơ Test. Không nhận Chat, Quiz Chat hoặc điểm chấm AI.',
      },
      {
        id: 'conditions',
        title: 'Chọn tự làm mới',
        count: diagnostics.candidateCount,
        unit: 'ứng viên',
        rule: 'Chấm được + tự làm được ghi nhận + chưa gặp trong lịch sử đã biết.',
        description:
          'Làm lại, xem gợi ý và thiếu nhật ký được giữ riêng. Một câu đúng chưa chắc được dùng vào mẫu độc lập.',
      },
      {
        id: 'window',
        title: 'Lọc phụ thuộc',
        count: diagnostics.selectedCount,
        unit: 'mẫu được chọn',
        rule: `Mỗi họ/tình huống lấy đại diện; tối đa ${x.policy.maxIndependentUnits} mẫu gần nhất cho mỗi chủ đề và hồ sơ.`,
        description:
          'Không dùng lượt đúng sau luyện để thay kết quả sai đầu tiên. Đổi chế độ không xóa lịch sử đã gặp.',
      },
      {
        id: 'metrics',
        title: 'Tính chỉ số',
        count: 2 * x.bank.topics.length,
        unit: 'phạm vi chủ đề',
        rule: 'N = số mẫu; M = số đúng; K = số lượt khác nhau; tỷ lệ = M/N.',
        description:
          'Chia theo chủ đề, Bloom câu và độ khó. Chưa có dữ liệu thì giữ null; không suy Bloom từ độ khó.',
      },
      {
        id: 'structured',
        title: 'Chấm lý do và bước giải',
        count: evidence.filter((e) => e.structuredEvidence.status === 'scored_components').length,
        unit: 'bản có quy tắc được duyệt',
        rule: 'Lý do: đúng toàn bộ tập lựa chọn. Bước giải: chấm riêng từng lựa chọn. Phần thiếu giữ null.',
        description:
          'Gắn nội dung kiến thức, chấm theo đúng mã và phiên bản quy tắc. Chỉ mẫu được chọn mới vào thống kê từng chủ đề/hồ sơ; chưa đổi điểm thành Bloom.',
      },
      {
        id: 'output',
        title: 'Xuất hai hồ sơ',
        count: 2,
        unit: 'hồ sơ',
        rule: 'Ôn và Test tách riêng; mỗi chủ đề có kết quả theo Bloom câu B1–B5. Tổng kết riêng theo chủ đề bằng quy tắc thử nghiệm, không suy các mức chưa kiểm tra.',
        description:
          'Mỗi mức cần đủ câu, đủ lượt và tỷ lệ đúng đạt ngưỡng. Chọn mức cao nhất đáp ứng; nếu không có thì ghi rõ thiếu dữ liệu hoặc chưa đạt ngưỡng.',
      },
    ],
  };
}
