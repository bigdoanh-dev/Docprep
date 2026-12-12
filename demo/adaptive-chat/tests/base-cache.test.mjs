import test from 'node:test';
import assert from 'node:assert/strict';
import { VerifiedBaseCache, baseCacheKey } from '../base-cache.mjs';

const base = { state: 'answered', claims: [{ text: 'verified' }], citations: [{ quote: 'exact source' }], passages: [{ text: 'source' }] };

test('cache copies sources on storage and retrieval, uses LRU capacity and absolute TTL', () => {
  let now = 100;
  const cache = new VerifiedBaseCache({ maxEntries: 2, ttlMs: 100, now: () => now });
  const original = structuredClone(base);
  cache.set('a', original);
  original.citations[0].quote = 'corrupted';
  cache.set('b', base);
  const first = cache.get('a');
  assert.equal(first.base.citations[0].quote, 'exact source');
  first.base.passages[0].text = 'corrupted';
  assert.equal(cache.get('a').base.passages[0].text, 'source');
  cache.set('c', base);
  assert.equal(cache.get('b'), null, 'least recently used entry is evicted');
  now = 199;
  assert.equal(cache.get('a').ageMs, 99);
  now = 200;
  assert.equal(cache.get('a'), null, 'reading does not extend the verification lifetime');
});

test('refusals, insufficient answers and empty claims are not cacheable', () => {
  const cache = new VerifiedBaseCache();
  for (const value of [{ ...base, state: 'declined' }, { ...base, state: 'insufficient_evidence' }, { ...base, claims: [] }]) {
    cache.set('key', value);
    assert.equal(cache.get('key'), null);
  }
});

test('cache keys require server-owned model identity and ignore only presentation choices', () => {
  const input = { question: 'Q?', topicId: 'topic' };
  const deps = { corpus: [{ text: 'source' }], prompts: { check: 'check', answer: 'answer' }, modelIdentity: { model: 'qwen', url: 'http://localhost' } };
  assert.equal(baseCacheKey(input, { ...deps, modelIdentity: undefined }), null);
  assert.equal(baseCacheKey(input, deps), baseCacheKey({ ...input, compare: ['B5'], profileKind: 'mock_exam', preference: 'detail', profiles: { changed: true } },
    { ...deps, prompts: { answer: 'answer', check: 'check' } }));
});
