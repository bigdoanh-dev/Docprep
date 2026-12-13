import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { loadSeedCorpus } from './corpus.mjs';
import { normalizeProfiles, SAMPLES, BLOOM_CHOICES } from './profiles.mjs';
import { runChat, validateQuestion } from './engine.mjs';
import { ollamaComplete, probeOllama, validateConnection, OLLAMA_GENERATION_OPTIONS } from './ollama.mjs';
import { VerifiedBaseCache } from './base-cache.mjs';
import { routingTopics } from './topic-router.mjs';

const directory = fileURLToPath(new URL('.', import.meta.url));
const repository = resolve(directory, '../..');
const envNames = new Set(['DEMO_OLLAMA_URL', 'DEMO_OLLAMA_MODEL', 'YHDP_OLLAMA_URL', 'YHDP_LLM_MODEL',
  'DEMO_MODEL_TIMEOUT_MS', 'DEMO_BASE_TIMEOUT_MS', 'DEMO_VARIANT_TIMEOUT_MS']);

async function configValuesFromFiles() {
  const values = {};
  for (const path of [resolve(repository, 'backend/.env'), resolve(directory, '.env')]) {
    let content;
    try { content = await readFile(path, 'utf8'); } catch (error) { if (error.code === 'ENOENT') continue; throw error; }
    for (const line of content.split(/\r?\n/)) {
      const match = /^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/.exec(line);
      if (match && envNames.has(match[1])) values[match[1]] = match[2].replace(/^['"]|['"]$/g, '');
    }
  }
  for (const name of envNames) if (process.env[name]) values[name] = process.env[name];
  return values;
}

export function timeoutLimits(values = {}) {
  const settings = { modelTimeoutMs: ['DEMO_MODEL_TIMEOUT_MS', 90000],
    baseTimeoutMs: ['DEMO_BASE_TIMEOUT_MS', 90000], variantTimeoutMs: ['DEMO_VARIANT_TIMEOUT_MS', 120000] };
  return Object.fromEntries(Object.entries(settings).map(([key, [name, fallback]]) => {
    const value = values[name] ? Number(values[name]) : fallback;
    if (!Number.isInteger(value) || value < 1000 || value > 600000) throw new Error(`${name} cần từ 1000 đến 600000 mili giây.`);
    return [key, value];
  }));
}

export async function configFromFiles() {
  const values = await configValuesFromFiles();
  return validateConnection({ url: values.DEMO_OLLAMA_URL || values.YHDP_OLLAMA_URL || 'http://127.0.0.1:11434',
    model: values.DEMO_OLLAMA_MODEL || values.YHDP_LLM_MODEL || 'qwen2.5:7b' });
}

async function readBody(request) {
  if (!/^application\/json(?:;|$)/i.test(request.headers['content-type'] ?? '')) throw Object.assign(new Error('Cần gửi JSON.'), { status: 415 });
  const chunks = []; let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 4 * 1024 * 1024) throw Object.assign(new Error('JSON vượt giới hạn 4 MB.'), { status: 413 });
    chunks.push(chunk);
  }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
  catch { throw new Error('JSON không hợp lệ. Kiểm tra định dạng file.'); }
}

