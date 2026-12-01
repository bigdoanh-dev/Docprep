export const QUESTION_BLOOM_FRAMEWORK = 'bloom-cognitive-subset-1-5-project-v1';
export const BLOOM_LABELS = ['Nhớ', 'Hiểu', 'Vận dụng', 'Phân tích', 'Đánh giá'];
export const validBloom = (value) => typeof value === 'string' && /^B[1-5]$/.test(value);

export function validateQuestionBloom(x, add) {
  const framework = x.bank.bloomFrameworkVersion;
  if (framework !== undefined && framework !== QUESTION_BLOOM_FRAMEWORK) {
    add(
      'bank.bloomFrameworkVersion',
      'Demo sử dụng khung năm mức B1–B5; không tự đổi từ khung khác.',
    );
  }
  for (const [i, q] of x.bank.questions.entries()) {
    if (
      (q.bloomLevel !== undefined && q.bloomLevel !== null && !validBloom(q.bloomLevel)) ||
      (framework === QUESTION_BLOOM_FRAMEWORK && !validBloom(q.bloomLevel))
    ) {
      add(
        `bank.questions[${i}].bloomLevel`,
        'Bloom câu phải là B1, B2, B3, B4 hoặc B5. Khai báo khung mới thì mỗi câu phải có nhãn.',
      );
    }
  }
}

// Descriptive observations only. No max-label, average or difficulty-to-Bloom conversion.
export function summarizeQuestionBloom(rows) {
  const selected = rows.filter((e) => e.selected);
  const unlabelled = selected.filter((e) => !validBloom(e.bloomLevel));
  return {
    frameworkVersion: QUESTION_BLOOM_FRAMEWORK,
    meaning: 'Cấp độ yêu cầu của câu hỏi; không phải mức thành thạo của người học.',
    selectedTaskCount: selected.length,
    unlabelledTaskCount: unlabelled.length,
    unlabelledEvidenceRefs: unlabelled.map((e) => e.id),
    levels: BLOOM_LABELS.map((label, i) => {
      const bloomLevel = `B${i + 1}`,
        items = selected.filter((e) => e.bloomLevel === bloomLevel);
      const correctCount = items.filter((e) => e.grade === 'correct').length;
      return {
        bloomLevel,
        label,
        independentTaskCount: items.length,
        correctCount,
        incorrectCount: items.length - correctCount,
        measurementRunCount: new Set(items.map((e) => e.runId)).size,
        observedRate: items.length ? correctCount / items.length : null,
        evidenceRefs: items.map((e) => e.id),
      };
    }),
  };
}
