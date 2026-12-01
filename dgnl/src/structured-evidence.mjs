// Structured observations describe work products, not Bloom labels.
import { createHash } from 'node:crypto';
const canonical = (v) =>
  Array.isArray(v)
    ? v.map(canonical)
    : object(v)
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, canonical(v[k])]),
        )
      : v;
const hash = (v) =>
  createHash('sha256')
    .update(JSON.stringify(canonical(v)))
    .digest('hex');
const key = (id, version) => `${id}@${version}`;
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const id = (value) => typeof value === 'string' && value.length > 0;

export function validateStructuredInput(x, add) {
  const list = (value, path) => {
    if (value === undefined) return [];
    if (!Array.isArray(value)) {
      add(path, 'Cần một mảng.');
      return [];
    }
    return value;
  };
  const uniqueIds = (values, path) => {
    if (
      !Array.isArray(values) ||
      values.some((v) => !id(v)) ||
      new Set(values).size !== values.length
    ) {
      add(path, 'Cần mảng mã không trùng.');
      return false;
    }
    return true;
  };
  const components = list(x.bank.knowledgeComponents, 'bank.knowledgeComponents');
  const rules = list(x.bank.scoringRules, 'bank.scoringRules');
  if (components.length > 1000 || rules.length > 2500)
    add('bank', 'Vượt giới hạn nội dung hoặc quy tắc của demo.');
  const topics = new Set(x.bank.topics.map((t) => t.id)),
    componentMap = new Map(),
    ruleMap = new Map();
  for (const [i, c] of components.entries()) {
    const p = `bank.knowledgeComponents[${i}]`;
    if (!object(c) || !id(c.id) || !id(c.label) || !topics.has(c.topicId)) {
      add(p, 'Cần mã, tên và chủ đề hợp lệ.');
      continue;
    }
    if (componentMap.has(c.id)) add(p, 'Trùng mã nội dung.');
    componentMap.set(c.id, c);
  }
  const validateChoices = (part, path, many) => {
    if (
      !object(part) ||
      !id(part.prompt) ||
      !Number.isFinite(part.maxPoints) ||
      part.maxPoints <= 0 ||
      part.maxPoints > 100
    ) {
      add(path, 'Cần lời yêu cầu và điểm tối đa lớn hơn 0, không quá 100.');
      return;
    }
    if (
      !Array.isArray(part.options) ||
      part.options.length < 2 ||
      part.options.length > 20 ||
      part.options.some((o) => !object(o) || !id(o.id) || !id(o.text)) ||
      new Set(part.options.map((o) => o?.id)).size !== part.options.length
    ) {
      add(path + '.options', 'Cần 2–20 lựa chọn có mã riêng và nội dung.');
      return;
    }
    const options = new Set(part.options.map((o) => o.id));
    if (many) {
      if (
        uniqueIds(part.correctOptionIds, path + '.correctOptionIds') &&
        (!part.correctOptionIds.length || part.correctOptionIds.some((v) => !options.has(v)))
      )
        add(path, 'Tập lý do đúng phải thuộc danh sách lựa chọn.');
    } else if (!options.has(part.correctOptionId))
      add(path, 'Đáp án bước giải phải thuộc danh sách lựa chọn.');
  };
  for (const [i, rule] of rules.entries()) {
    const p = `bank.scoringRules[${i}]`;
    if (
      !object(rule) ||
      !id(rule.id) ||
      !id(rule.label) ||
      !Number.isInteger(rule.version) ||
      rule.version < 1 ||
      !topics.has(rule.topicId) ||
      !['approved', 'draft', 'retired'].includes(rule.status) ||
      rule.method !== 'exact-choice-v1'
    ) {
      add(p, 'Cần mã, phiên bản, chủ đề, trạng thái và method exact-choice-v1.');
      continue;
    }
    if (['bloomLevel', 'cognitiveLevel', 'taskBloom', 'criterionId'].some((k) => k in rule))
      add(p, 'Quy tắc chấm không phải nhãn Bloom đổi tên.');
    const rk = key(rule.id, rule.version);
    if (ruleMap.has(rk)) add(p, 'Trùng mã và phiên bản quy tắc.');
    ruleMap.set(rk, rule);
    validateChoices(rule.reason, p + '.reason', true);
    if (!Array.isArray(rule.steps) || !rule.steps.length || rule.steps.length > 20) {
      add(p + '.steps', 'Cần 1–20 bước giải.');
      continue;
    }
    const stepIds = new Set();
    rule.steps.forEach((step, j) => {
      if (!object(step) || !id(step.id) || stepIds.has(step.id))
        add(`${p}.steps[${j}]`, 'Bước giải cần mã không trùng.');
      else stepIds.add(step.id);
      validateChoices(step, `${p}.steps[${j}]`, false);
    });
  }
  const qs = new Map();
  x.bank.questions.forEach((q, i) => {
    const p = `bank.questions[${i}]`;
    qs.set(key(q.id, q.version), q);
    if (
      q.knowledgeComponentIds !== undefined &&
      uniqueIds(q.knowledgeComponentIds, p + '.knowledgeComponentIds')
    ) {
      for (const cid of q.knowledgeComponentIds)
        if (componentMap.get(cid)?.topicId !== q.topicId)
          add(p, 'Nội dung phải tồn tại và thuộc cùng chủ đề với câu.');
    }
    if (q.scoringRuleRef !== undefined) {
      const r = q.scoringRuleRef;
      if (
        !object(r) ||
        !id(r.id) ||
        !Number.isInteger(r.version) ||
        r.version < 1 ||
        ruleMap.get(key(r.id, r.version))?.topicId !== q.topicId
      )
        add(p + '.scoringRuleRef', 'Cần quy tắc đúng mã, phiên bản và chủ đề.');
      if (!q.knowledgeComponentIds?.length)
        add(p, 'Câu có quy tắc chi tiết cần chỉ rõ nội dung kiến thức.');
    }
  });
  x.responses.forEach((r, i) => {
    if (!object(r) || r.structuredAnswer === undefined) return;
    const p = `responses[${i}].structuredAnswer`,
      answer = r.structuredAnswer;
    if (!object(answer)) {
      add(p, 'Cần object câu trả lời có cấu trúc.');
      return;
    }
    if (Object.keys(answer).some((k) => !['selectedReasonIds', 'stepResponses'].includes(k)))
      add(p, 'Chỉ nhận lựa chọn thô; không nhận điểm, trạng thái hoặc mức tự khai.');
    const q = qs.get(key(r.questionId, r.questionVersion)),
      rule = q?.scoringRuleRef && ruleMap.get(key(q.scoringRuleRef.id, q.scoringRuleRef.version));
    if (!rule || !Array.isArray(rule.reason?.options) || !Array.isArray(rule.steps)) {
      add(p, 'Chưa có định nghĩa quy tắc hợp lệ cho phần trả lời này.');
      return;
    }
    if (r.status !== 'submitted') add(p, 'Bản chưa nộp hoặc lỗi không được chứa phần giải đã nộp.');
    if (
      answer.selectedReasonIds !== undefined &&
      uniqueIds(answer.selectedReasonIds, p + '.selectedReasonIds')
    ) {
      const options = new Set(rule.reason.options.filter(object).map((o) => o.id));
      if (answer.selectedReasonIds.some((v) => !options.has(v)))
        add(p, 'Lý do được chọn không có trong quy tắc.');
    }
    const steps = new Map(rule.steps.filter(object).map((s) => [s.id, s])),
      seen = new Set();
    for (const [j, step] of list(answer.stepResponses, p + '.stepResponses').entries()) {
      const def = object(step) && steps.get(step.stepId);
      if (
        !def ||
        seen.has(step.stepId) ||
        Object.keys(step).some((k) => !['stepId', 'selectedOptionId'].includes(k)) ||
        !Array.isArray(def.options) ||
        !def.options.some((o) => object(o) && o.id === step.selectedOptionId)
      )
        add(
          `${p}.stepResponses[${j}]`,
          'Cần bước không trùng và lựa chọn hợp lệ; không nhận điểm tự khai.',
        );
      else seen.add(step.stepId);
    }
  });
}

