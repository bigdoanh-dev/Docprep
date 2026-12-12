// Real Ollama delivery regression: checks partial results and bounded fallback.
// Adaptation quality has separate assertions in local-model-smoke.mjs.
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { createDemoServer } from '../server.mjs';

const server = await createDemoServer();
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const started = Date.now(), events = [];
let result;
try {
  const response = await fetch(`http://127.0.0.1:${server.address().port}/api/chat`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: AbortSignal.timeout(360000),
    body: JSON.stringify({ question: 'Độ nhạy và độ đặc hiệu khác nhau thế nào?',
      topicId: 'sang-loc', profileKind: 'learning', compare: ['foundation', 'advanced'] }),
  });
  assert.equal(response.status, 200);
  const decoder = new TextDecoder(); let buffer = '';
  for await (const chunk of response.body) {
    buffer += decoder.decode(chunk, { stream: true });
    let end;
    while ((end = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, end); buffer = buffer.slice(end + 1);
      if (!line.trim()) continue;
      const { event, data } = JSON.parse(line), atMs = Date.now() - started;
      events.push({ event, atMs, ...(event === 'answer' ? { index: data.index } : {}) });
      console.log(JSON.stringify({ event, atMs, ...(event === 'progress' ? { message: data.message } : {}) }));
      if (event === 'error') throw new Error(data.message);
      if (event === 'base') { assert.equal(data.state, 'answered'); assert.ok(data.text.trim()); }
      if (event === 'answer') assert.ok(data.answer.text.trim());
      if (event === 'result') result = data;
    }
  }
  assert.ok(result);
  assert.deepEqual(events.filter(e => ['base', 'answer', 'result'].includes(e.event)).map(e => e.event), ['base', 'answer', 'answer', 'result']);
  assert.ok(result.answers.every(a => a.state === 'answered' && a.text.trim() && a.citations.length));
  assert.ok(events.find(e => e.event === 'base').atMs < events.find(e => e.event === 'answer').atMs);
  console.log(JSON.stringify({ passed: true, model: result.model,
    baseReadyMs: events.find(e => e.event === 'base').atMs,
    variants: result.answers.map(a => ({ label: a.label, adapted: a.adapted, fallbackReason: a.fallbackReason })) }));
} finally {
  const out = new URL('../../../.local/adaptive-chat-qa/', import.meta.url);
  await mkdir(out, { recursive: true });
  await writeFile(new URL('local-delivery-result.json', out), JSON.stringify({ realModelTested: true, elapsedMs: Date.now() - started, events, result }, null, 2));
  await new Promise(resolve => { server.closeAllConnections(); server.close(resolve); });
}
