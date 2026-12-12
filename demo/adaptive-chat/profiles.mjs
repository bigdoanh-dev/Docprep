import { selectTeachingProfile } from './profile-selection.mjs';

const KEYS = { learning: 'learningProfile', mock_exam: 'mockExamProfile' };
export const LABELS = ['Nhớ', 'Hiểu', 'Vận dụng', 'Phân tích', 'Đánh giá'];
export const BLOOM_CHOICES = LABELS.map((label, index) => ({ id: `B${index + 1}`, label: `B${index + 1} — ${label}` }));

// Bloom describes cognitive processes in a topic, not intelligence or reading ability.
// These are local teaching rules, not a validated learner-outcome rubric.
export const TEACHING_STANDARDS = {
  neutral: {
    goal: 'Trả lời đúng yêu cầu khi chưa có mức năng lực đủ căn cứ.',
    sequence: ['Nêu đáp án trực tiếp.', 'Giải nghĩa thuật ngữ thiết yếu và lý do cần để hiểu đáp án.'],
    avoid: ['Không suy thiếu dữ liệu thành năng lực thấp.', 'Không mặc định người học đã thành thạo nội dung khác.'],
    success: ['Câu trả lời rõ ràng, đúng phạm vi và có nguồn.'],
  },
  foundation: {
    goal: 'Giúp nhận biết đúng khái niệm, đối tượng và ý nghĩa của thông tin được hỏi.',
    sequence: [
      'Nêu ý chính bằng lời thông thường, giữ tên thuật ngữ cần học.',
      'Tách từng khái niệm: đang xét ai/cái gì, đặc điểm nào, đặc điểm đó có nghĩa gì. Giải nghĩa ngay từ mới hoặc chữ viết tắt.',
      'Nếu có ví dụ nguồn phù hợp: nói số liệu đại diện cho ai/cái gì, vì sao dùng phép tính đó, rồi đọc kết quả trong đúng nhóm và thời điểm của ví dụ.',
      'Chốt một ý giúp nhớ hoặc tránh nhầm.',
    ],
    avoid: ['Không chép định nghĩa và công thức thay cho giải thích.', 'Không đưa nhiều thuật ngữ mới trong cùng một câu.', 'Không gọi người học là yếu/kém hoặc cắt bỏ phần đáp án vì họ ở B1.'],
    success: ['Người đọc được hướng dẫn hiểu từng thuật ngữ cần dùng.', 'Ví dụ có giải thích dữ kiện và ý nghĩa, không chỉ có phép tính.'],
  },
  understanding: {
    goal: 'Giúp diễn giải ý nghĩa, phân biệt các khái niệm và giải thích lý do được nguồn hỗ trợ.',
    sequence: [
      'Nêu ý trả lời trực tiếp; sau đó diễn giải bản chất bằng lời khác với định nghĩa.',
      'Giải thích vì sao hoặc có nghĩa gì; với câu so sánh, nêu điểm khác nhau và ý nghĩa của khác biệt trên cùng một tiêu chí.',
      'Dùng một minh họa nguồn ngắn khi giúp hiểu ý đang hỏi; nêu điều minh họa làm sáng tỏ.',
      'Chốt quan hệ hoặc ranh giới giữa các khái niệm để tránh nhầm.',
    ],
    avoid: ['Không chỉ đặt hai định nghĩa cạnh nhau hoặc lặp lại đáp án dưới tiêu đề giải thích.', 'Không giảng lại mọi dữ kiện như B1.', 'Không biến liên quan thành nhân quả.'],
    success: ['Có ít nhất một ý diễn giải ý nghĩa hoặc lý do khác với câu định nghĩa.', 'Nếu so sánh, khác biệt được giải thích chứ không chỉ liệt kê.'],
  },
  application: {
    goal: 'Giúp sử dụng đúng kiến thức hoặc quy trình trong yêu cầu đang hỏi.',
    sequence: [
      'Trả lời trực tiếp và xác định việc cần làm.',
      'Nếu câu hỏi cần áp dụng: nêu dữ kiện/điều kiện, chọn cách làm và giải thích vì sao phù hợp theo nguồn.',
      'Trình bày các bước có thứ tự; gắn mỗi bước với dữ kiện hoặc điều kiện tương ứng.',
      'Diễn giải kết quả, đơn vị, nhóm/thời điểm và cách kiểm tra hoặc lỗi áp dụng nếu nguồn nêu.',
    ],
    avoid: ['Không chỉ đưa công thức hoặc kết quả cuối.', 'Không tự tạo số liệu, ca bệnh, bài tập hoặc quy trình chưa có trong nguồn.', 'Không bắt người học giải câu mới để được nhận câu trả lời.'],
    success: ['Khi cần áp dụng, có cách làm và diễn giải kết quả.', 'Điều kiện áp dụng và đơn vị không bị bỏ qua khi ảnh hưởng đến kết quả.'],
  },
  analysis: {
    goal: 'Giúp phân tách thông tin và giải thích quan hệ giữa các thành phần trong đúng bối cảnh.',
    sequence: [
      'Nêu kết luận trả lời câu hỏi trước khi phân tích.',
      'Xác định thành phần hoặc tiêu chí liên quan; khi so sánh phải dùng cùng tiêu chí cho các đối tượng.',
      'Giải thích quan hệ hoặc ý nghĩa của khác biệt, gắn từng nhận định với căn cứ.',
      'Nêu giả định, điều kiện hoặc giới hạn suy luận khi nguồn có và chúng ảnh hưởng cách hiểu.',
    ],
    avoid: ['Không coi liệt kê nhiều định nghĩa là phân tích.', 'Không suy cơ chế hoặc nhân quả khi nguồn chỉ mô tả liên quan.', 'Không coi nâng cao đồng nghĩa với viết ngắn hoặc dùng thuật ngữ khó.'],
    success: ['Câu so sánh có đối chiếu cùng cơ sở; câu hỏi vì sao có quan hệ được giải thích.', 'Kết luận không vượt điều kiện và phạm vi bằng chứng.'],
  },
  evaluation: {
    goal: 'Giúp đưa ra hoặc xem xét một phán đoán dựa trên tiêu chí và bằng chứng rõ ràng.',
    sequence: [
      'Với câu hỏi cần đánh giá/lựa chọn, nêu kết luận có điều kiện và đối tượng/phạm vi đánh giá.',
      'Nêu tiêu chí được nguồn hỗ trợ, rồi nối từng tiêu chí với bằng chứng phù hợp.',
      'Xem xét ưu điểm, hạn chế, đánh đổi hoặc nhận định đối lập khi nguồn thực sự cung cấp.',
      'Giải thích vì sao kết luận phù hợp và trong điều kiện nào cần thay đổi; thiếu tiêu chí hoặc dữ kiện thì nói rõ chưa thể xếp hạng/kết luận.',
    ],
    avoid: ['Không tự tạo tiêu chí, thang điểm, ngưỡng hoặc khuyến cáo.', 'Không tuyên bố phương án tốt nhất cho mọi trường hợp.', 'Không chỉ đưa phán quyết hoặc dừng ở một danh sách ưu nhược điểm chưa gắn tiêu chí.'],
    success: ['Khi cần đánh giá, có tiêu chí và phán đoán gắn với bằng chứng.', 'Mức khẳng định tương xứng với giới hạn của nguồn.'],
  },
};
const text = (value, max = 160) => typeof value === 'string' ? value.slice(0, max) : '';
const level = value => /^B[1-5]$/.test(value ?? '') ? value : null;
const count = value => Number.isInteger(value) && value >= 0 ? value : 0;
const rate = value => Number.isFinite(value) && value >= 0 && value <= 1 ? value : null;
const object = value => value && typeof value === 'object' && !Array.isArray(value);

