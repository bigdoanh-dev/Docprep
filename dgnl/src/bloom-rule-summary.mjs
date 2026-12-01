// Experimental, deterministic rule for this demo. Not a validated cognitive measurement.
export const BLOOM_RULE_VERSION = 'bloom-question-rules-demo-v1';
import { FIXED_POLICY } from './policy.mjs';
const DEFAULT_BLOOM_RULE = FIXED_POLICY.bloomSummary;

const percent = (value) =>
  new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 }).format(value * 100) + '%';

export function summarizeBloomByRule(evidence) {
  const rule = DEFAULT_BLOOM_RULE;
  const levels = evidence.levels.map((l) => {
    const checks = {
      sampleCountMet: l.independentTaskCount >= rule.minIndependentTasks,
      runCountMet: l.measurementRunCount >= rule.minMeasurementRuns,
      rateMet: l.observedRate !== null && l.observedRate >= rule.minCorrectRate,
    };
    const status = !l.independentTaskCount
      ? 'no_evidence'
      : !checks.sampleCountMet || !checks.runCountMet
        ? 'insufficient_evidence'
        : checks.rateMet
          ? 'meets_demo_rule'
          : 'threshold_not_met';
    const facts = `${l.correctCount}/${l.independentTaskCount} câu đúng${l.observedRate === null ? '' : ' = ' + percent(l.observedRate)}; ${l.measurementRunCount} lượt`;
    const reason =
      status === 'no_evidence'
        ? `${l.bloomLevel}: chưa có mẫu tự làm mới được chọn.`
        : status === 'insufficient_evidence'
          ? `${l.bloomLevel}: ${facts}. Cần ít nhất ${rule.minIndependentTasks} câu và ${rule.minMeasurementRuns} lượt ở chính mức này.`
          : status === 'threshold_not_met'
            ? `${l.bloomLevel}: ${facts}, dưới ngưỡng ${percent(rule.minCorrectRate)}.`
            : `${l.bloomLevel}: ${facts}. Đáp ứng quy tắc thử nghiệm.`;
    return {
      level: l.bloomLevel,
      label: l.label,
      independentTaskCount: l.independentTaskCount,
      correctCount: l.correctCount,
      incorrectCount: l.incorrectCount,
      measurementRunCount: l.measurementRunCount,
      observedRate: l.observedRate,
      checks,
      status,
      reason,
      evidenceRefs: [...l.evidenceRefs],
    };
  });
  const supported = levels.filter((l) => l.status === 'meets_demo_rule');
  const underThreshold = levels.filter((l) => l.status === 'threshold_not_met');
  const insufficient = levels.filter((l) => l.status === 'insufficient_evidence');
  const unobserved = levels.filter((l) => l.status === 'no_evidence');
  const selected = supported.at(-1) ?? null;
  const status = selected
    ? 'estimated_demo'
    : underThreshold.length
      ? 'threshold_not_met'
      : insufficient.length
        ? 'insufficient_evidence'
        : evidence.unlabelledTaskCount
          ? 'unclassified_evidence'
          : 'no_evidence';
  let reason = selected
    ? `${selected.reason} Chọn mức cao nhất trong các mức đáp ứng quy tắc, không suy các mức chưa kiểm tra.`
    : status === 'threshold_not_met'
      ? `Chưa đạt ngưỡng xác nhận ${underThreshold.map((l) => l.level).join(', ')}. ${underThreshold.map((l) => l.reason).join(' ')} Không tự gán xuống B1 hoặc B2.`
      : status === 'insufficient_evidence'
        ? `Chưa đủ mẫu hoặc lượt ở từng mức đã kiểm tra. ${insufficient.map((l) => l.reason).join(' ')}`
        : status === 'unclassified_evidence'
          ? 'Có mẫu bài làm nhưng chưa có nhãn B1–B5; cần phân loại câu trước khi tổng kết.'
          : 'Chưa có mẫu tự làm mới đủ điều kiện trong chủ đề và hồ sơ này.';
  if (selected && underThreshold.length)
    reason += ` Các mức ${underThreshold.map((l) => l.level).join(', ')} chưa đạt ngưỡng; vẫn giữ riêng để kiểm tra lại.`;
  if (selected && insufficient.length)
    reason += ` Các mức ${insufficient.map((l) => l.level).join(', ')} còn thiếu mẫu/lượt.`;
  if (evidence.unlabelledTaskCount)
    reason += ` Có ${evidence.unlabelledTaskCount} mẫu chưa có nhãn, chưa được dùng để xác nhận mức.`;
  const observedLevels = levels.filter((l) => l.independentTaskCount > 0).map((l) => l.level);
  const sufficientLevels = levels
    .filter((l) => l.checks.sampleCountMet && l.checks.runCountMet)
    .map((l) => l.level);
  const next = selected ? (levels[levels.indexOf(selected) + 1] ?? null) : null;
  const nextTarget = next
    ? {
        level: next.level,
        label: next.label,
        status: next.status,
        reason:
          next.status === 'threshold_not_met'
            ? `Củng cố ${next.level} · ${next.label}: ${next.correctCount}/${next.independentTaskCount} câu đúng, cần từ ${percent(rule.minCorrectRate)}.`
            : `Bổ sung câu mới ở ${next.level} · ${next.label}: cần đủ ${rule.minIndependentTasks} câu qua ${rule.minMeasurementRuns} lượt trước khi kết luận.`,
      }
    : null;
  const displayLabel = selected
    ? `${selected.level} · ${selected.label}`
    : status === 'no_evidence'
      ? 'Chưa có dữ liệu'
      : status === 'unclassified_evidence'
        ? 'Chưa có nhãn câu'
        : status === 'threshold_not_met'
          ? `Chưa đạt ngưỡng ${underThreshold.map((l) => l.level).join(', ')}`
          : 'Chưa đủ mẫu/lượt';
  const summaryMessage = selected
    ? `${selected.correctCount}/${selected.independentTaskCount} câu đúng ở ${selected.level}, qua ${selected.measurementRunCount} lượt. ${nextTarget?.reason ?? 'Đáp ứng mức cao nhất B5 trong khung demo.'}`
    : reason;
  return {
    estimatedBloomLevel: selected?.level ?? null,
    status,
    reason,
    displayLabel,
    summaryMessage,
    nextTarget,
    coverage: {
      observedLevels,
      sufficientLevels,
      unobservedLevels: unobserved.map((l) => l.level),
      allLevelsSufficient: sufficientLevels.length === levels.length,
    },
    methodVersion: BLOOM_RULE_VERSION,
    validationStatus: 'experimental_not_validated',
    basis: 'independent_answer_correctness_by_question_bloom',
    thresholds: { ...rule },
    probabilities: null,
    selectedEvidenceRefs: selected ? [...selected.evidenceRefs] : [],
    supportedLevels: supported.map((l) => l.level),
    underThresholdLevels: underThreshold.map((l) => l.level),
    insufficientLevels: insufficient.map((l) => l.level),
    unobservedLevels: unobserved.map((l) => l.level),
    levels,
    interpretation:
      'Mức tổng kết theo quy tắc demo trên kết luận đúng/sai. Điểm lý do và bước giải giữ riêng; không xác nhận toàn bộ năng lực nhận thức.',
  };
}
