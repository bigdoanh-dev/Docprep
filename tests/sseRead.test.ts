import assert from "node:assert/strict";
import { test } from "node:test";
import { STREAM_BROKEN, readEvents } from "../src/lib/sseRead.ts";

const bytes = (s: string) => new TextEncoder().encode(s);

function reader(chunks: (string | Error)[]) {
  let i = 0;
  return {
    read: async (): Promise<{ value?: Uint8Array; done: boolean }> => {
      if (i >= chunks.length) return { done: true };
      const next = chunks[i++];
      if (next instanceof Error) throw next;
      return { value: bytes(next), done: false };
    },
  };
}

test("events are read across chunk boundaries", async () => {
  const seen: [string, unknown][] = [];
  await readEvents(
    reader([
      'event: step\ndata: {"id":"s1"}\n',
      '\nevent: final\ndata: {"state":"answered"}\n\n',
    ]),
    (event, data) => seen.push([event, data]),
  );
  assert.deepEqual(seen, [
    ["step", { id: "s1" }],
    ["final", { state: "answered" }],
  ]);
});

test("a connection that drops half-way says so in Vietnamese, after what did arrive", async () => {
  const seen: string[] = [];
  await assert.rejects(
    readEvents(
      reader([
        'event: step\ndata: {"id":"s1"}\n\n',
        new TypeError("network error"),
      ]),
      (event) => seen.push(event),
    ),
    (e: Error) => e.message === STREAM_BROKEN,
  );
  assert.deepEqual(seen, ["step"]);
  assert.equal(
    STREAM_BROKEN,
    "Mất kết nối với máy chủ giữa chừng. Vui lòng thử lại.",
  );
});


test('duplicate and out of order IDs cannot overwrite a newer or terminal result', async () => {
  const seen: string[]=[];
  await readEvents(reader([
    'id: 2-0\nevent: status\ndata: {}\n\nid: 2-0\nevent: status\ndata: {}\n\n',
    'id: 1-0\nevent: status\ndata: {}\n\nid: 3-0\nevent: answer\ndata: {}\n\n',
    'id: 4-0\nevent: final\ndata: {}\n\nid: 5-0\nevent: answer\ndata: {}\n\n',
  ]),(event)=>seen.push(event));
  assert.deepEqual(seen,['status','answer','final']);
});