export function normalizeProfiles(raw) {
  if (!object(raw)) throw new Error('Hồ sơ phải là một object JSON.');
  const source = raw.profiles ?? raw;
  if (!object(source)) throw new Error('Khối profiles không hợp lệ.');
  const normalized = { schemaVersion: 'demo-profile-view-v1' };
  let total = 0;
  for (const [kind, key] of Object.entries(KEYS)) {
    const profile = source[key] ?? (source.profileKind === kind ? source : null);
    if (!profile) continue;
    if (!object(profile) || !Array.isArray(profile.topics) || profile.topics.length > 100) {
      throw new Error(`${key} cần danh sách topics, tối đa 100 chủ đề.`);
    }
    const ids = new Set();
    normalized[key] = {
      profileKind: kind, asOf: text(profile.asOf), profileVersion: text(profile.profileVersion),
      topics: profile.topics.map(topic => {
        if (!object(topic) || !text(topic.topicId) || topic.topicId.length > 160 || ids.has(topic.topicId)) {
          throw new Error('Mỗi chủ đề cần topicId hợp lệ và không trùng.');
        }
        ids.add(topic.topicId);
        const estimate = object(topic.bloomEstimate) ? topic.bloomEstimate : topic;
        if (estimate.estimatedBloomLevel != null && !level(estimate.estimatedBloomLevel)) {
          throw new Error('Demo chỉ nhận Bloom B1–B5. Không tự quy đổi B6 hoặc dải Bloom cũ.');
        }
        const rawLevels = topic.bloomEvidence?.levels ?? estimate.levels ?? [];
        if (!Array.isArray(rawLevels)) throw new Error('Chi tiết Bloom phải là một danh sách.');
        const levels = LABELS.map((label, index) => {
          const code = `B${index + 1}`;
          const found = rawLevels.find(item => item?.bloomLevel === code || item?.level === code) ?? {};
          return { level: code, label, n: count(found.independentTaskCount ?? found.n), correct: count(found.correctCount ?? found.correct),
            k: count(found.measurementRunCount ?? found.k), rate: rate(found.observedRate ?? found.rate), status: text(found.status, 60) };
        });
        total++;
        return {
          topicId: topic.topicId, topicLabel: text(topic.topicLabel) || topic.topicId,
          estimatedBloomLevel: level(estimate.estimatedBloomLevel), status: text(estimate.status, 80),
          confidence: text(typeof estimate.confidence === 'string' ? estimate.confidence : estimate.confidence?.level, 60) || 'not_established',
          currentValidity: text(estimate.currentValidity, 80),
          conflicts: Array.isArray(estimate.conflicts) ? estimate.conflicts.map(c => level(typeof c === 'string' ? c : c?.level)).filter(Boolean) : [],
          levels,
        };
      }),
    };
  }
  if (!total) throw new Error('Không thấy hồ sơ có chủ đề. Hãy nạp profiles.json hoặc kết quả đánh giá có khối profiles; không nạp JSON ngân hàng/bài làm.');
  return normalized;
}

