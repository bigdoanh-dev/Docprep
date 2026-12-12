export const LESSON_SECTIONS = {
  answer: 'Hiểu đơn giản', explain: 'Giải thích từng ý',
  example: 'Ví dụ từng bước', takeaway: 'Điều cần nhớ',
};
export const UNDERSTANDING_SECTIONS = {
  answer: 'Ý chính', explain: 'Ý nghĩa và lý do',
  example: 'Minh họa từ tài liệu', takeaway: 'Điểm cần phân biệt',
};

export const foundationExampleKeys = beginner => beginner ? ['given', 'calculation', 'meaning'] : ['illustration', 'meaning'];

export const REASONING_SECTIONS = {
  answer: 'Trả lời trực tiếp', inputs: 'Dữ kiện và điều kiện', procedure: 'Cách thực hiện',
  interpretation: 'Diễn giải kết quả', comparison: 'Đối chiếu và ý nghĩa khác biệt',
  relationship: 'Quan hệ và lập luận', criterion: 'Tiêu chí và căn cứ',
  judgement: 'Kết luận có điều kiện', explain: 'Giải thích ý nghĩa', limitation: 'Phạm vi và giới hạn',
  example: 'Minh họa từ tài liệu', takeaway: 'Điều cần nhớ',
};

// Conservative text hints, not an LLM topic classifier or a Bloom assessment.
export function questionTask(question) {
  const q = String(question).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replaceAll('đ', 'd');
  if (/\b(la gi|dinh nghia)\b/u.test(q) && !/\b(so sanh|phan biet|danh gia xem|danh gia nhan dinh|nen chon|uu nhuoc diem)\b/u.test(q)) return 'concept';
  if (/\b(danh gia|uu nhuoc diem|lua chon|nen chon|tot hon|phu hop nhat|dung hay sai|tieu chi)\b/u.test(q)) return 'evaluate';
  if (/\b(so sanh|phan biet|khac nhau|doi chieu|giong va khac)\b/u.test(q)) return 'compare';
  if (/\b(tinh toan|hay tinh|cach tinh|quy trinh|cac buoc|ap dung|van dung|thuc hien)\b/u.test(q) || /^tinh\b/u.test(q) || /\btinh\b.*\bthe nao\b/u.test(q)) return 'apply';
  if (/\b(phan tich|moi quan he|moi lien he)\b/u.test(q)) return 'analyze';
  if (/\b(tai sao|vi sao|giai thich nguyen nhan)\b/u.test(q)) return 'explain';
  return 'concept';
}

export function teachingContract(policy, question) {
  const task = questionTask(question), required = ['answer'];
  const allowed = ['answer', 'explain', 'example', 'takeaway', 'limitation'];
  const add = (...sections) => { required.push(...sections); allowed.push(...sections); };
  if (policy.strategy === 'neutral') { /* Only source/coverage checks are imposed. */ }
  else if (policy.strategy === 'application' && task === 'apply') {
    add('procedure', 'interpretation'); allowed.push('inputs');
  } else if (policy.strategy === 'evaluation' && task === 'evaluate') {
    add('criterion', 'judgement');
  } else if (['analysis', 'evaluation'].includes(policy.strategy) && task === 'compare') add('comparison');
  else if (['analysis', 'evaluation'].includes(policy.strategy) && ['explain', 'analyze'].includes(task)) add('relationship');
  else add('explain');
  return { version: 'teaching-structure-v1', kind: 'structure-only', taskDetection: 'keyword-hint', task, strategy: policy.strategy,
    required: [...new Set(required)], allowed: [...new Set(allowed)],
    maxWords: policy.preference === 'concise' ? 45 : 70 };
}

export function contractInstruction(contract) {
  return `YÊU CẦU ĐẦU RA ĐỂ KIỂM TRA: section đầu tiên là answer. Các phần bắt buộc: ${contract.required.map(id => `${id} (${REASONING_SECTIONS[id]})`).join('; ')}. Các section được dùng: ${contract.allowed.join(', ')}. Mỗi ý tối đa ${contract.maxWords} từ. Đưa đúng nội dung vào từng phần, không chỉ gắn nhãn hoặc chép lại định nghĩa. criterion cần nêu tiêu chí và căn cứ; judgement cần nối kết luận với tiêu chí và điều kiện; comparison cần đối chiếu cùng cơ sở và nêu ý nghĩa khác biệt; relationship cần giải thích quan hệ có căn cứ; procedure cần cách làm và lý do; interpretation cần đọc ý nghĩa kết quả. Những phần không được yêu cầu không phải thêm cho đủ độ dài. Nếu nguồn không đủ cho phần bắt buộc, không tự bịa để đạt bố cục.`;
}

