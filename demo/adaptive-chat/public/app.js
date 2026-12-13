import { selectTeachingProfile } from '/profile-selection.mjs';

const $ = id => document.getElementById(id);
const node = (tag, className = '', text = '') => { const el = document.createElement(tag); el.className = className; el.textContent = text; return el; };
let samples = [], rawProfiles = null, profiles = null, mode = 'chat', busy = false, controller = null, history = [];
let elapsedTimer = null;
let resolvedTopic = null;
let availableTopics = [{ id: 'sang-loc', label: 'Sàng lọc' }, { id: 'dich-te', label: 'Dịch tễ học' }, { id: 'tiem-chung', label: 'Tiêm chủng' }];
const kinds = { learning: 'learningProfile', mock_exam: 'mockExamProfile' };
const bloomNames = ['Nhớ', 'Hiểu', 'Vận dụng', 'Phân tích', 'Đánh giá'];
const confidenceNames = { limited: 'Bằng chứng còn hạn chế', moderate: 'Bằng chứng tương đối đầy đủ', not_established: 'Chưa có mức tổng kết' };

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? 'Không xử lý được yêu cầu.');
  return data;
}

function saveJson(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function resetConversation() {
  history = []; resolvedTopic = null;
  $('conversation').querySelectorAll(':scope > :not(#welcome)').forEach(el => el.remove());
  $('welcome').hidden = false;
  renderProfile();
}

function renderScope() {
  const chosen = $('topic').value;
  const topics = [{ id: 'auto', label: 'Tự nhận diện bằng từ khóa' }, ...availableTopics];
  $('topic').replaceChildren(...topics.map(topic => { const option = node('option', '', topic.label); option.value = topic.id; return option; }));
  if (topics.some(topic => topic.id === chosen)) $('topic').value = chosen;
  renderProfile();
}

function renderProfile() {
  const topicId = $('topic').value === 'auto' ? resolvedTopic?.topicId : $('topic').value;
  $('topic-status').textContent = $('topic').value !== 'auto' ? 'Đang dùng chủ đề bạn chọn thủ công.'
    : resolvedTopic?.state === 'resolved' ? `Chủ đề: ${resolvedTopic.topicLabel}. ${resolvedTopic.method === 'followup' ? 'Theo câu hỏi nối tiếp.' : `Khớp: ${resolvedTopic.matchedTerms.join(', ')}.`}`
      : resolvedTopic?.message ?? 'Nhập câu hỏi để nhận diện chủ đề rồi chọn hồ sơ năng lực tương ứng.';
  const selection = selectTeachingProfile(profiles, $('profile-kind').value, topicId);
  const kind = selection.profileKind;
  const cards = node('div', 'profile-cards');
  for (const [profileKind, key] of Object.entries(kinds)) {
    const topic = profiles?.[key]?.topics.find(t => t.topicId === topicId);
    const card = node('div', 'profile-card' + (profileKind === kind ? ' selected' : ''));
    card.append(node('small', '', profileKind === 'learning' ? 'HỒ SƠ ÔN TẬP' : 'HỒ SƠ TEST'));
    const stale = ['needs_reassessment', 'stale', 'pending'].includes(topic?.currentValidity);
    card.append(node('strong', '', stale ? '—' : topic?.estimatedBloomLevel ?? '—'));
    card.append(node('span', '', stale ? 'Cần kiểm tra lại' : topic?.estimatedBloomLevel ? bloomNames[Number(topic.estimatedBloomLevel[1]) - 1] : 'Chưa đủ căn cứ'));
    card.append(node('span', '', topic ? confidenceNames[topic.confidence] ?? 'Theo hồ sơ được nạp' : 'Chưa có dữ liệu'));
    cards.append(card);
  }
  const profile = profiles?.[kinds[kind]], topic = profile?.topics.find(t => t.topicId === topicId);
  const snapshot = profile?.asOf ? new Date(profile.asOf) : null;
  $('profile-summary').replaceChildren(cards, node('div', 'snapshot-note', snapshot && Number.isFinite(snapshot.getTime()) ? `Mốc snapshot: ${snapshot.toLocaleString('vi-VN')}. Dùng để mô phỏng tại mốc này.` : 'Chưa có snapshot ở hồ sơ được chọn.'));
  if (selection.reason) $('profile-summary').append(node('p', 'snapshot-note', selection.reason));
  if (topic?.conflicts.length) $('profile-summary').append(node('p', 'conflict-note', `Cần xác minh nền tảng: ${topic.conflicts.join(', ')}. Giữ riêng bằng chứng mức cao.`));
  const table = node('table');
  const caption = node('caption', 'sr-only', 'Số mẫu và lượt tại từng mức Bloom'); table.append(caption);
  const head = node('thead'), row = node('tr'); ['Mức', 'Đúng / N', 'Lượt', 'Tỷ lệ'].forEach(s => row.append(node('th', '', s))); head.append(row); table.append(head);
  const body = node('tbody');
  for (let i = 0; i < 5; i++) {
    const l = topic?.levels[i], tr = node('tr');
    [`B${i + 1}`, l ? `${l.correct} / ${l.n}` : '—', l ? String(l.k) : '—', l?.rate != null ? `${Math.round(l.rate * 100)}%` : '—'].forEach(s => tr.append(node('td', '', s)));
    body.append(tr);
  }
  table.append(body); $('profile-evidence').replaceChildren(table);
  renderStarters();
}

function renderStarters() {
  const topic = $('topic').value === 'auto' ? resolvedTopic?.topicId ?? 'auto' : $('topic').value;
  const prompts = topic === 'auto' ? ['Độ nhạy và độ đặc hiệu khác nhau thế nào?', 'Phân biệt tỷ lệ hiện mắc và tỷ lệ mới mắc', 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?']
    : /sang.loc/.test(topic) ? ['Độ nhạy và độ đặc hiệu khác nhau thế nào?', 'Tỷ lệ hiện mắc ảnh hưởng giá trị dự đoán dương như thế nào?']
    : /tiem.chung/.test(topic) ? ['Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?', 'Mục tiêu của chương trình tiêm chủng mở rộng là gì?']
      : ['Phân biệt tỷ lệ hiện mắc và tỷ lệ mới mắc', 'Nghiên cứu cắt ngang và thuần tập khác nhau thế nào?'];
  $('starters').replaceChildren(...prompts.map(prompt => {
    const button = node('button', 'starter', `${prompt} ↗`); button.type = 'button';
    button.addEventListener('click', () => { $('question').value = prompt; $('question').focus(); }); return button;
  }));
}

async function loadProfile(raw, label) {
  const data = await api('/api/profile', raw);
  rawProfiles = raw; profiles = data.profiles; availableTopics = data.topics;
  $('sample-description').textContent = raw.mockData?.synthetic === true ? raw.mockData.description : '';
  $('upload-status').className = 'file-status';
  $('upload-status').textContent = `Đã nạp: ${label}. Hồ sơ dùng thử, chưa xác minh nguồn.`;
  $('download-profile').disabled = false;
  renderScope(); resetConversation();
}

async function loadFile(file) {
  if (!file || busy) return;
  try {
    if (file.size > 4 * 1024 * 1024) throw new Error('File vượt giới hạn 4 MB.');
    let value; try { value = JSON.parse(await file.text()); } catch { throw new Error('File JSON không hợp lệ.'); }
    await loadProfile(value, file.name); $('sample-select').value = '';
  } catch (error) { $('upload-status').className = 'file-status error'; $('upload-status').textContent = error.message; }
  $('profile-file').value = '';
}

function setBusy(value) {
  busy = value;
  clearInterval(elapsedTimer);
  $('turn-elapsed').textContent = '';
  if (value) {
    const started = Date.now();
    elapsedTimer = setInterval(() => { $('turn-elapsed').textContent = `· ${Math.floor((Date.now() - started) / 1000)} giây`; }, 1000);
  }
  for (const element of document.querySelectorAll('button, select, #profile-file, #ollama-url, #ollama-model')) {
    if (element.id !== 'cancel') element.disabled = value;
  }
  $('download-profile').disabled = value || !rawProfiles;
  $('send').hidden = value; $('cancel').hidden = !value; $('turn-status').hidden = !value;
}

function connectionPanel(open) {
  $('connection-panel').hidden = !open; $('connection-toggle').setAttribute('aria-expanded', String(open));
}

async function checkModel() {
  $('model-status').textContent = 'Đang kiểm tra…';
  try {
    const data = await api('/api/model-status', { url: $('ollama-url').value.trim(), model: $('ollama-model').value.trim() });
    $('installed-models').replaceChildren(...data.models.map(name => { const option = node('option'); option.value = name; return option; }));
    const configured = $('ollama-model').value.trim();
    const available = data.models.some(name => name === configured || name === `${configured}:latest`);
    $('model-dot').className = 'dot' + (data.connected && available ? ' connected' : '');
    $('model-status').textContent = !data.connected ? 'Chưa kết nối Ollama' : available ? configured : 'Chưa có model đã chọn';
    $('connection-help').textContent = !data.connected ? data.message : data.models.length ? `Server hoạt động. Model đã cài: ${data.models.join(', ')}.` : 'Server hoạt động nhưng chưa có model. Cài model trên server rồi kiểm tra lại.';
  } catch (error) { $('model-status').textContent = 'Cấu hình chưa hợp lệ'; $('connection-help').textContent = error.message; }
}

function addSources(answer) {
  const details = node('details', 'sources'); details.append(node('summary', '', `${answer.citations.length} nguồn trích dẫn`));
  for (const source of answer.citations) {
    const block = node('div', 'source');
    block.append(node('strong', '', `[${source.n}] ${source.document} · ${source.section ?? source.chapter ?? ''}`), node('p', '', source.text)); details.append(block);
  }
  return details;
}

function answerCard(answer) {
  const card = node('article', 'answer-card'), header = node('div', 'answer-header');
  const depth = { neutral: 'Giải thích trung tính', foundation: 'Củng cố nền tảng', application: 'Hướng dẫn vận dụng', advanced: 'Đi sâu phân tích' };
  const strategies = { neutral: 'Giải thích trung tính', foundation: 'Củng cố nền tảng', understanding: 'Làm rõ ý nghĩa', application: 'Hướng dẫn vận dụng', analysis: 'Đi sâu phân tích', evaluation: 'Đánh giá có căn cứ' };
  header.append(node('span', '', answer.label), node('span', 'policy-badge', answer.adapted ? strategies[answer.policy.strategy] ?? depth[answer.policy.depth] : answer.fallbackReason ? 'Chưa áp dụng cách giảng' : 'Bản nền từ nguồn')); card.append(header);
  const answerText = node('div', 'answer-text');
  if (answer.sections?.length) {
    for (const section of answer.sections) {
      const block = node('section', 'lesson-section'); block.append(node('h4', '', section.title));
      for (const paragraph of section.paragraphs) block.append(node('p', '', paragraph));
      answerText.append(block);
    }
  } else answerText.textContent = answer.text;
  card.append(answerText);
  if (answer.fallbackReason) card.append(node('div', 'notice', `Lượt này chưa tạo được cách giải thích phù hợp với ${answer.policy.selectionSource === 'manual_bloom' ? 'mức Bloom đã chọn' : 'hồ sơ'}. Đang hiển thị câu trả lời đã kiểm tra nguồn; bạn có thể thử lại.`));
  if (answer.citations.length) card.append(addSources(answer));
  const details = node('details', 'policy-details'); details.append(node('summary', '', 'Vì sao chọn cách giảng này?'));
  const evidenceNote = answer.policy.selectionSource === 'manual_bloom' ? 'Mức Bloom được chọn để mô phỏng cách giảng.' : `Chất lượng bằng chứng: ${confidenceNames[answer.policy.confidence] ?? answer.policy.confidence}. Hồ sơ nhập chưa được xác minh.`;
  details.append(node('p', '', `${answer.policy.reason}\n${answer.policy.instruction}\n${evidenceNote}`)); card.append(details);
  if (answer.fallbackReason) details.append(node('p', '', `Lý do chưa áp dụng: ${answer.fallbackReason}`));
  return card;
}

function scrollToAnswer(group) {
  const pane = $('conversation');
  pane.scrollTop += group.getBoundingClientRect().top - pane.getBoundingClientRect().top - 8;
}

function showPendingResult(base, labels) {
  const group = node('section', 'answer-group');
  const preview = node('details', 'base-preview'); preview.open = true;
  preview.append(node('summary', '', 'Câu trả lời đã kiểm tra nguồn'));
  preview.append(node('div', 'answer-text', base.text));
  if (base.citations.length) preview.append(addSources(base));
  const status = node('p', 'notice', 'Đã có câu trả lời từ nguồn. Đang điều chỉnh cách giảng; mỗi bản sẽ hiện ngay khi hoàn tất.');
  const grid = node('div', labels.length > 1 ? 'answer-grid' : '');
  labels.forEach(label => {
    const card = node('article', 'answer-card pending-answer');
    card.append(node('strong', '', label), node('p', '', 'Đang chuẩn bị cách giải thích…')); grid.append(card);
  });
  group.append(preview, status, grid); $('conversation').append(group); scrollToAnswer(group);
  return { group, preview, status, grid };
}

function showResult(result, previousGroup) {
  if (result.state === 'needs_clarification') {
    const group = node('section', 'answer-group topic-clarification');
    group.append(node('p', 'notice', result.topicRouting.message));
    const choices = node('div', 'topic-choices');
    for (const topic of result.topicRouting.candidates) {
      const button = node('button', 'starter', topic.label); button.type = 'button';
      button.addEventListener('click', () => {
        $('topic').value = topic.id; resolvedTopic = null; history = []; renderProfile();
        $('question').value = result.question; $('question').focus();
      });
      choices.append(button);
    }
    group.append(choices, node('p', 'snapshot-note', 'Chọn chủ đề rồi gửi lại câu hỏi. Chưa gọi model ở bước này.'));
    $('conversation').append(group); scrollToAnswer(group); return;
  }
  if (!Array.isArray(result.answers) || !result.answers.length || result.answers.some(a => !a.text?.trim())) {
    throw new Error('Server chưa trả về nội dung câu trả lời. Hãy thử lại.');
  }
  const group = node('section', 'answer-group'), grid = node('div', result.answers.length > 1 ? 'answer-grid' : '');
  if (result.topicLabel) group.append(node('p', 'snapshot-note', `Chủ đề: ${result.topicLabel}`));
  result.answers.forEach(answer => grid.append(answerCard(answer))); group.append(grid);
  const footer = node('div', 'result-footer');
  footer.append(node('span', '', `${result.model} · ${result.totalModelCalls} lượt gọi · ${(result.totalModelMs / 1000).toFixed(1)} giây model${result.baseCache?.hit ? ' · Đã dùng lại bản nền' : ''}`));
  const download = node('button', 'quiet-button', 'Tải kết quả ↓'); download.addEventListener('click', () => saveJson(result, 'ket-qua-chatbot.json')); footer.append(download); group.append(footer);
  const note = node('details', 'policy-details'); note.append(node('summary', '', 'Phạm vi của lần thử'), node('p', '', result.note)); group.append(note);
  if (previousGroup) previousGroup.replaceWith(group);
  else { $('conversation').append(group); scrollToAnswer(group); }
}

async function readEvents(response, onEvent) {
  const reader = response.body.getReader(), decoder = new TextDecoder(); let pending = '';
  while (true) {
    const { value, done } = await reader.read(); pending += decoder.decode(value, { stream: !done });
    let newline;
    while ((newline = pending.indexOf('\n')) >= 0) { const line = pending.slice(0, newline).trim(); pending = pending.slice(newline + 1); if (line) onEvent(JSON.parse(line)); }
    if (done) { if (pending.trim()) onEvent(JSON.parse(pending)); break; }
  }
}

$('chat-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy) return;
  const question = $('question').value.trim(); if (!question) return;
  if (mode === 'compare' && $('compare-a').value === $('compare-b').value) { $('question').setCustomValidity('Chọn hai mức Bloom khác nhau để so sánh.'); $('question').reportValidity(); return; }
  $('question').setCustomValidity('');
  const payload = { question, profiles: rawProfiles, profileKind: $('profile-kind').value, topicId: $('topic').value,
    topicLabel: $('topic').selectedOptions[0].textContent, preference: mode === 'compare' ? 'auto' : $('preference').value,
    compare: mode === 'compare' ? [$('compare-a').value, $('compare-b').value] : ['current'], history: mode === 'chat' ? history.slice(-4) : [],
    connection: { url: $('ollama-url').value.trim(), model: $('ollama-model').value.trim() } };
  $('welcome').hidden = true; $('conversation').append(node('div', 'user-message', question)); $('question').value = '';
  controller = new AbortController(); setBusy(true); $('turn-status-text').textContent = 'Đang chuẩn bị câu hỏi…';
  let result = null, pendingView = null;
  try {
    const response = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload), signal: controller.signal });
    if (!response.ok) throw new Error((await response.json()).error ?? 'Không gửi được câu hỏi.');
    await readEvents(response, message => {
      if (message.event === 'progress') $('turn-status-text').textContent = message.data.message;
      if (message.event === 'topic') {
        const routing = message.data;
        if (routing.state !== 'resolved' || resolvedTopic?.topicId !== routing.topicId) history = [];
        resolvedTopic = routing; renderProfile();
      }
      if (message.event === 'base') {
        if (message.data.state !== 'answered') return;
        const labels = mode === 'compare' ? [$('compare-a').selectedOptions[0].textContent, $('compare-b').selectedOptions[0].textContent] : ['Theo hồ sơ đang nạp'];
        pendingView = showPendingResult(message.data, labels);
      }
      if (message.event === 'answer' && pendingView) {
        const { index, answer } = message.data;
        pendingView.grid.children[index]?.replaceWith(answerCard(answer));
        pendingView.preview.open = false;
        pendingView.status.textContent = pendingView.grid.querySelector('.pending-answer') ? 'Đã có một bản trả lời. Bản còn lại đang được xử lý…' : 'Đã hoàn tất các bản trả lời.';
      }
      if (message.event === 'error') throw new Error(message.data.message);
      if (message.event === 'result') { showResult(message.data, pendingView?.group); result = message.data; }
    });
    if (!result) throw new Error('Kết nối kết thúc trước khi nhận kết quả.');
    if (mode === 'chat' && result.answers?.[0]?.state === 'answered') {
      history.push({ role: 'user', text: question, topicId: result.topicId }, { role: 'assistant', text: result.answers[0].text.slice(0, 4500), topicId: result.topicId });
      history = history.slice(-4);
    }
  } catch (error) {
    $('conversation').append(node('div', 'error-message', error.name === 'AbortError' ? 'Đã dừng chờ câu trả lời.' : error.message));
    if (!$('question').value) $('question').value = question;
    if (/Ollama|model/.test(error.message)) connectionPanel(true);
  } finally { setBusy(false); controller = null; if (!result) $('conversation').scrollTop = $('conversation').scrollHeight; }
});