export function attachStructuredEvidence(x, evidence) {
  const qs = new Map(x.bank.questions.map((q) => [key(q.id, q.version), q]));
  const rules = new Map((x.bank.scoringRules ?? []).map((r) => [key(r.id, r.version), r]));
  const components = new Map((x.bank.knowledgeComponents ?? []).map((c) => [c.id, c]));
  const answers = new Map(x.responses.map((r) => [key(r.id, r.revision), r]));
  for (const e of evidence) {
    const q = qs.get(key(e.questionId, e.questionVersion));
    e.knowledgeComponents = (q.knowledgeComponentIds ?? []).map((cid) => ({
      id: cid,
      label: components.get(cid).label,
    }));
    if (!q.scoringRuleRef) {
      e.structuredEvidence = {
        status: 'not_collected',
        reason: 'Câu gốc chưa thu thập lý do và bước giải.',
      };
      continue;
    }
    const rule = rules.get(key(q.scoringRuleRef.id, q.scoringRuleRef.version));
    const allowed =
      e.gradeable && e.profileKind && !e.reasons.includes('ai') && rule.status === 'approved';
    const answer = answers.get(key(e.id, e.revision))?.structuredAnswer ?? {};
    const make = (definition, selectedIds, correctIds) => {
      const supplied = selectedIds.length > 0;
      const correct =
        supplied &&
        selectedIds.length === correctIds.length &&
        correctIds.every((v) => selectedIds.includes(v));
      return {
        prompt: definition.prompt,
        options: definition.options,
        selectedIds,
        correctIds,
        maxPoints: definition.maxPoints,
        status: !allowed ? 'ungraded' : !supplied ? 'missing' : correct ? 'correct' : 'incorrect',
        earnedPoints: !allowed || !supplied ? null : correct ? definition.maxPoints : 0,
      };
    };
    const responses = new Map(
      (answer.stepResponses ?? []).map((s) => [s.stepId, s.selectedOptionId]),
    );
    const reason = make(rule.reason, answer.selectedReasonIds ?? [], rule.reason.correctOptionIds);
    const steps = rule.steps.map((s) => ({
      stepId: s.id,
      ...make(s, responses.has(s.id) ? [responses.get(s.id)] : [], [s.correctOptionId]),
    }));
    e.structuredEvidence = {
      status: allowed ? 'scored_components' : 'ungraded',
      reason: !allowed
        ? 'Nguồn/câu/kết quả chưa hợp lệ hoặc quy tắc chưa được duyệt.'
        : 'Chấm từng phần riêng; phần thiếu giữ null. Không dùng tổng điểm để gán Bloom.',
      ruleRef: { ...q.scoringRuleRef },
      ruleLabel: rule.label,
      definitionHash: hash(rule),
      method: rule.method,
      includedInProfile: !!(allowed && e.selected),
      conclusionCorrect: e.gradeable ? e.grade === 'correct' : null,
      reasonSelection: reason,
      steps,
    };
  }
}

