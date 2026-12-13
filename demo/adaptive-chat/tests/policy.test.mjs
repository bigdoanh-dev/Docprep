// Pure policy/pipeline checks: no HTTP server, browser, Ollama or demo process.
import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeProfiles, teachingPolicy, SAMPLES } from '../profiles.mjs';
import { foundationSchema, foundationReferences, UNDERSTANDING_SECTIONS, teachingContract, checkTeachingContract, questionTask } from '../pedagogy.mjs';
import { runChat } from '../engine.mjs';
import { loadSeedCorpus, retrieve } from '../corpus.mjs';
import { groundedLessonFixture, reasoningFixture } from './lesson-fixture.mjs';

const profile = bloom => normalizeProfiles({ profileKind: 'learning', topics: [{
  topicId: 'sang-loc', bloomEstimate: { estimatedBloomLevel: bloom, status: 'estimated_demo' },
}] });
const corpus = await loadSeedCorpus(new URL('../../../backend/seed/content/documents.yaml', import.meta.url));
const question = 'Độ nhạy và độ đặc hiệu khác nhau thế nào?';
const passage = retrieve(corpus, question, 'sang-loc').passages[0];
const quote = passage.text.split('. ')[0];
const input = (bloom, extra = {}) => ({ question, topicId: 'sang-loc', profiles: profile(bloom), ...extra });
const controlled = render => ({ corpus, prompts: { answer: 'answer', check: 'check', render: 'render', foundation: 'foundation' },
  complete: async request => {
    const data = request.task === 'answer' ? { claims: [{ text: quote, passage_ids: [passage.id] }], evidence: [{ passage_id: passage.id, quote }] }
      : request.task === 'render' ? render(request)
        : { verdicts: [...request.user.matchAll(/^Claim (\d+):/gm)].map(m => ({ i: Number(m[1]), verdict: 'yes' })) };
    return { text: JSON.stringify(data) };
  },
});

test('B2 through B5 select separate teaching strategies and preserve measured Bloom', () => {
  const expected = { B2: 'understanding', B3: 'application', B4: 'analysis', B5: 'evaluation' };
  const policies = Object.entries(expected).map(([bloom, strategy]) => {
    const p = teachingPolicy(profile(bloom), 'learning', 'sang-loc');
    assert.equal(p.bloom, bloom); assert.equal(p.strategy, strategy);
    assert.equal(p.version, 'imported-profile-teaching-v5');
    return p;
  });
  assert.equal(new Set(policies.map(p => p.instruction)).size, 4);
  // Both remain compatible with consumers using the older depth categories.
  assert.equal(policies[2].depth, 'advanced'); assert.equal(policies[3].depth, 'advanced');
});

test('explicit basic overrides teaching style without changing the learner snapshot', () => {
  const p = profile('B5'), original = JSON.stringify(p);
  const basic = teachingPolicy(p, 'learning', 'sang-loc', 'basic');
  assert.equal(basic.bloom, 'B5'); assert.equal(basic.strategy, 'foundation');
  assert.equal(basic.depth, 'foundation'); assert.equal(JSON.stringify(p), original);
});

test('concise and detailed alter elaboration budget while preserving B2-B5 strategies', () => {
  for (const bloom of ['B2', 'B3', 'B4', 'B5']) {
    const p = profile(bloom), auto = teachingPolicy(p, 'learning', 'sang-loc');
    const concise = teachingPolicy(p, 'learning', 'sang-loc', 'concise');
    const detailed = teachingPolicy(p, 'learning', 'sang-loc', 'detailed');
    assert.equal(concise.strategy, auto.strategy); assert.equal(detailed.strategy, auto.strategy);
    assert.ok(concise.additions < auto.additions); assert.ok(detailed.additions > auto.additions);
  }
  assert.equal(teachingPolicy(profile('B1'), 'learning', 'sang-loc').additions, 7);
});

