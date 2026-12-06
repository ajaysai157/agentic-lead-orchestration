import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import MetricCard from '../components/MetricCard';
import ErrorBanner from '../components/ErrorBanner';
import { StatusBadge } from '../components/StatusBadge';

export default function OverviewPage({ onOpenLead, onNavigate }) {
  const [overview, setOverview] = useState(null);
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [ov, hl] = await Promise.all([api.overview(), api.health()]);
      setOverview(ov && typeof ov === 'object' ? ov : {});
      setHealth(hl && typeof hl === 'object' ? hl : null);
    } catch (err) {
      setError(err?.message || 'Failed to load operations overview.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const classDist = overview?.classification_distribution || {};
  const sourceDist = overview?.source_distribution || {};
  const statusDist = overview?.status_distribution || {};
  const total = overview?.total_leads || 0;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Operations Overview</h1>
          <p className="page-sub">
            Live CRM metrics, lead distribution, processing health, and audit stream.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn" onClick={load} disabled={loading}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate('ingest')}>
            Simulate New Lead
          </button>
        </div>
      </div>

      <ErrorBanner error={error} onDismiss={() => setError('')} />

      <div className="grid-4" style={{ marginBottom: 18 }}>
        <MetricCard label="Total Leads" value={loading ? '—' : total} hint="Unique deduplicated CRM profiles" />
        <MetricCard
          label="HOT / WARM / COLD"
          value={
            loading
              ? '—'
              : `${classDist.HOT || 0} / ${classDist.WARM || 0} / ${classDist.COLD || 0}`
          }
          hint={`Unscored: ${classDist.UNSCORED || 0}`}
        />
        <MetricCard
          label="Open Human Reviews"
          value={loading ? '—' : overview?.open_human_reviews ?? 0}
          hint="Sensitive, low-confidence, or booking confirmation"
        />
        <MetricCard
          label="Processing Health"
          value={health?.status === 'healthy' ? 'Healthy' : health ? 'Degraded' : '—'}
          hint={`Open error jobs: ${health?.open_error_jobs ?? 0} · LLM: ${health?.llm_provider || '—'}`}
        />
      </div>

      <div className="grid-2" style={{ marginBottom: 18 }}>
        <div className="card">
          <div className="card-title">
            <span>Lead Sources & Statuses</span>
          </div>
          {total === 0 ? (
            <p style={{ color: 'var(--text-muted)' }}>
              No leads ingested yet. Use <strong>Ingestion &amp; Simulator</strong> to submit a website or Instagram enquiry.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div>
                <div className="metric-label" style={{ marginBottom: 6 }}>Sources</div>
                {Object.entries(sourceDist).map(([src, count]) => (
                  <div key={src} style={{ marginBottom: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                      <span style={{ textTransform: 'capitalize' }}>{src}</span>
                      <strong>{count}</strong>
                    </div>
                    <div className="bar-track">
                      <div className="bar-fill" style={{ width: `${Math.round((count / total) * 100)}%` }} />
                    </div>
                  </div>
                ))}
              </div>

              <div>
                <div className="metric-label" style={{ marginBottom: 6 }}>Pipeline Statuses</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {Object.entries(statusDist).map(([st, count]) => (
                    <div key={st} style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'var(--surface-muted)', padding: '4px 10px', borderRadius: 8 }}>
                      <StatusBadge value={st} />
                      <strong>{count}</strong>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Environment & Adapter Status</span>
          </div>
          <table>
            <tbody>
              <tr>
                <td>Database</td>
                <td><StatusBadge value={health?.database_ok ? 'DELIVERED' : 'FAILED'} /></td>
              </tr>
              <tr>
                <td>Primary LLM Provider</td>
                <td className="mono">{health?.llm_provider || '—'}</td>
              </tr>
              <tr>
                <td>Ollama Local Server</td>
                <td>{health?.ollama_reachable ? `Online (${(health?.ollama_models || []).join(', ') || 'no models'})` : 'Unreachable — safe fallback active'}</td>
              </tr>
              <tr>
                <td>Communication Adapter</td>
                <td className="mono">{health?.communication_adapter || 'simulated'}</td>
              </tr>
              <tr>
                <td>Open Error Queue Jobs</td>
                <td><strong>{health?.open_error_jobs ?? 0}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>Recent Workflow Activity</span>
        </div>
        {!overview?.recent_activity?.length ? (
          <p style={{ color: 'var(--text-muted)' }}>No activity recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Event</th>
                  <th>Summary</th>
                  <th>Actor</th>
                  <th>Lead</th>
                </tr>
              </thead>
              <tbody>
                {overview.recent_activity.map((ev) => (
                  <tr key={ev.id}>
                    <td className="mono">{new Date(ev.created_at).toLocaleString()}</td>
                    <td><span className="badge badge-neutral">{ev.event_type}</span></td>
                    <td>{ev.summary}</td>
                    <td className="mono">{ev.actor}</td>
                    <td>
                      {ev.lead_id ? (
                        <button
                          type="button"
                          className="btn"
                          style={{ padding: '3px 8px', fontSize: 12 }}
                          onClick={() => onOpenLead(ev.lead_id)}
                        >
                          Inspect
                        </button>
                      ) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
