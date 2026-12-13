import { fold, corpusScope } from './corpus.mjs';
import { profileTopics } from './profiles.mjs';

// Deliberately conservative: generic words (test, tỷ lệ, dương tính...) are not
// topic signals. Add reviewed terminology here when extending the seed corpus.
export const TOPIC_RULES = [
  { id: 'sang-loc', label: 'Sàng lọc', scope: 'screening', terms: ['sàng lọc', 'độ nhạy', 'độ đặc hiệu', 'âm tính giả', 'dương tính giả', 'giá trị dự đoán dương', 'giá trị dự đoán âm', 'bỏ sót người bệnh', 'sensitivity', 'specificity', 'screening', 'false positive', 'false negative', 'positive predictive value', 'negative predictive value', 'PPV', 'NPV'], abbreviations: ['Se', 'Sp'] },
  { id: 'dich-te', label: 'Dịch tễ học', scope: 'epidemiology', terms: ['dịch tễ', 'hiện mắc', 'mới mắc', 'cắt ngang', 'thuần tập', 'bệnh chứng', 'nguy cơ tương đối', 'tỷ số chênh', 'epidemiology', 'incidence', 'prevalence', 'cohort', 'case control', 'odds ratio'] },
  { id: 'tiem-chung', label: 'Tiêm chủng', scope: 'vaccination', terms: ['tiêm chủng', 'vắc xin', 'vắcxin', 'vacxin', 'vaccine', 'lịch tiêm', 'tiêm phòng', 'miễn dịch cộng đồng', 'mũi sơ sinh', 'tiêm nhắc'] },
  { id: 'sot-xuat-huyet', label: 'Sốt xuất huyết', scope: 'dengue', terms: ['sốt xuất huyết', 'dengue'] },
  { id: 'ngo-doc', label: 'Ngộ độc', scope: 'poisoning', terms: ['ngộ độc', 'chất độc', 'độc chất', 'poisoning', 'toxicology'] },
  { id: 'tang-huyet-ap', label: 'Tăng huyết áp', scope: 'hypertension', terms: ['tăng huyết áp', 'cao huyết áp', 'hypertension'] },
  { id: 'dai-thao-duong', label: 'Đái tháo đường', scope: 'diabetes', terms: ['đái tháo đường', 'tiểu đường', 'diabetes', 'HbA1c'] },
  { id: 'moi-truong', label: 'Sức khỏe môi trường', scope: 'environment', terms: ['sức khỏe môi trường', 'môi trường', 'vệ sinh môi trường', 'ô nhiễm không khí', 'ô nhiễm nước', 'ô nhiễm nguồn nước', 'xử lý nước thải', 'chất thải y tế', 'environmental health'] },
];

const normalized = value => fold(value).replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' ');
const contains = (text, term) => ` ${text} `.includes(` ${normalized(term)} `);
const scopeOf = topic => corpusScope(topic.id) ?? corpusScope('', topic.label);
const importedTopics = profiles => profileTopics(profiles);

// A recognized scope must resolve to the actual profile ID, not a similarly
// named fabricated topic whose Bloom evidence is absent.
function choicesFor(rule, profiles) {
  const mapped = importedTopics(profiles).filter(topic => scopeOf(topic) === rule.scope);
  return (mapped.length ? mapped : [rule]).map(topic => ({ id: topic.id, label: topic.label, scope: rule.scope }));
}

export function routingTopics(profiles = null) {
  const topics = TOPIC_RULES.flatMap(rule => choicesFor(rule, profiles));
  for (const topic of importedTopics(profiles)) if (!topics.some(t => t.id === topic.id)) topics.push(topic);
  return topics;
}

export function keywordMatches(question) {
  const text = normalized(question);
  return TOPIC_RULES.map(rule => ({ ...rule, matchedTerms: [
    ...rule.terms.filter(term => contains(text, term)),
    // Case-sensitive: Vietnamese “sẽ”/unaccented “se” must not mean sensitivity.
    ...(rule.abbreviations ?? []).filter(term => new RegExp(`(?<![\\p{L}\\p{N}])${term}(?![\\p{L}\\p{N}])`, 'u').test(question)),
  ] })).filter(rule => rule.matchedTerms.length);
}

function isFollowup(question) {
  const text = normalized(question);
  return /^(giai thich them|noi ro hon|chi tiet hon|ngan gon hon|tai sao|vi sao|cho vi du|minh hoa)( (duoc khong|giup toi|nhe))?$/.test(text)
    || /^(giai thich|noi ro|vi sao|tai sao|vay|the|con)\b.*\b(dieu nay|dieu do|chi so nay|chi so do|khai niem nay|khai niem do|vi du nay|vi du do|ket qua nay|ket qua do|y thu nhat|y thu hai)\b/.test(text);
}

function previousTopic(history, profiles) {
  const options = routingTopics(profiles);
  for (const message of [...history].reverse().filter(m => m.role === 'user')) {
    const tagged = options.find(t => t.id === message.topicId);
    if (tagged) return tagged;
    const matches = keywordMatches(message.text);
    if (matches.length === 1) {
      const choices = choicesFor(matches[0], profiles);
      return choices.length === 1 ? choices[0] : null;
    }
    if (!isFollowup(message.text)) return null;
  }
  return null;
}

export function routeTopic(body) {
  const history = body.history ?? [], previous = previousTopic(history, body.profiles);
  const followup = isFollowup(body.question), matches = keywordMatches(body.question);
  const common = { version: 'keyword-topics-v1', matchedTerms: matches.flatMap(m => m.matchedTerms) };
  const resolved = (topic, method, effectiveHistory) => ({ ...common, state: 'resolved', method,
    topicId: topic.id, topicLabel: topic.label, candidates: [],
    expandFollowup: followup && effectiveHistory.length > 0, history: effectiveHistory });
  if (body.topicId !== 'auto') {
    const topic = routingTopics(body.profiles).find(t => t.id === body.topicId);
    // Keep explicitly supplied manual labels for existing custom scopes.
    return resolved({ id: body.topicId, label: body.topicLabel ?? topic?.label ?? body.topicId }, 'manual',
      previous && previous.id !== body.topicId ? [] : history);
  }
  if (matches.length === 1) {
    const choices = choicesFor(matches[0], body.profiles);
    if (choices.length === 1) return resolved(choices[0], 'keywords', previous?.id === choices[0].id ? history : []);
  }
  if (!matches.length && followup && previous) return resolved(previous, 'followup', history);
  const candidates = matches.length ? matches.flatMap(rule => choicesFor(rule, body.profiles)) : routingTopics(body.profiles);
  return { ...common, state: 'needs_clarification', method: matches.length ? 'ambiguous' : 'unmatched',
    message: matches.length ? 'Câu hỏi khớp nhiều chủ đề hoặc nhiều mục trong hồ sơ. Hãy chọn chủ đề muốn dùng để trả lời.'
      : 'Chưa nhận diện được chủ đề từ câu hỏi. Hãy bổ sung thuật ngữ hoặc chọn chủ đề bên dưới.',
    candidates, history: [], expandFollowup: false };
}