test('B2 lesson accepts one meaning explanation and a compact illustration with interpretation', async () => {
  const result = await runChat(input('B2'), controlled(request => {
    const schema = request.schema.properties.lesson.properties;
    assert.equal(schema.explain.minItems, 1);
    assert.deepEqual(schema.example.required, ['illustration', 'meaning']);
    const data = groundedLessonFixture(passage, quote);
    data.lesson.explain = data.lesson.explain.slice(0, 1);
    data.lesson.example = { illustration: data.lesson.example[0], meaning: data.lesson.example[1] };
    return data;
  }));
  const answer = result.answers[0];
  assert.equal(answer.adapted, true);
  assert.deepEqual(answer.sections.map(s => s.title), Object.values(UNDERSTANDING_SECTIONS));
  assert.equal(answer.pedagogy.counts.explain, 1);
  assert.equal(answer.pedagogy.counts.example, 2);
});

test('B2 cannot label a source-unsupported illustration as successfully adapted', async () => {
  const result = await runChat(input('B2'), controlled(() => {
    const data = groundedLessonFixture(passage, quote);
    data.lesson.explain = data.lesson.explain.slice(0, 1);
    data.lesson.example = { illustration: { text: 'Số liệu bịa 999999999.', evidence: [{ passage_id: passage.id, quote }] },
      meaning: data.lesson.example[1] };
    return data;
  }));
  assert.equal(result.answers[0].adapted, false);
  assert.equal(result.answers[0].text, result.base.text);
});

test('a B2 learner requesting basic gets the B1 schema without rewriting the measured level', async () => {
  const result = await runChat(input('B2', { preference: 'basic' }), controlled(request => {
    const schema = request.schema.properties.lesson.properties;
    assert.equal(schema.explain.minItems, 2);
    assert.deepEqual(schema.example.required, ['given', 'calculation', 'meaning']);
    return groundedLessonFixture(passage, quote);
  }));
  assert.equal(result.answers[0].adapted, true);
  assert.equal(result.answers[0].policy.bloom, 'B2');
  assert.equal(result.answers[0].policy.strategy, 'foundation');
  assert.equal(result.answers[0].sections[0].title, 'Hiểu đơn giản');
});

test('overlong analysis cannot silently discard content while evaluation has a larger budget', async () => {
  const results = [];
  for (const bloom of ['B4', 'B5']) {
    results.push(await runChat(input(bloom), controlled(() => ({ sentences: [
      { section: 'answer', text: quote, claims: [0], evidence: [] },
      { section: 'comparison', text: 'Độ nhạy xét người có bệnh; độ đặc hiệu xét người không có bệnh.', claims: [], evidence: [{ passage_id: passage.id, quote }] },
      ...['a là dương tính thật', 'b là dương tính giả', 'c là âm tính giả']
        .map(fact => ({ section: 'explain', text: `Trong bảng so sánh với chuẩn vàng, ${fact}.`, claims: [], evidence: [{ passage_id: passage.id, quote }] })),
    ] }))));
  }
  assert.equal(results[0].answers[0].adapted, false);
  assert.match(results[0].answers[0].fallbackReason, /không quá 4 ý/);
  assert.equal(results[1].answers[0].adapted, true);
  assert.equal(results[1].answers[0].text.split('\n\n').length, 5);
});

test('a supported numeric example is not rejected merely because legacy claim ids are also present', async () => {
  const result = await runChat(input('B4'), controlled(() => ({ sentences: [
    ...reasoningFixture(passage, quote).sentences,
    { section: 'example', text: 'Trong ví dụ giả định, độ nhạy là 180 ÷ 200 = 90%.', claims: [0],
      evidence: [{ passage_id: passage.id, quote: 'độ nhạy là 180 ÷ 200 = 90%' }] },
  ] })));
  assert.equal(result.answers[0].adapted, true);
  assert.ok(result.answers[0].text.includes('90%'));
});

test('advanced answers use compact evidence references without model-generated claim ids', async () => {
  const refs = foundationReferences([passage]);
  const sensitivity = refs.find(r => r.quote.startsWith('Độ nhạy là'));
  const specificity = refs.find(r => r.quote.startsWith('Độ đặc hiệu là'));
  const result = await runChat(input('B4'), controlled(request => {
    const properties = request.schema.properties.sentences.properties.answer.items.properties;
    assert.equal(properties.claims, undefined);
    assert.ok(properties.evidence.items.properties.reference.enum.includes(sensitivity.reference));
    return { sentences: {
      answer: [{ text: quote, evidence: [{ reference: refs[0].reference }] }],
      comparison: [{ text: 'Độ nhạy xét người có bệnh; độ đặc hiệu xét người không có bệnh.',
        evidence: [{ reference: sensitivity.reference }, { reference: specificity.reference }] }],
    } };
  }));
  assert.equal(result.answers[0].adapted, true);
});