export function profileTopics(profiles) {
  const topics = new Map();
  for (const key of Object.values(KEYS)) for (const topic of profiles?.[key]?.topics ?? []) topics.set(topic.topicId, topic.topicLabel);
  return [...topics].map(([id, label]) => ({ id, label }));
}

export function bloomComparisonProfile(bloom, kind, topicId, topicLabel = topicId) {
  if (!BLOOM_CHOICES.some(choice => choice.id === bloom)) throw new Error('Chọn mức Bloom B1–B5.');
  // A selected teaching level is a simulation, without fabricated assessment evidence.
  const profiles = normalizeProfiles({ profileKind: kind, profileVersion: 'manual-bloom-comparison-v1',
    topics: [{ topicId, topicLabel, bloomEstimate: { estimatedBloomLevel: bloom, status: 'estimated_demo' } }] });
  return { ...profiles, comparisonBloom: bloom };
}

export function teachingPolicy(profiles, kind, topicId, preference = 'auto') {
  const profileSelection = selectTeachingProfile(profiles, kind, topicId);
  kind = profileSelection.profileKind;
  if (!['auto', 'basic', 'concise', 'detailed'].includes(preference)) throw new Error('Cách giải thích không hợp lệ.');
  const profile = profiles?.[KEYS[kind]];
  const topic = profile?.topics.find(item => item.topicId === topicId);
  let depth = 'neutral', reason = 'Chưa nạp hồ sơ phù hợp; giải thích rõ ràng theo câu hỏi.', bloom = null;
  if (topic) {
    if (['needs_reassessment', 'stale', 'pending'].includes(topic.currentValidity)) {
      reason = 'Hồ sơ cần kiểm tra lại; không dùng mức lịch sử để gán năng lực hiện tại.';
    } else if (topic.estimatedBloomLevel && topic.status === 'estimated_demo') {
      bloom = topic.estimatedBloomLevel;
      depth = Number(bloom[1]) <= 2 ? 'foundation' : bloom === 'B3' ? 'application' : 'advanced';
      reason = `Dùng ${bloom} của đúng chủ đề trong hồ sơ ${kind === 'learning' ? 'Ôn tập' : 'Test'} tại mốc snapshot.`;
    } else if (topic.levels.some(l => ['B1', 'B2'].includes(l.level) && l.n >= 5 && l.k >= 2 && l.rate !== null && l.rate < 0.8)) {
      depth = 'foundation'; reason = 'Có bằng chứng phần nền tảng chưa đáp ứng; hỗ trợ đúng phần này.';
    } else reason = 'Chủ đề chưa có mức đủ căn cứ; không coi thiếu mẫu là năng lực thấp.';
  } else if (profiles) reason = 'Hồ sơ được chọn chưa có chủ đề này; không lấy kết quả chủ đề hoặc hồ sơ khác thay vào.';
  if (profileSelection.requestedKind === 'lower') reason = profileSelection.reason;
  if (preference === 'basic') depth = 'foundation';
  const manualSelection = !!profiles?.comparisonBloom;
  if (manualSelection) reason = `Bạn chọn trực tiếp mức ${bloom} để so sánh cách giảng; đây là mô phỏng, không phải kết quả đánh giá năng lực.`;
  // Keep the coarse depth for existing consumers; select teaching moves separately.
  const strategy = preference === 'basic' ? 'foundation'
    : bloom ? ({ B1: 'foundation', B2: 'understanding', B3: 'application', B4: 'analysis', B5: 'evaluation' })[bloom]
      : depth === 'foundation' ? 'foundation' : 'neutral';
  const standard = structuredClone(TEACHING_STANDARDS[strategy]);
  let instruction = `MỤC TIÊU: ${standard.goal}\nCÁCH TRIỂN KHAI:\n${standard.sequence.map(s => `- ${s}`).join('\n')}\nTRÁNH:\n${standard.avoid.map(s => `- ${s}`).join('\n')}\nTỰ ĐỐI CHIẾU NỘI DUNG:\n${standard.success.map(s => `- ${s}`).join('\n')}`;
  instruction += '\nQUY TẮC CHUNG: Mức hồ sơ chỉ điều chỉnh cách giảng, không thay mục tiêu hoặc cắt bớt nội dung câu hỏi. Câu định nghĩa vẫn trả lời định nghĩa; không ép thành bài áp dụng hay đánh giá. Người ở B1 vẫn được trả lời đủ câu hỏi phức tạp với các bước hỗ trợ. B4/B5 vẫn được giải nghĩa thuật ngữ khi cần. Mỗi ý tập trung một việc, giải thích chữ viết tắt lần đầu, giữ đúng đối tượng, đơn vị, thời điểm và điều kiện. Chỉ dùng nguồn, giữ mọi ý gốc và số liệu; không tự thêm ví dụ, ngưỡng, tiêu chí, quan hệ nhân quả hoặc lời khuyên. Mức Bloom không chứng minh mọi kiến thức nền đều vững và không suy ra trí thông minh, tốc độ đọc hay sở thích của người học. Thiếu căn cứ phải nêu giới hạn; không tự nâng/hạ hoặc sửa hồ sơ qua câu chat.';
  if (topic?.conflicts.length) instruction += ` Có mâu thuẫn ở ${topic.conflicts.join(', ')}: giữ độ sâu cần thiết nhưng nhắc đúng nền tảng liên quan, không hạ toàn bộ câu trả lời xuống nhập môn.`;
  if (preference === 'concise') instruction += ' Người học yêu cầu ngắn gọn: gộp câu và giảm giải thích phụ, vẫn giữ mọi ý đã xác minh và con số.';
  if (preference === 'detailed') instruction += ' Người học yêu cầu chi tiết: giải thích từng ý và điều kiện từ tài liệu; không tự tạo ví dụ hoặc số liệu.';
  const budgets = { neutral: 1, foundation: 7, understanding: 4, application: 3, analysis: 3, evaluation: 4 };
  const additions = strategy === 'foundation' ? 7
    : strategy === 'neutral' ? preference === 'detailed' ? 3 : 1
      : preference === 'concise' ? 1
        : preference === 'detailed' ? Math.min(7, budgets[strategy] + 1) : budgets[strategy];
  return { version: 'imported-profile-teaching-v5', depth, strategy, standard, bloom, profileKind: kind, topicId,
    profileSelection,
    confidence: topic?.confidence ?? 'not_established', snapshotAsOf: profile?.asOf ?? null,
    profileVersion: profile?.profileVersion ?? null, conflicts: topic?.conflicts ?? [], preference, reason, instruction,
    additions,
    selectionSource: manualSelection ? 'manual_bloom' : 'profile', importedUnverified: !!profiles && !manualSelection };
}

