import React, { useEffect, useState } from 'react';
import { ArrowLeft, Send } from 'lucide-react';
import { api } from '../api/client';
import ErrorBanner from '../components/ErrorBanner';
import { ClassificationBadge, StatusBadge } from '../components/StatusBadge';

export default function LeadDetailPage({ leadId, onBack }) {
  const [lead, setLead] = useState(null);
  const [activity, setActivity] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [replyText, setReplyText] = useState('');
  const [ownerInput, setOwnerInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [detail, logs, convs] = await Promise.all([
        api.getLead(leadId),
        api.getLeadActivity(leadId),
        api.getLeadConversations(leadId),
      ]);
      setLead(detail);
      setOwnerInput(detail.owner || '');
      setActivity(logs);
      setConversations(convs);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (leadId) load();
  }, [leadId]);

  async function handleReply(e) {
    e.preventDefault();
    if (!replyText.trim()) return;
    setBusy(true);
    setError('');
    setSuccess('');
    try {
      const res = await api.sendReply(leadId, { message: replyText });
      setReplyText('');
      setSuccess(`Reply processed -> status: ${res.lead_status}, route: ${res.route_taken || 'updated'}`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerSave() {
    if (!ownerInput.trim()) return;
    setBusy(true);
    setError('');
    try {
      await api.updateOwner(leadId, ownerInput.trim());
      setSuccess(`Assigned owner to ${ownerInput.trim()}`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleOptOut() {
    setBusy(true);
    setError('');
    try {
      await api.optOutLead(leadId, 'Opted out via Lead Inspector');
      setSuccess('Opt-out recorded; all outbound messaging suppressed.');
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleClarificationTimeout() {
    setBusy(true);
    setError('');
    try {
      const res = await api.triggerClarificationTimeout(leadId);
      setSuccess(`Timeout evaluated conservatively -> ${res.classification || res.lead_status}`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleClose() {
    setBusy(true);
    setError('');
    try {
      await api.closeLead(leadId, 'Closed from Lead Inspector');
      setSuccess('Lead closed.');
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <p style={{ color: 'var(--text-muted)' }}>Loading lead record...</p>;
  if (!lead) return <ErrorBanner error={error || 'Lead not found.'} />;

  const qual = lead.latest_qualification;
  const scoring = lead.latest_scoring;

  return (
    <div>
      <div className="page-header">
        <div>
          <button type="button" className="btn" style={{ marginBottom: 8 }} onClick={onBack}>
            <ArrowLeft size={14} /> Back to Leads
          </button>
          <h1 className="page-title" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span>{lead.name || 'Unnamed Lead'}</span>
            <ClassificationBadge value={lead.latest_classification} />
            <StatusBadge value={lead.status} />
          </h1>
          <p className="page-sub mono">
            ID: {lead.id} · Source: {lead.primary_source} · Opted Out: {String(lead.opted_out)}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {lead.status === 'AWAITING_CLARIFICATION' ? (
            <button type="button" className="btn" onClick={handleClarificationTimeout} disabled={busy}>
              Simulate Clarification Timeout
            </button>
          ) : null}
          {!lead.opted_out ? (
            <button type="button" className="btn" onClick={handleOptOut} disabled={busy}>
              Record Opt-Out
            </button>
          ) : null}
          {lead.status !== 'CLOSED' && lead.status !== 'OPTED_OUT' ? (
            <button type="button" className="btn btn-danger" onClick={handleClose} disabled={busy}>
              Close Lead
            </button>
          ) : null}
        </div>
      </div>

      <ErrorBanner error={error} success={success} onDismiss={() => { setError(''); setSuccess(''); }} />

      <div className="grid-3" style={{ marginBottom: 16 }}>
        <div className="card">
          <div className="card-title">Contact & Identities</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
            <div><strong>Email:</strong> {lead.email || '—'}</div>
            <div><strong>Phone:</strong> {lead.phone || '—'}</div>
            <div><strong>Company:</strong> {lead.company || '—'}</div>
            <div><strong>Location:</strong> {lead.location || '—'}</div>
            <div><strong>Clarification Rounds:</strong> {lead.clarification_rounds}</div>
            <div><strong>Follow-ups Sent:</strong> {lead.follow_up_count}</div>
          </div>
          <div style={{ marginTop: 12 }}>
            <div className="metric-label" style={{ marginBottom: 6 }}>Linked Channel Identities</div>
            {lead.identities?.length ? (
              lead.identities.map((ident) => (
                <div key={ident.id} className="mono" style={{ fontSize: 12, marginBottom: 3 }}>
                  [{ident.source}] {ident.identity_type}: {ident.identity_value}
                </div>
              ))
            ) : (
              <span style={{ color: 'var(--text-muted)' }}>None linked</span>
            )}
          </div>
          <div style={{ marginTop: 12, display: 'flex', gap: 6 }}>
            <input
              className="input"
              placeholder="Assign owner..."
              value={ownerInput}
              onChange={(e) => setOwnerInput(e.target.value)}
            />
            <button type="button" className="btn" onClick={handleOwnerSave} disabled={busy}>
              Save
            </button>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Qualification Extraction</span>
            {qual ? <span className="badge badge-neutral">{qual.prompt_version}</span> : null}
          </div>
          {!qual ? (
            <p style={{ color: 'var(--text-muted)' }}>No qualification recorded.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
              <div><strong>Service Category:</strong> <span className="mono">{qual.service_category}</span></div>
              <div><strong>Intent:</strong> <span className="mono">{qual.intent}</span></div>
              <div><strong>Need:</strong> {qual.need || '—'}</div>
              <div>
                <strong>Budget:</strong>{' '}
                {qual.budget_amount !== null ? `${qual.budget_amount} ${qual.budget_currency || ''}` : qual.budget_raw || '—'}
              </div>
              <div><strong>Timeline:</strong> {qual.timeline || '—'} ({qual.timeline_urgency})</div>
              <div><strong>Decision Maker:</strong> {qual.decision_maker_role || '—'} ({String(qual.is_decision_maker)})</div>
              <div><strong>Language:</strong> {qual.language} · <strong>Completeness:</strong> {Math.round(qual.completeness_score * 100)}%</div>
              <div><strong>Missing Fields:</strong> {(qual.missing_information || []).join(', ') || 'None'}</div>
              <div><strong>Sensitive Flags:</strong> {(qual.sensitive_flags || []).join(', ') || 'None'}</div>
              <div><strong>Injection Detected:</strong> {qual.injection_detected ? 'YES (Blocked)' : 'No'}</div>
              <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                Model: {qual.model_provider} / {qual.model_name} {qual.repair_attempted ? '(repaired)' : ''}
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Score & Heuristic Confidence</span>
          </div>
          {!scoring ? (
            <p style={{ color: 'var(--text-muted)' }}>Not yet scored (awaiting clarification or handed over).</p>
          ) : (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 8 }}>
                <div>
                  <span style={{ fontSize: 28, fontWeight: 700 }}>{scoring.score}</span>
                  <span style={{ color: 'var(--text-muted)' }}>/100</span>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div className="metric-label">Heuristic Confidence</div>
                  <strong>{Math.round(scoring.confidence * 100)}%</strong>
                </div>
              </div>
              <p style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 0 }}>{scoring.reason}</p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {(scoring.signal_breakdown || []).map((sig) => (
                  <div key={sig.signal} style={{ fontSize: 12.5 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span>{sig.signal}</span>
                      <strong className="mono">{sig.points}/{sig.max_points}</strong>
                    </div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{sig.note}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">Conversations & Outbound Delivery</div>
          {conversations.map((conv) => (
            <div key={conv.id} style={{ marginBottom: 14 }}>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8 }}>
                Channel: <strong className="mono">{conv.channel}</strong> · State: <strong>{conv.state}</strong>
                {conv.booking_status ? ` · Booking: ${conv.booking_status} (${conv.booking_platform || ''})` : ''}
              </div>
              {conv.messages.map((m) => (
                <div
                  key={m.id}
                  className={`msg-bubble ${m.direction === 'INBOUND' ? 'msg-inbound' : 'msg-outbound'}`}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, marginBottom: 4 }}>
                    <strong>{m.direction} · {m.message_type}</strong>
                    <span>
                      <StatusBadge value={m.delivery_status} /> ({m.delivery_adapter})
                    </span>
                  </div>
                  <div style={{ whiteSpace: 'pre-wrap' }}>{m.content}</div>
                </div>
              ))}
            </div>
          ))}

          {!lead.opted_out && lead.status !== 'CLOSED' ? (
            <form onSubmit={handleReply} style={{ marginTop: 12, display: 'flex', gap: 8 }}>
              <input
                className="input"
                placeholder="Simulate customer reply (clarification or booking slot e.g. 'Tomorrow 3pm IST on Google Meet')..."
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={busy}>
                <Send size={14} /> Send Reply
              </button>
            </form>
          ) : null}
        </div>

        <div className="card">
          <div className="card-title">Audit & Activity History</div>
          <div className="timeline">
            {activity.map((ev) => (
              <div key={ev.id} className="timeline-item">
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <span className="badge badge-neutral">{ev.event_type}</span>
                  <span className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                    {new Date(ev.created_at).toLocaleString()}
                  </span>
                </div>
                <div style={{ marginTop: 4, fontSize: 13 }}>{ev.summary}</div>
                {ev.model_version ? (
                  <div className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    model={ev.model_version} · prompt={ev.prompt_version}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
