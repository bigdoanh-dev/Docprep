import { getActor } from "../app/identity";
import { ApiError, toApiError } from "./api";
import { session } from "./client";
import { demoStream } from "./demo/store";
import { readEvents, STREAM_BROKEN } from "./sseRead";
import { minimiseText } from "./privacy";
import { newClientMessageId } from "./keys";

type Listener = (event: string, data: any) => void;
type Pending = {
  path: string;
  key: string;
  body: unknown;
  turnId?: string;
  cursor?: string;
};
export type TurnSnapshot = {
  turn_id: string;
  kind: string;
  session_id: number | null;
  turn_status: string;
  result: { answer: any; final: any } | null;
  error: { code: string; message_vi: string } | null;
};
const storageKey = () => `docprep:pending-ai:${getActor()?.id ?? "anonymous"}`;
const save = (value: Pending | null) => {
  try {
    if (value) sessionStorage.setItem(storageKey(), JSON.stringify(value));
    else sessionStorage.removeItem(storageKey());
  } catch {
    /* Server discovery also works without storage. */
  }
};
const pending = (): Pending | null => {
  try {
    return JSON.parse(sessionStorage.getItem(storageKey()) ?? "null");
  } catch {
    return null;
  }
};
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function snapshot(id: string): Promise<TurnSnapshot> {
  const res = await session.fetch(
    `/api/v1/chat/turns/${encodeURIComponent(id)}`,
  );
  if (!res.ok) throw await toApiError(res);
  return res.json();
}

async function consume(
  res: Response,
  saved: Pending,
  onEvent: Listener,
): Promise<boolean> {
  if (!res.ok || !res.body) throw await toApiError(res);
  saved.turnId = res.headers.get("X-Turn-ID") ?? saved.turnId;
  save(saved);
  let final = false;
  const reader = res.body.getReader();
  try {
    await readEvents(reader, (event, data, id) => {
      if (id) {
        const parts = (value: string) => value.split('-').map(BigInt);
        if (saved.cursor) {
          const a = parts(id), b = parts(saved.cursor);
          if (a[0] < b[0] || (a[0] === b[0] && a[1] <= b[1])) return;
        }
        saved.cursor = id;
        save(saved);
      }
      if (event === "final") {
        final = true;
        save(null);
      }
      onEvent(event, data);
      if (event === "final" && data.error)
        throw new ApiError(503, data.error.code, data.error.message_vi);
    });
  } finally {
    reader.releaseLock();
  }
  return final;
}

export async function resumeTurn(
  id: string,
  onEvent: Listener,
  signal?: AbortSignal,
): Promise<void> {
  const saved: Pending =
    pending()?.turnId === id
      ? pending()!
      : { path: "", key: "", body: {}, turnId: id };
  for (let attempt = 0; attempt < 4; attempt++) {
    if (signal?.aborted) return;
    try {
      // Snapshot closes the crash-after-commit/before-stream window independently of Redis.
      const current = await snapshot(id);
      if (current.turn_status === 'completed' && current.result) {
        onEvent('answer',current.result.answer);
        onEvent('final',current.result.final);
        save(null);
        return;
      }
      if (!['queued','running'].includes(current.turn_status)) {
        save(null);
        onEvent('final',{turn_id:id,turn_status:current.turn_status,state:null,message_id:null,error:current.error});
        throw new ApiError(503,current.error?.code ?? 'ai_failed',current.error?.message_vi ?? STREAM_BROKEN);
      }
      const headers: Record<string, string> = {};
      if (saved.cursor) headers["Last-Event-ID"] = saved.cursor;
      const res = await session.fetch(`/api/v1/chat/turns/${id}/events`, {
        headers,
        signal,
      });
      if (res.status === 410) {
        const current = await snapshot(id);
        saved.cursor = undefined;
        if (current.result) {
          onEvent("answer", current.result.answer);
          onEvent("final", current.result.final);
          save(null);
          return;
        }
        if (!["queued", "running"].includes(current.turn_status)) {
          save(null);
          throw new ApiError(
            503,
            current.error?.code ?? "ai_failed",
            current.error?.message_vi ?? STREAM_BROKEN,
          );
        }
        save(saved);
        continue;
      }
      if (await consume(res, saved, onEvent)) return;
    } catch (error) {
      if (signal?.aborted) return;
      if (
        error instanceof ApiError &&
        error.status > 0 &&
        error.status !== 502 &&
        error.status !== 504 &&
        error.code !== "ai_unavailable"
      )
        throw error;
      if (attempt === 3) throw error;
    }
    await pause(500 * (attempt + 1));
  }
  throw new ApiError(0, "network", STREAM_BROKEN);
}

export async function activeSessionTurn(
  sessionId: number,
): Promise<TurnSnapshot | null> {
  if (getActor()?.mode === "demo") return null;
  const res = await session.fetch("/api/v1/chat/turns/active");
  if (res.status === 404) return null; // Alpha compatibility
  if (!res.ok) throw await toApiError(res);
  const { item } = (await res.json()) as { item: TurnSnapshot | null };
  return item?.kind === "chat" && item.session_id === sessionId ? item : null;
}

export async function cancelTurn(id: string): Promise<void> {
  const res = await session.fetch(`/api/v1/chat/turns/${id}`, {
    method: "DELETE",
  });
  if (!res.ok) throw await toApiError(res);
  save(null);
}

// EventSource only does GET, so the POST streams (chat, tutor) are read from the fetch body.
export async function postSSE(
  path: string,
  body: unknown,
  onEvent: (event: string, data: any) => void,
  requestId: string = newClientMessageId(),
): Promise<void> {
  if (getActor()?.mode === "demo") {
    await demoStream(path, body, onEvent);
    return;
  }
  const isMessage = /\/chat\/sessions\/\d+\/messages$/.test(path);
  const safeBody =
    body && typeof body === "object" && "text" in body
      ? { ...body, text: minimiseText(String(body.text)), ...(isMessage ? { client_message_id: requestId } : {}) }
      : body;
  const old = pending();
  const saved: Pending =
    old?.path === path && old.key === requestId
      ? old
      : { path, key: requestId, body: safeBody };
  save(saved);
  if (saved.turnId) return resumeTurn(saved.turnId, onEvent);
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const res = await session.fetch(`/api/v1${path}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": saved.key,
        },
        body: JSON.stringify(safeBody ?? {}),
      });
      if (await consume(res, saved, onEvent)) return;
      if (saved.turnId) return resumeTurn(saved.turnId, onEvent);
      throw new ApiError(0, "network", STREAM_BROKEN);
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.code === "chat_turn_pending" &&
        attempt < 2
      ) {
        await pause(500 * (attempt + 1));
        continue;
      }
      if (error instanceof ApiError && error.status > 0) throw error;
      if (saved.turnId) return resumeTurn(saved.turnId, onEvent);
      if (attempt === 2) throw new ApiError(0, "network", STREAM_BROKEN);
      await pause(500 * (attempt + 1));
    }
  }
}

/** Explicit retry of a saved logical request; a new send never infers identity from text. */
export async function retryPendingTurn(onEvent: Listener): Promise<void> {
  const saved = pending();
  if (!saved?.path) throw new Error("Không có yêu cầu đang chờ để gửi lại.");
  return postSSE(saved.path, saved.body, onEvent, saved.key);
}