const totals = (parts) => {
  const scored = parts.filter((p) => ['correct', 'incorrect'].includes(p.status));
  const earnedPoints = scored.reduce((sum, p) => sum + p.earnedPoints, 0);
  const answeredMaxPoints = scored.reduce((sum, p) => sum + p.maxPoints, 0);
  const offeredMaxPoints = parts.reduce((sum, p) => sum + p.maxPoints, 0);
  return {
    offeredCount: parts.length,
    answeredCount: scored.length,
    missingCount: parts.length - scored.length,
    earnedPoints,
    answeredMaxPoints,
    offeredMaxPoints,
    observedRate: answeredMaxPoints ? earnedPoints / answeredMaxPoints : null,
    completionRate: parts.length ? scored.length / parts.length : null,
  };
};

export function summarizeStructuredEvidence(x, rows, topicId) {
  const selected = rows.filter((e) => e.selected);
  const scored = selected.filter((e) => e.structuredEvidence.status === 'scored_components');
  const groups = new Map();
  for (const e of scored) {
    const rk = key(e.structuredEvidence.ruleRef.id, e.structuredEvidence.ruleRef.version);
    if (!groups.has(rk)) groups.set(rk, []);
    groups.get(rk).push(e);
  }
  return {
    method: 'structured-observations-v1',
    selectedTaskCount: selected.length,
    tasksWithApprovedRule: scored.length,
    knowledgeComponents: (x.bank.knowledgeComponents ?? [])
      .filter((c) => c.topicId === topicId)
      .map((c) => {
        const matched = selected.filter((e) => e.knowledgeComponents.some((k) => k.id === c.id));
        const detailed = matched.filter((e) => e.structuredEvidence.status === 'scored_components');
        return {
          id: c.id,
          label: c.label,
          selectedTaskCount: matched.length,
          correctConclusionCount: matched.filter((e) => e.grade === 'correct').length,
          tasksWithApprovedRule: detailed.length,
          evidenceRefs: matched.map((e) => e.id),
        };
      }),
    byRuleVersion: [...groups.values()].map((es) => ({
      ruleRef: es[0].structuredEvidence.ruleRef,
      ruleLabel: es[0].structuredEvidence.ruleLabel,
      definitionHash: es[0].structuredEvidence.definitionHash,
      selectedTaskCount: es.length,
      reasonSelection: totals(es.map((e) => e.structuredEvidence.reasonSelection)),
      steps: totals(es.flatMap((e) => e.structuredEvidence.steps)),
      evidenceRefs: es.map((e) => e.id),
    })),
    interpretation:
      'Chỉ mô tả phần đã kiểm tra. Không cộng các nội dung chồng nhau; không trộn điểm khác phiên bản quy tắc; chưa suy ra Bloom.',
  };
}
