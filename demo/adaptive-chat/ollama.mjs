// Repeated evidence ids and independent yes/no verdicts must not be penalized.
export const OLLAMA_GENERATION_OPTIONS = Object.freeze({ temperature: 0, num_ctx: 4096, num_predict: 2048,
  presence_penalty: 0, frequency_penalty: 0, repeat_penalty: 1 });

export function validateConnection(value = {}) {
  let url;
  try { url = new URL(value.url); } catch { throw new Error('Địa chỉ Ollama không hợp lệ. Ví dụ http://127.0.0.1:11434.'); }
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('Dùng địa chỉ gốc HTTP/HTTPS của Ollama, không kèm tài khoản, đường dẫn hoặc tham số.');
  }
  if (typeof value.model !== 'string' || !/^[a-zA-Z0-9._:/-]{1,160}$/.test(value.model)) throw new Error('Tên model Ollama không hợp lệ.');
  return { url: url.origin, model: value.model };
}

export async function probeOllama(connection) {
  const { url } = validateConnection(connection);
  try {
    const response = await fetch(`${url}/api/tags`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!Array.isArray(data.models)) throw new Error();
    return { connected: true, models: data.models.map(m => m.name).filter(name => typeof name === 'string') };
  } catch { return { connected: false, models: [], message: 'Chưa kết nối được Ollama. Hãy chạy Ollama hoặc nhập địa chỉ server đang hoạt động.' }; }
}

const renderSchema = {
  type: 'object', additionalProperties: false, required: ['sentences'],
  properties: { sentences: { type: 'array', minItems: 1, maxItems: 20, items: {
    type: 'object', additionalProperties: false, required: ['section', 'text', 'claims', 'evidence'],
    properties: {
      section: { type: 'string', enum: ['answer', 'explain', 'example', 'takeaway'] },
      text: { type: 'string', minLength: 1, maxLength: 600 },
      claims: { type: 'array', items: { type: 'integer', minimum: 0 } },
      evidence: { type: 'array', items: { type: 'object', additionalProperties: false,
        required: ['passage_id', 'quote'], properties: { passage_id: { type: 'string' }, quote: { type: 'string', maxLength: 350 } } } },
    },
  } } },
};

export function ollamaComplete(connection, timeoutMs = 90000) {
  const { url, model } = validateConnection(connection);
  return async ({ task, system, user, signal, schema }) => {
    let response;
    try {
      response = await fetch(`${url}/api/chat`, { method: 'POST', signal: AbortSignal.any([AbortSignal.timeout(timeoutMs), ...(signal ? [signal] : [])]),
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, stream: false, think: false, format: schema ?? (task === 'render' ? renderSchema : 'json'), keep_alive: '2m',
          messages: [{ role: 'system', content: system }, { role: 'user', content: user }],
          options: OLLAMA_GENERATION_OPTIONS }) });
    } catch (error) {
      if (signal?.aborted) throw new Error('Lượt hỏi đã bị hủy.');
      if (error.name === 'TimeoutError') throw new Error('Ollama chưa trả lời trong thời gian chờ. Thử model nhỏ hơn hoặc server nhanh hơn.');
      throw new Error('Không kết nối được Ollama. Kiểm tra địa chỉ server và model đã cài.');
    }
    if (response.status === 404) throw new Error(`Ollama chưa có model ${model}. Chọn model trong danh sách đã cài hoặc cài model trước.`);
    if (!response.ok) throw new Error(`Ollama trả lỗi HTTP ${response.status}. Kiểm tra server model.`);
    let data;
    try { data = await response.json(); }
    catch (error) {
      if (signal?.aborted) throw new Error('Lượt hỏi đã bị hủy.');
      if (error.name === 'TimeoutError' || error.name === 'AbortError') throw new Error('Ollama chưa trả lời trong thời gian chờ. Thử lại hoặc dùng model nhỏ hơn.');
      throw error;
    }
    if (data.done !== true || typeof data.message?.content !== 'string') throw new Error('Ollama chưa trả về câu trả lời hoàn chỉnh.');
    return { text: data.message.content, tokensIn: data.prompt_eval_count, tokensOut: data.eval_count };
  };
}
