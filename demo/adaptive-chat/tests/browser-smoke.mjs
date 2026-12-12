// Browser QA with installed Chrome/Edge and Node's built-in WebSocket. No npm/browser download.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, readFile, writeFile, access } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import { createDemoServer } from '../server.mjs';
import { loadSeedCorpus, retrieve } from '../corpus.mjs';
import { groundedLessonFixture, reasoningFixture } from './lesson-fixture.mjs';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const out = resolve(root, '.local/adaptive-chat-qa');
await mkdir(out, { recursive: true });
const corpus = await loadSeedCorpus(resolve(root, 'backend/seed/content/documents.yaml'));
const passage = retrieve(corpus, 'Độ nhạy và độ đặc hiệu khác nhau thế nào?', 'sang-loc').passages[0];
const quote = passage.text.split('. ')[0];
const calls = [], checks = [], errors = [];
let renderGate = null;
const fakeComplete = async ({ task, user, schema }) => {
  calls.push(task);
  if (task === 'render' && renderGate) await renderGate();
  const data = task === 'answer' ? { evidence: [{ passage_id: passage.id, quote }], claims: [{ text: quote, passage_ids: [passage.id] }] }
    : task === 'render' ? schema?.properties.lesson ? groundedLessonFixture(passage, quote) : reasoningFixture(passage, quote)
      : { verdicts: [...user.matchAll(/^Claim (\d+):/gm)].map(m => ({ i: Number(m[1]), verdict: 'yes' })) };
  return { text: JSON.stringify(data), tokensIn: 10, tokensOut: 10 };
};
const server = await createDemoServer({ corpus, complete: fakeComplete });
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
let browser, socket;
const check = (name, result) => { assert.ok(result, name); checks.push(name); };
try {
  let executable = process.env.DEMO_CHROME_PATH;
  if (!executable) for (const path of ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe']) {
    try { await access(path); executable = path; break; } catch {}
  }
  if (!executable) throw new Error('Chưa tìm thấy Chrome/Edge. Đặt DEMO_CHROME_PATH để chạy browser QA.');
  const profileDir = resolve(out, `browser-${Date.now()}`);
  browser = spawn(executable, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--remote-debugging-port=0', `--user-data-dir=${profileDir}`, 'about:blank'], { windowsHide: true, stdio: 'ignore' });
  let port;
  for (let i = 0; i < 150; i++) {
    try { port = Number((await readFile(resolve(profileDir, 'DevToolsActivePort'), 'utf8')).split('\n')[0]); if (port) break; } catch {}
    if (browser.exitCode !== null) throw new Error(`Browser đã dừng: ${browser.exitCode}`);
    await delay(100);
  }
  if (!port) throw new Error('Browser không mở cổng DevTools.');
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let serial = 0; const pending = new Map();
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) { const { resolve, reject, timer } = pending.get(message.id); clearTimeout(timer); pending.delete(message.id); message.error ? reject(new Error(message.error.message)) : resolve(message.result); }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.exception?.description ?? message.params.exceptionDetails.text);
  });
  const cdp = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial, timer = setTimeout(() => { pending.delete(id); reject(new Error(`Timeout ${method}`)); }, 15000);
    pending.set(id, { resolve, reject, timer }); socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async expression => {
    const result = await cdp('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text);
    return result.result.value;
  };
  const wait = async expression => { for (let i = 0; i < 150; i++) { if (await evaluate(expression)) return; await delay(100); } throw new Error(`Không đạt điều kiện: ${expression}`); };
  const click = id => evaluate(`document.getElementById(${JSON.stringify(id)}).click()`);
  const select = (id, value) => evaluate(`(()=>{const e=document.getElementById(${JSON.stringify(id)}); e.value=${JSON.stringify(value)};e.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  const ask = async question => {
    await evaluate(`document.getElementById('question').value=${JSON.stringify(question)};document.getElementById('chat-form').requestSubmit();`);
    await wait(`document.querySelector('.answer-group') && !document.getElementById('send').hidden`);
  };
  await cdp('Page.enable'); await cdp('Runtime.enable');
  await cdp('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await cdp('Page.navigate', { url: base });
  await wait(`document.getElementById('upload-status')?.textContent.includes('Đã nạp')`);
  check('Automatic topic selection is default and does not assign a learner level before the question', await evaluate(`document.getElementById('topic').value==='auto'&&!document.querySelector('.profile-card.selected')&&document.getElementById('topic-status').textContent.includes('Nhập câu hỏi')`));
  await select('topic', 'sang-loc');
  check('Default sample exposes distinct learning B4 and exam B2', await evaluate(`document.getElementById('profile-summary').textContent.includes('B4')&&document.getElementById('profile-summary').textContent.includes('B2')`));
  check('Default mode prioritizes the lower Test B2 and explains its choice', await evaluate(`document.getElementById('profile-kind').value==='lower'&&document.querySelector('.profile-card.selected small').textContent==='HỒ SƠ TEST'&&document.querySelector('.profile-card.selected strong').textContent==='B2'&&document.getElementById('profile-summary').textContent.includes('vì thấp hơn')`));
  check('Actual seed corpus is displayed', await evaluate(`document.getElementById('corpus-status').textContent.includes('42')`));
  check('All six mock profiles are available without a model connection', await evaluate(`document.getElementById('sample-select').options.length===7`));
  check('Both comparison controls offer exactly B1 through B5', await evaluate(`['compare-a','compare-b'].every(id=>[...document.getElementById(id).options].map(o=>o.value).join(',')==='B1,B2,B3,B4,B5')`));
  await select('sample-select', 'mixed');
  await wait(`document.getElementById('sample-description').textContent.includes('Sàng lọc B4')`);
  await select('topic', 'dich-te');
  check('Mixed mock keeps topic-specific B1', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='B1'`));
  await select('topic', 'tiem-chung'); await select('profile-kind', 'mock_exam');
  check('Mixed mock exam does not borrow learning B3', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='—'`));
  await select('sample-select', 'insufficient');
  await wait(`document.getElementById('sample-description').textContent.includes('một mẫu B1')`);
  check('Insufficient mock shows no assigned Bloom', await evaluate(`[...document.querySelectorAll('.profile-card strong')].every(e=>e.textContent==='—')`));
  await select('profile-kind', 'lower');
  check('Unknown profiles remain neutral without selecting either as lower', await evaluate(`!document.querySelector('.profile-card.selected')&&document.getElementById('profile-summary').textContent.includes('giải thích trung tính')`));
  check('Selecting mock profiles makes no generation calls', calls.length === 0);
  await select('sample-select', 'advanced');
  await wait(`document.getElementById('sample-description').textContent.startsWith('Ôn B4')`);
  await select('topic', 'sang-loc'); await select('profile-kind', 'learning');
  await select('profile-kind', 'mock_exam');
  check('Switching profile changes selected card', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='B2'`));
  await select('profile-kind', 'learning');
  await ask('Độ nhạy và độ đặc hiệu khác nhau thế nào?');
  check('Chat renders a checked answer, source and teaching reason', await evaluate(`document.querySelector('.answer-card .answer-text').textContent.length>30&&document.querySelector('.sources').textContent.includes('Dịch tễ học')&&document.querySelector('.policy-details').textContent.includes('B4')`));
  await click('clear'); await select('profile-kind', 'lower');
  await ask('Độ nhạy và độ đặc hiệu khác nhau thế nào?');
  check('Automatic chat actually teaches with lower Test B2 and reports the selection', await evaluate(`document.querySelector('.policy-badge').textContent==='Làm rõ ý nghĩa'&&document.querySelector('.policy-details').textContent.includes('Ưu tiên hồ sơ Test B2')`));
  await click('clear'); await select('profile-kind', 'mock_exam'); await click('mode-compare');
  check('Comparison defaults to B1 and B4 and hides the profile-style override', await evaluate(`document.getElementById('compare-a').value==='B1'&&document.getElementById('compare-b').value==='B4'&&document.getElementById('explanation-control').hidden`));
  await select('compare-b', 'B1');
  await evaluate(`document.getElementById('question').value='Độ nhạy và độ đặc hiệu khác nhau thế nào?';document.getElementById('chat-form').requestSubmit();`);
  check('Identical Bloom selections are blocked', await evaluate(`!document.getElementById('question').checkValidity()`));
  await select('compare-b', 'B4');
  check('Changing Bloom clears the comparison validation error', await evaluate(`document.getElementById('question').checkValidity()`));
  const before = calls.filter(c => c === 'answer').length;
  let releaseFoundation, releaseAdvanced, renders = 0;
  const foundationGate = new Promise(resolve => { releaseFoundation = resolve; });
  const advancedGate = new Promise(resolve => { releaseAdvanced = resolve; });
  renderGate = () => ++renders === 1 ? foundationGate : advancedGate;
  await evaluate(`document.getElementById('question').value='Độ nhạy và độ đặc hiệu khác nhau thế nào?';document.getElementById('chat-form').requestSubmit();`);
  await wait(`document.querySelector('.base-preview .answer-text')?.textContent.length>30`);
  check('Checked base is readable while both adaptations are still pending', await evaluate(`document.querySelectorAll('.pending-answer').length===2&&document.getElementById('send').hidden&&document.querySelector('.base-preview').open`));
  releaseFoundation();
  await wait(`document.querySelector('.answer-grid .policy-badge')?.textContent==='Củng cố nền tảng'`);
  check('B1 is readable before B4 finishes', await evaluate(`document.querySelectorAll('.pending-answer').length===1&&document.querySelectorAll('.lesson-section').length===4&&document.getElementById('send').hidden`));
  releaseAdvanced();
  await wait(`!document.getElementById('send').hidden`);
  renderGate = null;
  check('Comparison renders two different policy labels', await evaluate(`document.querySelectorAll('.answer-grid .answer-card').length===2&&document.querySelector('.answer-grid').textContent.includes('Củng cố nền tảng')&&document.querySelector('.answer-grid').textContent.includes('Đi sâu phân tích')`));
  check('B1 displays four readable lesson sections', await evaluate(`document.querySelectorAll('.answer-grid .answer-card:first-child .lesson-section').length===4&&document.querySelector('.lesson-section h4').textContent==='Hiểu đơn giản'`));
  check('Changing Bloom reuses the earlier checked base without another generation', calls.filter(c => c === 'answer').length === before);
  check('Cache reuse is visible in the result footer', await evaluate(`document.querySelector('.answer-group').textContent.includes('Đã dùng lại bản nền')`));
  check('Selected Bloom B4 overrides imported exam B2 without changing its card', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='B2'&&document.querySelector('.answer-grid .answer-card:last-child .answer-header').textContent.includes('B4')&&document.querySelector('.answer-grid .answer-card:last-child .policy-details').textContent.includes('chọn trực tiếp mức B4')`));
  const screenshot = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  await writeFile(resolve(out, 'desktop.png'), Buffer.from(screenshot.data, 'base64'));
  await click('mode-chat'); await select('profile-kind', 'learning');
  check('Chat restores the profile-style control', await evaluate(`!document.getElementById('explanation-control').hidden`));
  const document = await cdp('DOM.getDocument');
  const input = await cdp('DOM.querySelector', { nodeId: document.root.nodeId, selector: '#profile-file' });
  const profilePath = process.env.DEMO_PROFILE_FILE ?? 'F:/demo_dgnl/output/profiles.json';
  await access(profilePath);
  await cdp('DOM.setFileInputFiles', { nodeId: input.nodeId, files: [profilePath] });
  await wait(`document.getElementById('upload-status').textContent.includes('profiles.json')`);
  check('Imports actual profiles.json and preserves all its topics alongside automatic routing', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='B4'&&['auto','sang-loc','dich-te','moi-truong'].every(id=>[...document.getElementById('topic').options].some(o=>o.value===id))`));
  await select('topic', 'dich-te');
  check('Imported topic retains its own B3, not screening B4', await evaluate(`document.querySelector('.profile-card.selected strong').textContent==='B3'`));
  await select('topic', 'moi-truong');
  await ask('Sức khỏe môi trường là gì?');
  check('Unmapped imported topic gets an explicit source limitation', await evaluate(`document.querySelector('.answer-text').textContent.includes('chưa được ánh xạ')`));
  await select('sample-select', 'advanced');
  await wait(`document.getElementById('sample-description').textContent.startsWith('Ôn B4')`);
  await select('topic', 'auto'); await select('profile-kind', 'lower');
  await ask('Độ nhạy và độ đặc hiệu khác nhau thế nào?');
  check('Automatic keywords update the subject, evidence cards and lower-profile B2 teaching together', await evaluate(`document.getElementById('topic').value==='auto'&&document.getElementById('topic-status').textContent.includes('Chủ đề: Sàng lọc')&&document.getElementById('topic-status').textContent.includes('độ nhạy')&&document.querySelector('.profile-card.selected strong').textContent==='B2'&&document.querySelector('.policy-badge').textContent==='Làm rõ ý nghĩa'`));
  await ask('Giải thích thêm');
  check('A generic follow-up keeps the recognized topic without selecting it manually', await evaluate(`document.getElementById('topic-status').textContent.includes('Theo câu hỏi nối tiếp')&&document.querySelector('.profile-card.selected strong').textContent==='B2'`));
  await ask('Còn tăng huyết áp thì sao?');
  check('Explicit new terminology switches the automatic topic and does not borrow screening B2', await evaluate(`document.getElementById('topic-status').textContent.includes('Chủ đề: Tăng huyết áp')&&[...document.querySelectorAll('.profile-card strong')].every(e=>e.textContent==='—')&&!document.querySelector('.profile-card.selected')`));
  await click('clear');
  let beforeClarification = calls.length;
  await ask('Tỷ lệ là gì?');
  check('Unmatched question shows topic choices and calls no model', calls.length === beforeClarification && await evaluate(`document.querySelector('.topic-clarification').textContent.includes('Chưa nhận diện')&&document.querySelectorAll('.topic-choices button').length===7`));
  await click('clear'); beforeClarification = calls.length;
  await ask('Độ nhạy và lịch tiêm chủng có ý nghĩa gì?');
  check('Multi-topic question offers only the two matched topics and calls no model', calls.length === beforeClarification && await evaluate(`[...document.querySelectorAll('.topic-choices button')].map(b=>b.textContent).join(',')==='Sàng lọc,Tiêm chủng'`));
  await evaluate(`document.querySelector('.topic-choices button').click()`);
  check('Clarification choice sets a manual override and restores the original question for resubmission', await evaluate(`document.getElementById('topic').value==='sang-loc'&&document.getElementById('question').value==='Độ nhạy và lịch tiêm chủng có ý nghĩa gì?'&&document.getElementById('topic-status').textContent.includes('thủ công')`));
  await select('topic', 'auto'); await click('mode-compare');
  await ask('Độ nhạy và độ đặc hiệu khác nhau thế nào?');
  check('Automatic topic routing works in direct B1/B4 comparison without replacing selected Bloom levels', await evaluate(`document.getElementById('topic-status').textContent.includes('Sàng lọc')&&document.querySelectorAll('.answer-grid .answer-card').length===2&&document.querySelector('.answer-grid').textContent.includes('Củng cố nền tảng')&&document.querySelector('.answer-grid').textContent.includes('Đi sâu phân tích')`));
  await cdp('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await evaluate('window.scrollTo(0,0)');
  check('Mobile layout does not overflow horizontally', await evaluate('document.documentElement.scrollWidth<=window.innerWidth'));
  const mobile = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  await writeFile(resolve(out, 'mobile.png'), Buffer.from(mobile.data, 'base64'));
  check('No browser JavaScript exceptions', errors.length === 0);
  await writeFile(resolve(out, 'report.json'), JSON.stringify({ checks, errors, model: 'controlled-test-double-not-real-Ollama', actualProfileImported: true }, null, 2));
  console.log(JSON.stringify({ passed: checks.length, report: resolve(out, 'report.json'), screenshots: ['desktop.png', 'mobile.png'], realModelTested: false }));
  await cdp('Browser.close').catch(() => {});
} finally {
  socket?.close(); browser?.kill();
  await new Promise(resolve => { server.closeAllConnections(); server.close(resolve); });
}
