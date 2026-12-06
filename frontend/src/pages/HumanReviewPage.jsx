import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import ErrorBanner from '../components/ErrorBanner';
import { StatusBadge } from '../components/StatusBadge';

export default function HumanReviewPage({ onOpenLead, onTasksChanged }) {
  const [tasks, setTasks] = useState([]);
  const [filterStatus, setFilterStatus] = useState('OPEN');
  const [ownerDrafts, setOwnerDrafts] = useState({});
  const [notesDrafts, setNotesDrafts] = useState({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const rows = await api.listReviewTasks(filterStatus);
      setTasks(Array.isArray(rows) ? rows : []);
      if (onTasksChanged) onTasksChanged();
    } catch (err) {
      setError(err?.message || 'Failed to load human review tasks.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [filterStatus]);

  async function handleAssign(taskId) {
    const owner = (ownerDrafts[taskId] || '').trim();
    if (!owner) return;
    setBusyId(taskId);
    setError('');
    try {
      await api.assignReviewTask(taskId, owner);
      setSuccess(`Assigned task to ${owner}`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId('');
    }
  }

  async function handleDecision(taskId, decision) {
    setBusyId(taskId);
    setError('');
    try {
      await api.decideReviewTask(taskId, {
        decision,
        resolved_by: 'human_operator',
        notes: notesDrafts[taskId] || '',
      });
      setSuccess(`Decision ${decision} applied.`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId('');
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Human Handover Queue</h1>
          <p className="page-sub">
            Review sensitive escalations, low-confidence leads, and booking confirmations.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <select className="select" style={{ width: 140 }} value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
            <option value="OPEN">OPEN Only</option>
            <option value="">All Tasks</option>
          </select>
          <button type="button" className="btn" onClick={load} disabled={loading}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      <ErrorBanner error={error} success={success} onDismiss={() => { setError(''); setSuccess(''); }} />

      {loading ? (
        <p style={{ color: 'var(--text-muted)' }}>Loading review tasks...</p>
      ) : tasks.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, color: 'var(--text-muted)' }}>No review tasks in this view.</p>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {tasks.map((task) => (
            <div key={task.id} className="card">
              <div className="card-title">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <StatusBadge value={task.status} />
                  <span className="badge badge-neutral">{task.trigger_type}</span>
                  <span>Lead: <strong className="mono">{task.lead_id.slice(0, 8)}</strong></span>
                </div>
                <button type="button" className="btn" onClick={() => onOpenLead(task.lead_id)}>
                  Inspect Full Lead Context
                </button>
              </div>

              <p style={{ margin: '0 0 10px' }}><strong>Handover Reason:</strong> {task.reason}</p>
              <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 10 }}>
                Score Snapshot: <strong>{task.score_snapshot ?? '—'}/100</strong> ·
                Confidence: <strong>{task.confidence_snapshot !== null ? `${Math.round(task.confidence_snapshot * 100)}%` : '—'}</strong> ·
                Recommended Action: <strong>{task.recommended_action}</strong> ·
                Owner: <strong>{task.assigned_owner || 'Unassigned'}</strong>
              </div>

              {task.status === 'OPEN' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    <input
                      className="input"
                      style={{ maxWidth: 220 }}
                      placeholder="Assign owner (e.g. Riya)"
                      value={ownerDrafts[task.id] ?? task.assigned_owner ?? ''}
                      onChange={(e) => setOwnerDrafts({ ...ownerDrafts, [task.id]: e.target.value })}
                    />
                    <button type="button" className="btn" onClick={() => handleAssign(task.id)} disabled={busyId === task.id}>
                      Assign Owner
                    </button>
                    <input
                      className="input"
                      style={{ flex: '1 1 240px' }}
                      placeholder="Decision notes (auditable)..."
                      value={notesDrafts[task.id] || ''}
                      onChange={(e) => setNotesDrafts({ ...notesDrafts, [task.id]: e.target.value })}
                    />
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    <button type="button" className="btn btn-primary" onClick={() => handleDecision(task.id, 'APPROVE_BOOKING')} disabled={busyId === task.id}>
                      Approve Booking
                    </button>
                    <button type="button" className="btn" onClick={() => handleDecision(task.id, 'APPROVE_FOLLOW_UP')} disabled={busyId === task.id}>
                      Approve Follow-Up
                    </button>
                    <button type="button" className="btn" onClick={() => handleDecision(task.id, 'REQUALIFY')} disabled={busyId === task.id}>
                      Send Back to Qualification
                    </button>
                    <button type="button" className="btn btn-danger" onClick={() => handleDecision(task.id, 'REJECT_CLOSE')} disabled={busyId === task.id}>
                      Reject &amp; Close
                    </button>
                  </div>
                </div>
              ) : (
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  Resolved by <strong>{task.resolved_by}</strong> — {task.decision_notes || 'No notes'}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
