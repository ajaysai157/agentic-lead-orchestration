import React, { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { api, getAdminApiKey, setAdminApiKey } from '../api/client';
import ErrorBanner from '../components/ErrorBanner';

export default function SettingsPage() {
  const [settings, setSettings] = useState(null);
  const [health, setHealth] = useState(null);
  const [errorJobs, setErrorJobs] = useState([]);
  const [apiKeyInput, setApiKeyInput] = useState(getAdminApiKey());
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [s, h] = await Promise.all([api.getSettings(), api.health()]);
      setSettings(s);
      setHealth(h);
      try {
        const jobs = await api.getErrorQueue();
        setErrorJobs(jobs);
      } catch {
        setErrorJobs([]);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      setAdminApiKey(apiKeyInput);
      const updated = await api.patchSettings({
        active_prompt_version: settings.active_prompt_version,
        llm_provider: settings.llm_provider,
        allow_fallback_provider: settings.allow_fallback_provider,
        hot_threshold: Number(settings.hot_threshold),
        warm_threshold: Number(settings.warm_threshold),
        min_confidence_threshold: Number(settings.min_confidence_threshold),
        max_clarification_rounds: Number(settings.max_clarification_rounds),
        max_follow_ups: Number(settings.max_follow_ups),
      });
      setSettings(updated);
      setSuccess('Configuration saved cleanly.');
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  if (loading || !settings) return <p style={{ color: 'var(--text-muted)' }}>Loading configuration...</p>;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">System Settings &amp; Guardrails</h1>
          <p className="page-sub">
            Configure LLM provider, prompt versions, deterministic scoring thresholds, follow-up caps, and operator auth.
          </p>
        </div>
      </div>

      <ErrorBanner error={error} success={success} onDismiss={() => { setError(''); setSuccess(''); }} />

      <div className="grid-2" style={{ marginBottom: 16 }}>
        <form className="card" onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="card-title">Runtime Policy &amp; Model Settings</div>
          <div className="form-grid">
            <div className="field">
              <label>LLM Provider</label>
              <select
                className="select"
                value={settings.llm_provider}
                onChange={(e) => setSettings({ ...settings, llm_provider: e.target.value })}
              >
                <option value="ollama">ollama (qwen3:4b)</option>
                <option value="deterministic">deterministic</option>
                <option value="openai_compatible">openai_compatible</option>
              </select>
            </div>
            <div className="field">
              <label>Active Prompt Version</label>
              <select
                className="select"
                value={settings.active_prompt_version}
                onChange={(e) => setSettings({ ...settings, active_prompt_version: e.target.value })}
              >
                <option value="v2">v2 (Evidence-Strict)</option>
                <option value="v1">v1 (Baseline)</option>
              </select>
            </div>
            <div className="field">
              <label>HOT Score Threshold</label>
              <input
                type="number"
                className="input"
                value={settings.hot_threshold}
                onChange={(e) => setSettings({ ...settings, hot_threshold: e.target.value })}
              />
            </div>
            <div className="field">
              <label>WARM Score Threshold</label>
              <input
                type="number"
                className="input"
                value={settings.warm_threshold}
                onChange={(e) => setSettings({ ...settings, warm_threshold: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Min Confidence Threshold (0–1)</label>
              <input
                type="number"
                step="0.05"
                min="0.1"
                max="0.95"
                className="input"
                value={settings.min_confidence_threshold}
                onChange={(e) => setSettings({ ...settings, min_confidence_threshold: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Max Clarification Rounds</label>
              <input
                type="number"
                className="input"
                value={settings.max_clarification_rounds}
                onChange={(e) => setSettings({ ...settings, max_clarification_rounds: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Max Automated Follow-ups</label>
              <input
                type="number"
                className="input"
                value={settings.max_follow_ups}
                onChange={(e) => setSettings({ ...settings, max_follow_ups: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Fallback When Ollama Offline</label>
              <select
                className="select"
                value={String(settings.allow_fallback_provider)}
                onChange={(e) => setSettings({ ...settings, allow_fallback_provider: e.target.value === 'true' })}
              >
                <option value="true">Enabled (Deterministic Fallback)</option>
                <option value="false">Disabled (Fail Safe to Error Queue)</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label>Operator X-API-Key (used for Admin &amp; Human Review actions)</label>
            <input
              type="password"
              className="input mono"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            <Save size={14} /> {saving ? 'Saving...' : 'Save Configuration'}
          </button>
        </form>

        <div className="card">
          <div className="card-title">Integration &amp; Environment Status</div>
          <table>
            <tbody>
              <tr>
                <td>Ollama Endpoint</td>
                <td className="mono">{settings.ollama_base_url}</td>
              </tr>
              <tr>
                <td>Primary Model</td>
                <td className="mono">{settings.ollama_model}</td>
              </tr>
              <tr>
                <td>Ollama Reachable</td>
                <td>{health?.ollama_reachable ? 'Yes' : 'No (using safe fallback / fail-safe)'}</td>
              </tr>
              <tr>
                <td>Communication Adapter</td>
                <td className="mono">{settings.communication_adapter} (simulated by default)</td>
              </tr>
              <tr>
                <td>Calendar Integration</td>
                <td className="mono">{settings.calendar_provider} (never invents slots)</td>
              </tr>
              <tr>
                <td>Webhook Signature Required</td>
                <td>{String(settings.require_webhook_signature)}</td>
              </tr>
              <tr>
                <td>Follow-up Cooldown</td>
                <td className="mono">{settings.follow_up_cooldown_minutes} min</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-title">Error &amp; Dead-Letter Queue ({errorJobs.length})</div>
        {errorJobs.length === 0 ? (
          <p style={{ color: 'var(--text-muted)' }}>No failed or dead-letter jobs recorded.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Job Type</th>
                <th>Status</th>
                <th>Attempts</th>
                <th>Last Error</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {errorJobs.map((job) => (
                <tr key={job.id}>
                  <td className="mono">{job.job_type}</td>
                  <td>{job.status}</td>
                  <td className="mono">{job.attempts}/{job.max_attempts}</td>
                  <td>{job.last_error}</td>
                  <td className="mono">{new Date(job.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
