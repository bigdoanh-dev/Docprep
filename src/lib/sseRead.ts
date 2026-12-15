// Reading server-sent events from a fetch body. No import here: the module runs as it is under Node
// for its tests.

export const STREAM_BROKEN =
  "Mất kết nối với máy chủ giữa chừng. Vui lòng thử lại.";

type Reader = { read(): Promise<{ value?: Uint8Array; done: boolean }>; cancel?(): Promise<void> };

/** Hands each event to `onEvent` as it arrives. A connection that drops half-way rejects with
 *  STREAM_BROKEN, after the events that did arrive; the browser's own (English) message is not shown. */
export async function readEvents(
  reader: Reader,
  onEvent: (event: string, data: any, id?: string) => void,
): Promise<void> {
  const decoder = new TextDecoder();
  let buffer = "";
  let lastId: bigint | undefined;
  let finished = false;
  const flush = (block: string) => {
    let event = "message";
    let data = "";
    let id: string | undefined;
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("data:")) data += (data ? "\n" : "") + line.slice(5).trimStart();
    }
    if (!data || finished) return;
    if (id && /^\d+-\d+$/.test(id)) {
      const value = BigInt(id.split('-')[0]) * 1000000n + BigInt(id.split('-')[1]);
      if (lastId !== undefined && value <= lastId) return;
      lastId = value;
    }
    if (event === 'final') finished = true;
    onEvent(event, JSON.parse(data), id);
  };
  for (;;) {
    let chunk: { value?: Uint8Array; done: boolean };
    try {
      let timer: ReturnType<typeof setTimeout> | undefined;
      try {
        chunk = await Promise.race([reader.read(), new Promise<never>((_, reject) => {
          timer = setTimeout(() => { void reader.cancel?.().catch(() => {}); reject(new Error(STREAM_BROKEN)); }, 30000);
        })]);
      } finally { clearTimeout(timer); }
    } catch {
      throw new Error(STREAM_BROKEN);
    }
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    buffer = buffer.replace(/\r\n/g, "\n");
    let cut = buffer.indexOf("\n\n");
    while (cut !== -1) {
      flush(buffer.slice(0, cut));
      if (finished) return;
      buffer = buffer.slice(cut + 2);
      cut = buffer.indexOf("\n\n");
    }
  }
  buffer += decoder.decode();
  if (buffer.trim()) flush(buffer.replace(/\r\n/g, "\n"));
}
