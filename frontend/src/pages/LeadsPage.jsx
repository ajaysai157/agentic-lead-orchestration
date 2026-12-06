import React, { useEffect, useState } from 'react';
import { RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';
import ErrorBanner from '../components/ErrorBanner';
import { ClassificationBadge, StatusBadge } from '../components/StatusBadge';

export default function LeadsPage({ onOpenLead }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [classification, setClassification] = useState('');
  const [source, setSource] = useState('');
  const [sortBy, setSortBy] = useState('updated_at');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const res = await api.listLeads({
        q,
        status,
        classification,
        source,
        sort_by: sortBy,
        sort_dir: 'desc',
        limit: 50,
      });
      setData({
        items: Array.isArray(res?.items) ? res.items : [],
        total: typeof res?.total === 'number' ? res.total : 0,
      });
    } catch (err) {
      setError(err?.message || 'Failed to load leads.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [status, classification, source, sortBy]);

  function handleSearch(e) {
    e.preventDefault();
    load();
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Lead CRM</h1>
          <p className="page-sub">
            Search, filter, and inspect deduplicated leads, scores, heuristic confidence, and statuses.
          </p>
        </div>
        <button type="button" className="btn" onClick={load} disabled={loading}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <ErrorBanner error={error} onDismiss={() => setError('')} />

      <div className="card" style={{ marginBottom: 16 }}>
        <form onSubmit={handleSearch} style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <div style={{ flex: '1 1 220px' }}>
            <input
              className="input"
              placeholder="Search name, email, company, phone..."
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <select className="select" style={{ width: 150 }} value={classification} onChange={(e) => setClassification(e.target.value)}>
            <option value="">All Tiers</option>
            <option value="HOT">HOT</option>
            <option value="WARM">WARM</option>
            <option value="COLD">COLD</option>
          </select>
          <select className="select" style={{ width: 185 }} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All Statuses</option>
            <option value="NEW">NEW</option>
            <option value="AWAITING_CLARIFICATION">AWAITING_CLARIFICATION</option>
            <option value="BOOKING_IN_PROGRESS">BOOKING_IN_PROGRESS</option>
            <option value="FOLLOW_UP_SENT">FOLLOW_UP_SENT</option>
            <option value="HANDED_OVER">HANDED_OVER</option>
            <option value="NURTURE">NURTURE</option>
            <option value="OPTED_OUT">OPTED_OUT</option>
            <option value="CLOSED">CLOSED</option>
            <option value="FAILED_REVIEW">FAILED_REVIEW</option>
          </select>
          <select className="select" style={{ width: 145 }} value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">All Sources</option>
            <option value="website">Website</option>
            <option value="instagram">Instagram</option>
          </select>
          <select className="select" style={{ width: 170 }} value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            <option value="updated_at">Sort: Last Updated</option>
            <option value="latest_score">Sort: Highest Score</option>
            <option value="latest_confidence">Sort: Confidence</option>
            <option value="created_at">Sort: Created</option>
          </select>
          <button type="submit" className="btn btn-primary">
            <Search size={14} /> Search
          </button>
        </form>
      </div>

      <div className="card">
        <div className="card-title">
          <span>Leads ({data.total})</span>
        </div>
        {loading ? (
          <p style={{ color: 'var(--text-muted)' }}>Loading leads...</p>
        ) : data.items.length === 0 ? (
          <p style={{ color: 'var(--text-muted)' }}>No leads match the current filters.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Lead</th>
                  <th>Source</th>
                  <th>Tier</th>
                  <th>Score</th>
                  <th>Confidence</th>
                  <th>Status</th>
                  <th>Follow-ups</th>
                  <th>Owner</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((lead) => (
                  <tr key={lead.id} className="clickable" onClick={() => onOpenLead(lead.id)}>
                    <td>
                      <strong>{lead.name || 'Unnamed Lead'}</strong>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {lead.company ? `${lead.company} · ` : ''}
                        {lead.email || lead.phone || lead.id.slice(0, 8)}
                      </div>
                    </td>
                    <td style={{ textTransform: 'capitalize' }}>{lead.primary_source}</td>
                    <td><ClassificationBadge value={lead.latest_classification} /></td>
                    <td className="mono">{lead.latest_score !== null ? `${lead.latest_score}/100` : '—'}</td>
                    <td className="mono">
                      {lead.latest_confidence !== null ? `${Math.round(lead.latest_confidence * 100)}%` : '—'}
                    </td>
                    <td><StatusBadge value={lead.status} /></td>
                    <td className="mono">{lead.follow_up_count}</td>
                    <td>{lead.owner || 'Unassigned'}</td>
                    <td className="mono">{new Date(lead.updated_at).toLocaleString()}</td>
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