export async function createDemoServer(options = {}) {
  const loadCorpus = () => options.corpus ?? loadSeedCorpus(resolve(repository, 'backend/seed/content/documents.yaml'));
  const loadPrompts = async () => options.prompts ?? Object.fromEntries(await Promise.all([
    ['answer', 'answer_v1'], ['render', 'render_v2'], ['check', 'check_v1'], ['foundation', 'foundation'],
  ].map(async ([key]) => [key, await readFile(resolve(directory, `${key}.vi.txt`), 'utf8')])));
  let corpus = await loadCorpus();
  const connection = options.connection ?? await configFromFiles();
  const limits = timeoutLimits(await configValuesFromFiles());
  const baseCache = options.baseCache === false ? null : options.baseCache ?? new VerifiedBaseCache();
  let active = false;
  const staticFiles = new Map([['/', ['index.html', 'text/html; charset=utf-8']], ['/app.js', ['app.js', 'text/javascript; charset=utf-8']], ['/style.css', ['style.css', 'text/css; charset=utf-8']], ['/lesson.css', ['lesson.css', 'text/css; charset=utf-8']]]);
  return http.createServer(async (request, response) => {
    const json = (status, data) => {
      response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
      response.end(JSON.stringify(data));
    };
    try {
      const origin = `http://${request.headers.host}`;
      const url = new URL(request.url, origin);
      if (!['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) return json(403, { error: 'Demo chỉ phục vụ trên localhost.' });
      if (request.headers.origin && request.headers.origin !== origin) return json(403, { error: 'Yêu cầu khác nguồn không được phép.' });
      if (request.method === 'GET' && url.pathname === '/api/config') return json(200, { ...connection, topics: routingTopics(), corpus: { documents: new Set(corpus.map(p => p.documentId)).size, passages: corpus.length }, provider: 'ollama' });
      if (request.method === 'GET' && url.pathname === '/api/samples') return json(200, SAMPLES);
      if (request.method === 'POST' && url.pathname === '/api/profile') {
        const profiles = normalizeProfiles(await readBody(request));
        return json(200, { profiles, topics: routingTopics(profiles) });
      }
      if (request.method === 'POST' && url.pathname === '/api/model-status') return json(200, await probeOllama(validateConnection(await readBody(request))));
      if (request.method === 'POST' && url.pathname === '/api/chat') {
        const body = await readBody(request);
        validateQuestion(body);
        const selectedConnection = validateConnection(body.connection ?? connection);
        if (body.compare !== undefined && (!Array.isArray(body.compare) || ![1, 2].includes(body.compare.length) || body.compare.some(id => !['current', 'baseline', ...SAMPLES.map(s => s.id), ...BLOOM_CHOICES.map(b => b.id)].includes(id)))) throw new Error('Lựa chọn so sánh không hợp lệ.');
        if (active) return json(429, { error: 'Demo đang xử lý một câu hỏi. Hãy chờ hoặc dừng lượt hiện tại.' });
        active = true;
        const controller = new AbortController();
        response.on('close', () => { if (!response.writableEnded) controller.abort(); });
        response.writeHead(200, { 'Content-Type': 'application/x-ndjson; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-Accel-Buffering': 'no' });
        const emit = (event, data) => { if (!response.destroyed) response.write(JSON.stringify({ event, data }) + '\n'); };
        try {
          // Re-read files before cache lookup so edits cannot reuse an older snapshot.
          const [currentCorpus, prompts] = await Promise.all([loadCorpus(), loadPrompts()]);
          corpus = currentCorpus;
          const result = await runChat(body, { corpus, prompts, signal: controller.signal, publish: emit,
            baseCache, modelIdentity: { ...selectedConnection, options: OLLAMA_GENERATION_OPTIONS, think: false },
            variantTimeoutMs: options.variantTimeoutMs ?? limits.variantTimeoutMs,
            baseTimeoutMs: options.baseTimeoutMs ?? limits.baseTimeoutMs,
            complete: options.complete ?? ollamaComplete(selectedConnection, options.modelTimeoutMs ?? limits.modelTimeoutMs), progress: (phase, message) => emit('progress', { phase, message }) });
          emit('result', { ...result, model: selectedConnection.model });
        } catch (error) { emit('error', { message: error.message }); }
        finally { active = false; response.end(); }
        return;
      }
      if (request.method === 'GET' && url.pathname === '/profile-selection.mjs') {
        response.writeHead(200, { 'Content-Type': 'text/javascript; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
        return response.end(await readFile(resolve(directory, 'profile-selection.mjs')));
      }
      if (request.method === 'GET' && url.pathname === '/favicon.ico') { response.writeHead(204); return response.end(); }
      if (request.method === 'GET' && staticFiles.has(url.pathname)) {
        const [file, type] = staticFiles.get(url.pathname);
        response.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
          'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'" });
        return response.end(await readFile(resolve(directory, 'public', file)));
      }
      json(404, { error: 'Không tìm thấy địa chỉ này.' });
    } catch (error) {
      if (!response.headersSent) json(error.status ?? 422, { error: error.message });
      else response.end();
    }
  });
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const server = await createDemoServer();
  server.requestTimeout = 30000;
  server.on('error', error => { console.error(error.code === 'EADDRINUSE' ? 'Cổng demo đang bận. Đổi biến PORT rồi chạy lại.' : error.message); process.exitCode = 1; });
  server.listen(Number(process.env.PORT ?? 4180), '127.0.0.1', () => console.log(`Demo chatbot + hồ sơ: http://127.0.0.1:${server.address().port}`));
}
