import { createHash } from 'node:crypto';

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') return Object.fromEntries(
    Object.keys(value).sort().map(key => [key, canonical(value[key])]),
  );
  return value;
}

export function baseCacheKey(input, { corpus, prompts, modelIdentity }) {
  if (!modelIdentity) return null; // Never share answers between unidentified providers.
  return createHash('sha256').update(JSON.stringify(canonical({
    version: 'verified-base-v1', question: input.question, topicId: input.topicId,
    topicLabel: input.topicLabel ?? '', history: input.history ?? [],
    corpus, prompts, modelIdentity,
  }))).digest('hex');
}

// Per-server, RAM-only cache. Preserve the complete verified base and exact sources.
export class VerifiedBaseCache {
  #entries = new Map();
  constructor({ maxEntries = 32, ttlMs = 15 * 60 * 1000, now = Date.now } = {}) {
    if (!Number.isInteger(maxEntries) || maxEntries < 1 || !Number.isFinite(ttlMs) || ttlMs <= 0) {
      throw new Error('Invalid base cache limits');
    }
    this.maxEntries = maxEntries;
    this.ttlMs = ttlMs;
    this.now = now;
  }
  get(key) {
    const entry = this.#entries.get(key);
    if (!entry) return null;
    const ageMs = this.now() - entry.createdAt;
    if (ageMs >= this.ttlMs) { this.#entries.delete(key); return null; }
    this.#entries.delete(key);
    this.#entries.set(key, entry);
    return { base: structuredClone(entry.base), ageMs };
  }
  set(key, base) {
    if (!key || base.state !== 'answered' || !base.claims?.length) return;
    const createdAt = this.now();
    for (const [id, entry] of this.#entries) if (createdAt - entry.createdAt >= this.ttlMs) this.#entries.delete(id);
    this.#entries.delete(key);
    this.#entries.set(key, { base: structuredClone(base), createdAt });
    while (this.#entries.size > this.maxEntries) this.#entries.delete(this.#entries.keys().next().value);
  }
}