test('reverse coverage is rechecked after removing a unit that carried a base fact', async () => {
  const sensitivity = 'Độ nhạy là khả năng của test phát hiện đúng người có bệnh.';
  const specificity = 'Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh.';
  const deps = controlled(() => ({ sentences: [
    { section: 'answer', text: sensitivity, evidence: [{ passage_id: passage.id, quote: sensitivity.slice(0, -1) }] },
    { section: 'comparison', text: 'Nhóm được xét đối với độ nhạy là những người đang có bệnh.',
      evidence: [{ passage_id: passage.id, quote: sensitivity.slice(0, -1) }] },
    { section: 'explain', text: specificity, evidence: [{ passage_id: passage.id, quote: specificity.slice(0, -1) }] },
  ] }));
  const complete = deps.complete;
  let coverageRechecks = 0;
  deps.complete = async request => {
    if (request.task === 'answer') return { text: JSON.stringify({ claims: [sensitivity, specificity].map(text => ({ text, passage_ids: [passage.id] })),
      evidence: [{ passage_id: passage.id, quote }] }) };
    if (request.task !== 'check') return complete(request);
    const items = [...request.user.matchAll(/^Claim (\d+):/gm)];
    const finalCoverage = items.length === 2 && request.user.includes(`Cited passages:\n${sensitivity}\n`);
    if (finalCoverage) coverageRechecks++;
    return { text: JSON.stringify({ verdicts: items.map(m => ({ i: Number(m[1]),
      verdict: items.length === 5 && Number(m[1]) === 2 || finalCoverage && Number(m[1]) === 1 ? 'no' : 'yes',
    })) }) };
  };
  const result = await runChat(input('B4'), deps);
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /chưa giữ đủ ý gốc/);
  assert.ok(coverageRechecks > 0);
});

test('a number elsewhere in the passage cannot support a different selected claim', async () => {
  const result = await runChat(input('B2'), controlled(() => {
    const data = groundedLessonFixture(passage, quote);
    data.lesson.explain = [{ text: 'Độ đặc hiệu của phép kiểm tra là 90%.',
      evidence: [{ passage_id: passage.id, quote: 'Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh' }] }];
    data.lesson.example = { illustration: data.lesson.example[0], meaning: data.lesson.example[1] };
    return data;
  }));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /con số|số liệu/);
});

test('Unicode numerals cannot evade source-number checks in teaching explanations', async () => {
  for (const number of ['٩٠', '۹۰', '９０']) {
    const result = await runChat(input('B2'), controlled(() => {
      const data = groundedLessonFixture(passage, quote);
      data.lesson.explain = [{ text: `Độ đặc hiệu của phép kiểm tra là ${number}%.`,
        evidence: [{ passage_id: passage.id, quote: 'Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh' }] }];
      data.lesson.example = { illustration: data.lesson.example[0], meaning: data.lesson.example[1] };
      return data;
    }));
    assert.equal(result.answers[0].adapted, false, number);
  }
});

test('study and test strategies stay separate; stale or missing topics remain neutral', () => {
  const p = normalizeProfiles(SAMPLES.find(s => s.id === 'advanced').snapshot);
  assert.equal(teachingPolicy(p, 'learning', 'sang-loc').strategy, 'analysis');
  assert.equal(teachingPolicy(p, 'mock_exam', 'sang-loc').strategy, 'understanding');
  assert.equal(teachingPolicy(p, 'learning', 'missing-topic').strategy, 'neutral');
  p.learningProfile.topics[0].currentValidity = 'stale';
  assert.equal(teachingPolicy(p, 'learning', 'sang-loc').strategy, 'neutral');
  const conflict = normalizeProfiles(SAMPLES.find(s => s.id === 'conflict').snapshot);
  assert.equal(teachingPolicy(conflict, 'learning', 'sang-loc').strategy, 'evaluation');
  assert.deepEqual(teachingPolicy(conflict, 'learning', 'sang-loc').conflicts, ['B1']);
});

test('without an example B2 schema does not require the model to invent one', () => {
  assert.equal(foundationSchema([passage], { beginner: false, example: false }).properties.lesson.properties.example.maxItems, 0);
});