function sampleTopic(id, label, bloom, conflict = false) {
  const reached = bloom ? Number(bloom[1]) : 0;
  return { topicId: id, topicLabel: label,
    bloomEstimate: { estimatedBloomLevel: bloom, status: bloom ? 'estimated_demo' : 'insufficient_evidence',
      currentValidity: bloom ? 'recent_evidence' : 'not_established',
      confidence: { level: bloom ? 'limited' : 'not_established' }, conflicts: conflict ? [{ level: 'B1' }] : [] },
    bloomEvidence: { levels: LABELS.map((name, i) => {
      const n = bloom ? 10 : i === 0 ? 1 : 0;
      const correct = bloom ? conflict && i === 0 ? 3 : i < reached ? 9 : 4 : n;
      return { bloomLevel: `B${i + 1}`, label: name, independentTaskCount: n, correctCount: correct,
        measurementRunCount: bloom ? 2 : n, observedRate: n ? correct / n : null };
    }) } };
}

const SAMPLE_TOPICS = [['sang-loc', 'Sàng lọc'], ['dich-te', 'Dịch tễ học'], ['tiem-chung', 'Tiêm chủng']];
const SAMPLE_CASES = [
  { id: 'foundation', label: 'Nền tảng B1', learning: ['B1', 'B1', 'B1'], exam: ['B1', 'B1', 'B1'],
    description: 'Ôn B1 / Test B1. Thử giải thích khái niệm và thuật ngữ theo từng bước.' },
  { id: 'advanced', label: 'Phân tích B4', learning: ['B4', 'B4', 'B4'], exam: ['B2', 'B2', 'B2'],
    description: 'Ôn B4 / Test B2. Đổi hồ sơ sử dụng để thử hai cách giảng; chưa dùng chênh lệch để suy ra năng lực.' },
  { id: 'conflict', label: 'B5 có mâu thuẫn B1', learning: ['B5', 'B5', 'B5'], exam: ['B2', 'B2', 'B2'], conflict: true,
    description: 'Ôn B5 có bằng chứng mâu thuẫn ở B1. Giữ chiều sâu, bổ sung nền tảng liên quan.' },
  { id: 'application', label: 'Vận dụng B3', learning: ['B3', 'B3', 'B3'], exam: ['B3', 'B3', 'B3'],
    description: 'Ôn B3 / Test B3. Thử cách áp dụng, điều kiện và các điểm dễ nhầm.' },
  { id: 'mixed', label: 'Năng lực khác nhau theo chủ đề', learning: ['B4', 'B1', 'B3'], exam: ['B2', 'B1', null],
    description: 'Ôn: Sàng lọc B4, Dịch tễ B1, Tiêm chủng B3. Test: B2, B1, chưa đủ căn cứ. Không lấy mức của chủ đề khác thay thế.' },
  { id: 'insufficient', label: 'Chưa đủ bằng chứng', learning: [null, null, null], exam: [null, null, null],
    description: 'Mỗi chủ đề chỉ có một mẫu B1. Trả lời trung tính, không gán thiếu dữ liệu thành năng lực thấp.' },
];

// Synthetic assessment outputs for teaching-policy tests, not results computed from learner events.
export const SAMPLES = SAMPLE_CASES.map(({ id, label, description, learning, exam, conflict = false }) => {
  const makeProfile = (kind, levels) => ({ profileKind: kind, asOf: '2026-12-10T00:00:00+07:00',
    profileVersion: `mock-${id}-${kind}-v2`,
    topics: SAMPLE_TOPICS.map(([code, name], i) => sampleTopic(code, name, levels[i], kind === 'learning' && conflict)) });
  const snapshot = { schemaVersion: '3.0', learnerId: `synthetic-${id}`,
    mockData: { synthetic: true, scenario: id, description, purpose: 'Kiểm thử cách giảng; không phải kết quả đánh giá người học thật.' },
    learningProfile: makeProfile('learning', learning), mockExamProfile: makeProfile('mock_exam', exam) };
  return { id, label, description, snapshot };
});