export function reasoningSchema(contract, passages) {
  const unit = { type: 'object', additionalProperties: false, required: ['evidence', 'text'], properties: {
    evidence: { type: 'array', minItems: 1, maxItems: 3, items: { type: 'object', additionalProperties: false,
      required: ['reference'], properties: { reference: { type: 'string', enum: foundationReferences(passages).map(r => r.reference) } } } },
    text: { type: 'string', minLength: 1, maxLength: 600 },
  } };
  return { type: 'object', additionalProperties: false, required: ['sentences'], properties: {
    sentences: { type: 'object', additionalProperties: false, required: contract.required,
      properties: Object.fromEntries(contract.required.map(section => [section,
        { type: 'array', minItems: 1, maxItems: 2, items: unit }])) },
  } };
}

const canonical = text => String(text).normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

// Sections and distinct text are observable; these checks do not prove semantic quality.
export function checkTeachingContract(sentences, contract) {
  const issues = [], counts = {};
  if (sentences[0]?.section !== 'answer') issues.push('Thiếu câu trả lời trực tiếp ở section answer đầu tiên.');
  const answerText = new Set(sentences.filter(s => s.section === 'answer').map(s => canonical(s.text)));
  const seen = new Set();
  for (const sentence of sentences) {
    const key = canonical(sentence.text), words = key.split(/\s+/u).length;
    if (!contract.allowed.includes(sentence.section)) issues.push(`Section ${sentence.section} không phù hợp yêu cầu hiện tại.`);
    if (words > contract.maxWords) issues.push(`Ý trong ${sentence.section} quá dài; cần tách ý không quá ${contract.maxWords} từ.`);
    if (!key || seen.has(key) || sentence.section !== 'answer' && answerText.has(key)) {
      issues.push('Phần giải thích/lập luận lặp nguyên văn nội dung khác; phải diễn giải thêm ý nghĩa.');
    } else if (sentence.section !== 'answer' && words < 6) issues.push(`Phần ${sentence.section} chưa có nội dung giải thích đủ rõ.`);
    else counts[sentence.section] = (counts[sentence.section] ?? 0) + 1;
    seen.add(key);
  }
  for (const section of contract.required) if (!counts[section]) issues.push(`Thiếu nội dung đạt yêu cầu trong section ${section} (${REASONING_SECTIONS[section]}).`);
  return { version: contract.version, kind: contract.kind, passed: !issues.length, issues: [...new Set(issues)],
    task: contract.task, strategy: contract.strategy, counts };
}

export function foundationLesson(policy) {
  return policy.depth === 'foundation' && policy.preference !== 'concise';
}

export function basicWording(text) {
  // Expand this source term without adding a definition or changing clinical meaning.
  return text.replace(/(?<![\p{L}\p{N}_-])test(?![\p{L}\p{N}_-])/giu, 'phép kiểm tra');
}

export function foundationReferences(passages) {
  let next = 0;
  return passages.flatMap(p => {
    const result = [];
    for (const sentence of p.text.split(/(?<=[.!?])\s+(?=[A-ZÀ-Ỹ])/u)) {
      let rest = sentence;
      while (rest.length > 250) {
        const end = rest.lastIndexOf(' ', 250);
        if (end <= 0) break;
        result.push(rest.slice(0, end)); rest = rest.slice(end + 1);
      }
      if (rest.trim().split(/\s+/u).length >= 3) result.push(rest.trim());
    }
    return [...new Set(result)].map(quote => ({ reference: `r${next++}`, passage_id: p.id, quote }));
  });
}

