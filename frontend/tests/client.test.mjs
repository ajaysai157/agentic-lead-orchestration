import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal localStorage polyfill for Node test environment
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

import { api, resolveApiBase } from '../src/api/client.js';

test('resolveApiBase normalizes empty, root, and /api/v1 URLs without duplication', () => {
  assert.equal(resolveApiBase(undefined), '/api/v1');
  assert.equal(resolveApiBase(''), '/api/v1');
  assert.equal(resolveApiBase('   '), '/api/v1');
  assert.equal(
    resolveApiBase('https://agentic-lead-orchestration.onrender.com'),
    'https://agentic-lead-orchestration.onrender.com/api/v1'
  );
  assert.equal(
    resolveApiBase('https://agentic-lead-orchestration.onrender.com/'),
    'https://agentic-lead-orchestration.onrender.com/api/v1'
  );
  assert.equal(
    resolveApiBase('https://agentic-lead-orchestration.onrender.com/api/v1'),
    'https://agentic-lead-orchestration.onrender.com/api/v1'
  );
  assert.equal(
    resolveApiBase('https://agentic-lead-orchestration.onrender.com/api/v1/'),
    'https://agentic-lead-orchestration.onrender.com/api/v1'
  );
});

test('api client calls exact /api/v1 routes and handles errors safely', async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return {
      ok: true,
      status: 200,
      text: async () => JSON.stringify({ status: 'healthy', database_ok: true }),
    };
  };

  const health = await api.health();
  assert.equal(health.status, 'healthy');
  await api.overview();
  await api.listReviewTasks('OPEN');

  assert.deepEqual(
    calls.map((c) => c.url),
    [
      '/api/v1/health',
      '/api/v1/overview',
      '/api/v1/review-tasks?status=OPEN',
    ]
  );

  // HTTP error with non-JSON body
  globalThis.fetch = async () => ({
    ok: false,
    status: 502,
    text: async () => 'Bad Gateway',
  });
  await assert.rejects(() => api.overview(), /Bad Gateway/);

  // Network failure
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch');
  };
  await assert.rejects(() => api.health(), /Network error reaching backend/);
});