test('high-level teaching does not force an evaluation of a definition question', () => {
  const p = teachingPolicy(profile('B5'), 'learning', 'sang-loc');
  assert.equal(questionTask('Đánh giá nguy cơ là gì?'), 'concept');
  const contract = teachingContract(p, 'Độ nhạy là gì?');
  assert.deepEqual(contract.required, ['answer', 'explain']);
  assert.ok(!contract.allowed.includes('criterion'));
  assert.ok(!contract.allowed.includes('judgement'));
  assert.equal(questionTask('ĐÁNH GIÁ ƯU NHƯỢC ĐIỂM CỦA TEST'), 'evaluate');
  assert.equal(questionTask('Hãy tính độ nhạy theo ví dụ.'), 'apply');
  assert.equal(questionTask('Tại sao độ đặc hiệu quan trọng?'), 'explain');
});

test('an application answer must include a procedure and interpretation, not just a result', () => {
  const contract = teachingContract(teachingPolicy(profile('B3'), 'learning', 'sang-loc'), 'Hãy tính độ nhạy.');
  const answer = { section: 'answer', text: 'Độ nhạy của phép kiểm tra là kết quả nêu trong ví dụ.' };
  assert.equal(checkTeachingContract([answer], contract).passed, false);
  assert.equal(checkTeachingContract([answer,
    { section: 'procedure', text: 'Chia số người được phát hiện đúng cho tổng số người có bệnh.' },
    { section: 'interpretation', text: 'Kết quả mô tả phần người bệnh được phép kiểm tra phát hiện đúng.' },
  ], contract).passed, true);
});

test('an evaluation needs distinct criteria and a judgement; labels cannot replace reasoning', () => {
  const contract = teachingContract(teachingPolicy(profile('B5'), 'learning', 'sang-loc'), 'Đánh giá test trong sàng lọc.');
  const text = 'Độ nhạy phản ánh khả năng phát hiện đúng người bệnh.';
  const repeated = ['answer', 'criterion', 'judgement'].map(section => ({ section, text }));
  const checked = checkTeachingContract(repeated, contract);
  assert.equal(checked.passed, false); assert.match(checked.issues.join(' '), /lặp/);
  assert.equal(checkTeachingContract([{ section: 'answer', text },
    { section: 'criterion', text: 'Tiêu chí ở đây là khả năng hạn chế bỏ sót người bệnh.' },
    { section: 'judgement', text: 'Theo tiêu chí đó, phép kiểm tra có độ nhạy cao phù hợp cho sàng lọc ban đầu.' },
  ], contract).passed, true);
});

test('B2 cannot pass by copying the answer into its explanation', async () => {
  const result = await runChat(input('B2'), controlled(() => {
    const data = groundedLessonFixture(passage, quote);
    data.lesson.explain = structuredClone(data.lesson.answer);
    data.lesson.example = { illustration: data.lesson.example[0], meaning: data.lesson.example[1] };
    return data;
  }));
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /không chép lại/);
});

test('B4 without comparison is repaired once before being marked adapted', async () => {
  let attempts = 0;
  const result = await runChat(input('B4'), controlled(request => {
    assert.ok(request.schema.properties.sentences.required.includes('comparison'));
    if (++attempts === 1) return { sentences: [{ section: 'answer', text: quote, claims: [0], evidence: [] }] };
    assert.match(request.user, /Thiếu nội dung.*comparison/);
    return reasoningFixture(passage, quote);
  }));
  assert.equal(result.answers[0].adapted, true);
  assert.equal(result.answers[0].adaptationAttempts, 2);
  assert.equal(result.answers[0].pedagogy.kind, 'structure-only');
  assert.deepEqual(result.answers[0].sections.map(s => s.id), ['answer', 'comparison']);
});

test('B4 remains a checked base answer if the source checker removes its comparison', async () => {
  const deps = controlled(() => reasoningFixture(passage, quote)), complete = deps.complete;
  deps.complete = async request => {
    if (request.task !== 'check' || !request.user.includes('Độ nhạy xét người có bệnh')) return complete(request);
    return { text: JSON.stringify({ verdicts: [...request.user.matchAll(/^Claim (\d+):/gm)]
      .map(m => ({ i: Number(m[1]), verdict: Number(m[1]) === 1 ? 'no' : 'yes' })) }) };
  };
  const result = await runChat(input('B4'), deps);
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /comparison/);
  assert.equal(result.answers[0].text, result.base.text);
});

