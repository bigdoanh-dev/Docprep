import { test } from "node:test";
import assert from "node:assert/strict";

function storage() {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
    removeItem: (key: string) => items.delete(key),
  };
}

function installStorage(t: any) {
  const local = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const session = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
  const browserWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: storage() });
  Object.defineProperty(globalThis, "sessionStorage", { configurable: true, value: storage() });
  Object.defineProperty(globalThis, "window", { configurable: true, value: new EventTarget() });
  t.after(() => {
    if (local) Object.defineProperty(globalThis, "localStorage", local);
    else delete (globalThis as any).localStorage;
    if (session) Object.defineProperty(globalThis, "sessionStorage", session);
    else delete (globalThis as any).sessionStorage;
    if (browserWindow) Object.defineProperty(globalThis, "window", browserWindow);
    else delete (globalThis as any).window;
  });
}

function completed() {
  return new Response('event: final\ndata: {"turn_status":"completed","state":"answered","message_id":1}\n\n', {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

test("network retry preserves identity; a new identical question has a new identity", async (t) => {
  installStorage(t);
  const { postSSE } = await import("../src/lib/sse");
  const requests: { key: string; body: any }[] = [];
  t.mock.method(globalThis, "fetch", async (_url: any, init: RequestInit) => {
    requests.push({ key: new Headers(init.headers).get("Idempotency-Key")!, body: JSON.parse(String(init.body)) });
    if (requests.length === 1) throw new Error("network lost before headers");
    return completed();
  });
  const body = { text: "Câu hỏi giống nhau" };
  await postSSE("/chat/sessions/1/messages", body, () => {});
  await postSSE("/chat/sessions/1/messages", body, () => {});
  assert.equal(requests.length, 3);
  assert.equal(requests[0].key, requests[1].key);
  assert.deepEqual(requests[0].body, requests[1].body);
  assert.notEqual(requests[1].key, requests[2].key);
  for (const request of requests) assert.equal(request.key, request.body.client_message_id);
});

test("explicit retry uses the saved request rather than matching question text", async (t) => {
  installStorage(t);
  const { postSSE, retryPendingTurn } = await import("../src/lib/sse");
  const keys: string[] = [];
  t.mock.method(globalThis, "fetch", async (_url: any, init: RequestInit) => {
    keys.push(new Headers(init.headers).get("Idempotency-Key")!);
    if (keys.length === 1) return new Response(JSON.stringify({ error: { code: "ai_unavailable", message_vi: "Thử lại" } }), { status: 503 });
    return completed();
  });
  await assert.rejects(postSSE("/chat/sessions/1/messages", { text: "Nguồn nào?" }, () => {}));
  await retryPendingTurn(() => {});
  assert.equal(keys[0], keys[1]);
});
