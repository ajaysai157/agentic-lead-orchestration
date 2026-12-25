export function resolveApiBase(rawBase) {
  const trimmed = (rawBase || '').trim().replace(/\/+$/, '');
  if (!trimmed) {
    return '/api/v1';
  }
  return trimmed.endsWith('/api/v1') ? trimmed : `${trimmed}/api/v1`;
}

const RAW_VITE_API_BASE_URL =
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_API_BASE_URL
    : '';

const API_BASE = resolveApiBase(RAW_VITE_API_BASE_URL);

const STORAGE_KEY = 'prewise_admin_api_key';
const WEBHOOK_SECRET_KEY = 'prewise_webhook_secret';

export function getAdminApiKey() {
  if (typeof localStorage === 'undefined') return 'dev-admin-key-change-me';
  return localStorage.getItem(STORAGE_KEY) || 'dev-admin-key-change-me';
}

export function setAdminApiKey(key) {
  if (typeof localStorage === 'undefined') return;
  localStorage.setItem(STORAGE_KEY, key);
}

export function getWebhookSecret() {
  if (typeof localStorage === 'undefined') return '';
  return localStorage.getItem(WEBHOOK_SECRET_KEY) || '';
}

export function setWebhookSecret(secret) {
  if (typeof localStorage === 'undefined') return;
  localStorage.setItem(WEBHOOK_SECRET_KEY, secret);
}

async function request(path, options = {}) {
  const { auth = false, headers = {}, ...rest } = options;
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const finalHeaders = {
    'Content-Type': 'application/json',
    ...headers,
  };
  if (auth) {
    finalHeaders['X-API-Key'] = getAdminApiKey();
  }

  let resp;
  try {
    resp = await fetch(`${API_BASE}${normalizedPath}`, {
      headers: finalHeaders,
      ...rest,
    });
  } catch (networkErr) {
    throw new Error(
      `Network error reaching backend (${API_BASE}${normalizedPath}): ${networkErr?.message || 'request blocked or server unreachable'}`
    );
  }

  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    const message = data?.detail || `Request failed (${resp.status})`;
    const err = new Error(typeof message === 'string' ? message : JSON.stringify(message));
    err.status = resp.status;
    throw err;
  }
  return data;
}

export const api = {
  health: () => request('/health'),
  overview: () => request('/overview'),
  listLeads: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, v);
    });
    return request(`/leads?${qs.toString()}`);
  },
  getLead: (id) => request(`/leads/${id}`),
  getLeadActivity: (id) => request(`/leads/${id}/activity`),
  getLeadQualifications: (id) => request(`/leads/${id}/qualification`),
  getLeadScoring: (id) => request(`/leads/${id}/scoring`),
  getLeadConversations: (id) => request(`/leads/${id}/conversations`),
  submitWebsiteLead: (payload) =>
    request('/leads', { method: 'POST', body: JSON.stringify(payload) }),
  submitInstagramWebhook: (payload, secret) =>
    request('/webhooks/instagram', {
      method: 'POST',
      headers: secret ? { 'X-Webhook-Secret': secret } : {},
      body: JSON.stringify(payload),
    }),
  sendReply: (leadId, body) =>
    request(`/leads/${leadId}/reply`, { method: 'POST', body: JSON.stringify(body) }),
  triggerClarificationTimeout: (leadId) =>
    request(`/leads/${leadId}/clarification-timeout`, { method: 'POST', auth: true }),
  updateOwner: (leadId, owner) =>
    request(`/leads/${leadId}/owner`, { method: 'PATCH', auth: true, body: JSON.stringify({ owner }) }),
  optOutLead: (leadId, reason) =>
    request(`/leads/${leadId}/opt-out`, { method: 'POST', body: JSON.stringify({ reason }) }),
  closeLead: (leadId, reason) =>
    request(`/leads/${leadId}/close`, { method: 'POST', auth: true, body: JSON.stringify({ reason }) }),
  listReviewTasks: (status) =>
    request(`/review-tasks${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  assignReviewTask: (taskId, owner) =>
    request(`/review-tasks/${taskId}/assign`, { method: 'PATCH', auth: true, body: JSON.stringify({ owner }) }),
  decideReviewTask: (taskId, payload) =>
    request(`/review-tasks/${taskId}/decision`, { method: 'POST', auth: true, body: JSON.stringify(payload) }),
  listEvaluations: () => request('/evaluations'),
  runEvaluations: (payload) =>
    request('/evaluations/run', { method: 'POST', auth: true, body: JSON.stringify(payload) }),
  getEvaluationReport: (runId) => request(`/evaluations/${runId}`),
  getSettings: () => request('/settings'),
  patchSettings: (payload) =>
    request('/settings', { method: 'PATCH', auth: true, body: JSON.stringify(payload) }),
  getErrorQueue: () => request('/error-queue', { auth: true }),
};
