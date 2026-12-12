// Grounded fixture for exercising the basic lesson contract with a controlled model.
export function lessonFixture(passage, quote) {
  const example = passage.text.match(/Ví dụ(?:\s|:)[\s\S]*$/u)[0];
  const added = (section, text) => ({ section, text, claims: [], evidence: [{ passage_id: passage.id, quote: example }] });
  return { sentences: [
    { section: 'answer', text: quote, claims: [0], evidence: [] },
    { section: 'explain', text: 'Trong bảng, a là dương tính thật và b là dương tính giả.', claims: [0], evidence: [] },
    { section: 'explain', text: 'Trong bảng, c là âm tính giả và d là âm tính thật.', claims: [0], evidence: [] },
    added('example', 'Ví dụ giả định xét một nhóm gồm 200 người có bệnh.'),
    added('example', 'Trong nhóm này, kết quả dương tính phát hiện 180 người; độ nhạy là 180 ÷ 200 = 90%.'),
    { section: 'takeaway', text: 'Kết quả được đối chiếu với chuẩn vàng để xác định đúng hay sai.', claims: [0], evidence: [] },
  ] };
}

export function groundedLessonFixture(passage, quote) {
  const lesson = { answer: [], explain: [], example: [], takeaway: [] };
  for (const sentence of lessonFixture(passage, quote).sentences) lesson[sentence.section].push({
    text: sentence.text, evidence: sentence.evidence.length ? sentence.evidence : [{ passage_id: passage.id, quote }],
  });
  return { lesson };
}

export function reasoningFixture(passage, quote) {
  return { sentences: [
    { section: 'answer', text: quote, claims: [0], evidence: [] },
    { section: 'comparison', text: 'Độ nhạy xét người có bệnh; độ đặc hiệu xét người không có bệnh.', claims: [],
      evidence: [{ passage_id: passage.id, quote: 'Độ nhạy là khả năng của test phát hiện đúng người có bệnh' },
        { passage_id: passage.id, quote: 'Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh' }] },
  ] };
}