$('question').addEventListener('input', () => $('question').setCustomValidity(''));
$('question').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); $('chat-form').requestSubmit(); } });
$('cancel').addEventListener('click', () => controller?.abort());
$('clear').addEventListener('click', resetConversation);
$('connection-toggle').addEventListener('click', () => connectionPanel($('connection-panel').hidden));
$('check-model').addEventListener('click', checkModel);
$('profile-file').addEventListener('change', event => loadFile(event.target.files[0]));
$('download-profile').addEventListener('click', () => rawProfiles && saveJson(rawProfiles, 'ho-so-chatbot-demo.json'));
$('sample-select').addEventListener('change', async event => { const sample = samples.find(s => s.id === event.target.value); if (sample) await loadProfile(sample.snapshot, `${sample.label} · mô phỏng`); });
for (const name of ['topic', 'profile-kind']) $(name).addEventListener('change', () => { renderProfile(); resetConversation(); });
for (const target of ['chat', 'compare']) $(`mode-${target}`).addEventListener('click', () => {
  mode = target; history = []; resolvedTopic = null; renderProfile(); $('compare-panel').hidden = target !== 'compare';
  $('explanation-control').hidden = target === 'compare'; $('question').setCustomValidity('');
  for (const name of ['chat', 'compare']) { $(`mode-${name}`).classList.toggle('active', target === name); $(`mode-${name}`).setAttribute('aria-pressed', String(target === name)); }
});
for (const id of ['compare-a', 'compare-b']) $(id).addEventListener('change', () => $('question').setCustomValidity(''));
for (const eventName of ['dragenter', 'dragover']) $('upload-zone').addEventListener(eventName, event => { event.preventDefault(); if (!busy) $('upload-zone').classList.add('dragging'); });
for (const eventName of ['dragleave', 'drop']) $('upload-zone').addEventListener(eventName, event => { event.preventDefault(); $('upload-zone').classList.remove('dragging'); if (eventName === 'drop') loadFile(event.dataTransfer.files[0]); });

try {
  const [config, catalog] = await Promise.all([api('/api/config'), api('/api/samples')]);
  availableTopics = config.topics;
  $('ollama-url').value = config.url; $('ollama-model').value = config.model;
  $('corpus-status').textContent = `${config.corpus.documents} tài liệu · ${config.corpus.passages} đoạn nguồn`;
  samples = catalog;
  for (const sample of samples) { const option = node('option', '', sample.label); option.value = sample.id; $('sample-select').append(option); }
  const initial = samples.find(s => s.id === 'advanced'); $('sample-select').value = initial.id;
  await loadProfile(initial.snapshot, `${initial.label} · mô phỏng`); await checkModel();
} catch (error) { $('upload-status').className = 'file-status error'; $('upload-status').textContent = error.message; renderScope(); }
