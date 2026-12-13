// Explicit opt-in: calls the real Ollama server. Not part of the offline test suite.
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
import { createDemoServer, configFromFiles } from '../server.mjs';
import { ollamaComplete } from '../ollama.mjs';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const topicId = process.env.DEMO_TEST_TOPIC ?? 'sang-loc';
const question = process.env.DEMO_TEST_QUESTION ?? 'Độ nhạy và độ đặc hiệu khác nhau thế nào?';
assert.match(topicId, /^[a-z0-9-]+$/);
const connection = await configFromFiles(), complete = ollamaComplete(connection), modelTrace = [];
const traceDirectory = resolve(root, '.local/adaptive-chat-qa');
await mkdir(traceDirectory, { recursive: true });
const server = await createDemoServer({ connection, complete: async request => {
  const started = Date.now();
  const response = await complete(request);
  modelTrace.push({ task: request.task, text: response.text, tokensIn: response.tokensIn, tokensOut: response.tokensOut,
    elapsedMs: Date.now() - started, ...(process.env.DEMO_TRACE_INPUTS === '1' ? { user: request.user } : {}) });
  await writeFile(resolve(traceDirectory, `local-model-trace-${topicId}.json`), JSON.stringify(modelTrace, null, 2));
  return response;
} });
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
try {
  const config = await (await fetch(`${base}/api/config`)).json();
  console.log(JSON.stringify({ realModel: config.model, url: config.url }));
  const started = Date.now();
  const response = await fetch(`${base}/api/chat`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, topicId, profileKind: 'learning', compare: ['foundation', 'advanced'] }),
  });
  assert.equal(response.status, 200);
  let result, buffer = '';
  const decoder = new TextDecoder();
  for await (const chunk of response.body) {
    buffer += decoder.decode(chunk, { stream: true });
    let end;
    while ((end = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, end); buffer = buffer.slice(end + 1);
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      if (event.event === 'progress') console.log(JSON.stringify(event.data));
      if (event.event === 'answer') console.log(JSON.stringify({ variant: event.data.answer.variant,
        adapted: event.data.answer.adapted, fallbackReason: event.data.answer.fallbackReason }));
      if (event.event === 'error') throw new Error(event.data.message);
      if (event.event === 'result') result = event.data;
    }
  }
  assert.ok(result, 'Real server must return a result');
  const out = resolve(root, '.local/adaptive-chat-qa');
  await mkdir(out, { recursive: true });
  await writeFile(resolve(out, 'local-model-result.json'), JSON.stringify({ realModelTested: true, elapsedMs: Date.now() - started, ...result }, null, 2));
  await writeFile(resolve(out, `local-model-result-${topicId}.json`), JSON.stringify({ realModelTested: true, elapsedMs: Date.now() - started, ...result }, null, 2));
  assert.equal(result.answers.length, 2);
  for (const answer of result.answers) {
    assert.equal(answer.state, 'answered', answer.text);
    assert.equal(answer.adapted, true, answer.fallbackReason);
    assert.ok(answer.citations.length);
  }
  assert.equal(result.answers[0].policy.depth, 'foundation');
  assert.equal(result.answers[1].policy.depth, 'advanced');
  assert.notEqual(result.answers[0].text, result.answers[1].text, 'Real model must produce different presentations');
  assert.equal(result.answers[0].pedagogy?.passed, true);
  assert.ok(result.answers[0].sections.find(s => s.id === 'explain')?.paragraphs.length >= 2);
  assert.ok(result.answers[0].sections.find(s => s.id === 'example')?.paragraphs.length >= 2);
  assert.equal(result.calls.filter(c => c.task === 'answer').length, 1);
  console.log(JSON.stringify({ passed: true, model: result.model, elapsedMs: Date.now() - started,
    variants: result.answers.map(a => ({ variant: a.variant, adapted: a.adapted, text: a.text })), report: resolve(out, 'local-model-result.json') }));
} finally {
  const out = resolve(root, '.local/adaptive-chat-qa');
  await mkdir(out, { recursive: true });
  await writeFile(resolve(out, `local-model-trace-${topicId}.json`), JSON.stringify(modelTrace, null, 2));
  await new Promise(resolve => { server.closeAllConnections(); server.close(resolve); });
}