export function foundationSchema(passages, { example, beginner, exampleQuote }) {
  const evidence = { type: 'object', additionalProperties: false, required: ['reference'], properties: {
    reference: { type: 'string', enum: foundationReferences(passages).map(r => r.reference) },
  } };
  const item = { type: 'object', additionalProperties: false, required: ['evidence', 'text'], properties: {
    evidence: { type: 'array', minItems: 1, maxItems: 3, items: evidence }, text: { type: 'string', minLength: 1, maxLength: 500 },
  } };
  const exampleRefs = exampleQuote ? foundationReferences(passages)
    .filter(r => exampleQuote.includes(r.quote) || r.quote.includes(exampleQuote)).map(r => r.reference) : [];
  const exampleItem = exampleRefs.length ? { ...item, properties: { ...item.properties,
    evidence: { ...item.properties.evidence, items: { ...evidence, properties: {
      reference: { type: 'string', enum: exampleRefs },
    } } },
  } } : item;
  const plainItem = { ...item, properties: { ...item.properties,
    // Ollama may ignore maxLength when pattern is present: bound the regex
    // itself. Keep math in answer/example and guide these short fields to prose.
    // No unsupported \s escape, quote escapes or alternate Unicode digit sets.
    text: { type: 'string', minLength: 1, maxLength: 230,
      pattern: '^[A-Za-z\u00C0-\u024F\u0300-\u036F\u1E00-\u1EFF .,;:!?()–—-]{1,230}$' },
  } };
  return { type: 'object', additionalProperties: false, required: ['lesson'], properties: { lesson: {
    type: 'object', additionalProperties: false, required: Object.keys(LESSON_SECTIONS), properties: {
      answer: { type: 'array', minItems: 1, maxItems: 8, items: item },
      explain: { type: 'array', minItems: beginner ? 2 : 1, maxItems: 2, items: plainItem },
      example: example ? { type: 'object', additionalProperties: false, required: foundationExampleKeys(beginner),
        properties: Object.fromEntries(foundationExampleKeys(beginner).map(key => [key, exampleItem])) } : { type: 'array', maxItems: 0, items: item },
      takeaway: { type: 'array', minItems: 1, maxItems: 1, items: plainItem },
    },
  } } };
}

// Check observable structure AFTER source checks, not learning effectiveness.
export function checkFoundationLesson(sentences, { example = false, beginner = true } = {}) {
  const counts = Object.fromEntries(Object.keys(LESSON_SECTIONS).map(section => [section, sentences.filter(s => s.section === section).length]));
  const issues = [];
  if (sentences[0]?.section !== 'answer') issues.push('Mở đầu bằng ý trả lời trực tiếp trong section answer.');
  if (counts.explain < (beginner ? 2 : 1)) issues.push(`Cần ${beginner ? 'ít nhất hai ý ngắn' : 'một ý'} giải thích khái niệm/thuật ngữ trong section explain.`);
  if (example && counts.example < 2) issues.push('Ví dụ phải có ít nhất hai bước giải thích trong section example, không chỉ chép một phép tính.');
  if (!counts.takeaway) issues.push('Thiếu một ý ghi nhớ ngắn trong section takeaway.');
  if (sentences.some(s => !Object.hasOwn(LESSON_SECTIONS, s.section))) issues.push('Mỗi câu cần section answer, explain, example hoặc takeaway.');
  if (sentences.some(s => ['explain', 'takeaway'].includes(s.section) && s.text.trim().split(/\s+/u).length > 45)) {
    issues.push('Chia phần giải thích thành các ý ngắn, mỗi ý không quá 45 từ.');
  }
  if (sentences.some(s => s.section === 'explain' && (s.text.match(/\p{L}{2,}/gu) ?? []).length < 10)) {
    issues.push('Phần explain cần diễn giải bằng lời đủ rõ; công thức chỉ được bổ trợ, không thay thế lời giải thích.');
  }
  const explanations = sentences.filter(s => ['explain', 'example', 'takeaway'].includes(s.section)).map(s => s.text.normalize('NFC').trim().toLowerCase());
  if (new Set(explanations).size !== explanations.length) issues.push('Các ý giải thích không được lặp nguyên văn.');
  const answers = new Set(sentences.filter(s => s.section === 'answer').map(s => canonical(s.text)));
  if (sentences.some(s => s.section === 'explain' && answers.has(canonical(s.text)))) issues.push('Phần explain phải diễn giải ý nghĩa, không chép lại câu answer.');
  return { version: 'foundation-structure-v2', kind: 'structure-only', passed: !issues.length, issues, counts };
}