test('claim ids cannot hide a missing base fact in advanced answers', async () => {
  const sensitivity = 'Độ nhạy là khả năng của test phát hiện đúng người có bệnh.';
  const specificity = 'Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh.';
  const deps = controlled(() => ({ sentences: [
    { section: 'answer', text: sensitivity, claims: [0, 1], evidence: [] },
    { section: 'comparison', text: 'Nhóm được xét đối với độ nhạy là những người đang có bệnh.', claims: [], evidence: [{ passage_id: passage.id, quote }] },
  ] }));
  const complete = deps.complete;
  deps.complete = async request => {
    if (request.task === 'answer') return { text: JSON.stringify({ claims: [sensitivity, specificity].map(text => ({ text, passage_ids: [passage.id] })),
      evidence: [{ passage_id: passage.id, quote }] }) };
    if (request.task === 'check') {
      const items = request.user.split(/(?=^Claim \d+:)/m).filter(Boolean);
      return { text: JSON.stringify({ verdicts: items.map((item, i) => ({ i,
        verdict: item.startsWith(`Claim ${i}: ${specificity}`) && !item.split('Cited passages:')[1].includes('không có bệnh') ? 'no' : 'yes',
      })) }) };
    }
    return complete(request);
  };
  const result = await runChat(input('B4'), deps);
  assert.equal(result.answers[0].adapted, false);
  assert.match(result.answers[0].fallbackReason, /chưa giữ đủ ý gốc/);
});

test('policy standards returned to a caller do not mutate subsequent teaching decisions', () => {
  const p = profile('B5'), first = teachingPolicy(p, 'learning', 'sang-loc');
  first.standard.sequence.length = 0;
  assert.ok(teachingPolicy(p, 'learning', 'sang-loc').standard.sequence.length > 0);
});

test('a sourced B3 procedure is delivered with interpretation without an extra checker call', async () => {
  let checks = 0;
  const deps = controlled(() => ({ sentences: [
    { section: 'answer', text: quote, claims: [0], evidence: [] },
    { section: 'procedure', text: 'Trong ví dụ giả định, lấy 180 người được phát hiện chia cho 200 người có bệnh.',
      claims: [], evidence: [{ passage_id: passage.id, quote: 'trong 200 người có bệnh, test dương tính ở 180 người' }] },
    { section: 'interpretation', text: 'Độ nhạy 90% cho biết tỷ lệ người có bệnh được phép kiểm tra phát hiện đúng trong ví dụ.',
      claims: [], evidence: [{ passage_id: passage.id, quote: 'độ nhạy là 180 ÷ 200 = 90%' }] },
  ] }));
  const complete = deps.complete;
  deps.complete = async request => { if (request.task === 'check') checks++; return complete(request); };
  const result = await runChat(input('B3', { question: 'Hãy tính độ nhạy theo ví dụ trong tài liệu.' }), deps);
  assert.equal(result.answers[0].adapted, true);
  assert.deepEqual(result.answers[0].sections.map(s => s.id), ['answer', 'procedure', 'interpretation']);
  assert.equal(checks, 2, 'Source checking and reverse fact coverage share the existing adaptation check');
});

test('a sourced B5 evaluation keeps criteria and judgement as separate grounded parts', async () => {
  const result = await runChat(input('B5', { question: 'Đánh giá độ nhạy cao trong sàng lọc ban đầu.' }), controlled(() => ({ sentences: [
    { section: 'answer', text: quote, claims: [0], evidence: [] },
    { section: 'criterion', text: 'Tiêu chí được xét ở đây là khả năng phát hiện đúng người có bệnh.', claims: [],
      evidence: [{ passage_id: passage.id, quote: 'Độ nhạy là khả năng của test phát hiện đúng người có bệnh' }] },
    { section: 'judgement', text: 'Theo tiêu chí đó, phép kiểm tra có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu.', claims: [],
      evidence: [{ passage_id: passage.id, quote: 'Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu' }] },
  ] })));
  assert.equal(result.answers[0].adapted, true);
  assert.deepEqual(result.answers[0].sections.map(s => s.id), ['answer', 'criterion', 'judgement']);
  assert.equal(result.answers[0].pedagogy.kind, 'structure-only');
});
