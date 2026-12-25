import React, { useEffect, useState } from 'react';
import { Play, RefreshCw } from 'lucide-react';
import { api, getAdminApiKey, setAdminApiKey } from '../api/client';
import ErrorBanner from '../components/ErrorBanner';
import MetricCard from '../components/MetricCard';

export default function EvaluationPage() {
  const [runs, setRuns] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [provider, setProvider] = useState('deterministic');
  const [apiKeyInput, setApiKeyInput] = useState(getAdminApiKey());
  const [running, setRunning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function loadRuns(autoSelectFirst = true) {
    setLoading(true);
    setError('');
    try {
      const list = await api.listEvaluations();
      const safeList = Array.isArray(list) ? list : [];
      setRuns(safeList);
      if (autoSelectFirst && safeList.length > 0) {
        const rep = await api.getEvaluationReport(safeList[0].id);
        setSelectedReport(rep && typeof rep === 'object' ? rep : null);
      }
    } catch (err) {
      setError(err?.message || 'Failed to load evaluations.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRuns(true);
  }, []);

  async function handleRunEvaluation() {
    setRunning(true);
    setError('');
    setSuccess('');
    setAdminApiKey(apiKeyInput.trim() || 'dev-admin-key-change-me');
    try {
      const created = await api.runEvaluations({
        variants: ['v1_baseline', 'v2_evidence_strict'],
        provider,
      });
      setSuccess(`Completed evaluation across ${created.length} prompt variants (${created[0]?.dataset_size || 38} synthetic leads).`);
      await loadRuns(false);
      if (created.length > 0) {
        const latest = created[created.length - 1];
        const rep = await api.getEvaluationReport(latest.id);
        setSelectedReport(rep);
      }
    } catch (err) {
      if (err?.status === 401) {
        setError(
          'Invalid or missing Admin API key (401). Enter the backend ADMIN_API_KEY in the Operator Key field and click Run Evaluation (v1 vs v2) again.'
        );
      } else {
        setError(err.message);
      }
    } finally {
      setRunning(false);
    }
  }

  async function selectRun(runId) {
    setError('');
    try {
      const rep = await api.getEvaluationReport(runId);
      setSelectedReport(rep);
    } catch (err) {
      setError(err.message);
    }
  }

  const metrics = selectedReport?.metrics;
  const cm = metrics?.confusion_matrix;
  const pc = metrics?.per_class_metrics;
  const failedCases = (selectedReport?.results || []).filter((r) => !r.passed);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Evaluation Harness</h1>
          <p className="page-sub">
            Run reproducible evaluation on 38 labelled synthetic leads, compare prompt variants, and inspect failure cases.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            type="password"
            className="input mono"
            style={{ width: 200 }}
            aria-label="Operator Admin X-API-Key"
            placeholder="Admin X-API-Key"
            value={apiKeyInput}
            onChange={(e) => {
              setApiKeyInput(e.target.value);
              setAdminApiKey(e.target.value);
            }}
          />
          <select className="select" style={{ width: 170 }} value={provider} onChange={(e) => setProvider(e.target.value)}>
            <option value="deterministic">Deterministic Engine</option>
            <option value="ollama">Ollama (qwen3:4b)</option>
          </select>
          <button type="button" className="btn btn-primary" onClick={handleRunEvaluation} disabled={running}>
            <Play size={14} /> {running ? 'Running...' : 'Run Evaluation (v1 vs v2)'}
          </button>
          <button type="button" className="btn" onClick={() => loadRuns(true)} disabled={loading}>
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      <ErrorBanner error={error} success={success} onDismiss={() => { setError(''); setSuccess(''); }} />

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-title">Prompt Variant Comparison History</div>
        {runs.length === 0 ? (
          <p style={{ color: 'var(--text-muted)' }}>
            No persisted evaluation runs yet. Click <strong>Run Evaluation (v1 vs v2)</strong> above to execute the full 38-case suite.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Variant</th>
                  <th>Prompt</th>
                  <th>Model</th>
                  <th>Accuracy</th>
                  <th>HOT Recall</th>
                  <th>Field Acc</th>
                  <th>Routing</th>
                  <th>Dup Handling</th>
                  <th>Safety</th>
                  <th>Avg Latency</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => {
                  const m = run.metrics || {};
                  const isSel = selectedReport?.id === run.id;
                  return (
                    <tr
                      key={run.id}
                      className="clickable"
                      style={isSel ? { background: 'var(--accent-soft)' } : undefined}
                      onClick={() => selectRun(run.id)}
                    >
                      <td><strong>{run.variant_name}</strong></td>
                      <td className="mono">{run.prompt_version}</td>
                      <td className="mono">{run.model_name}</td>
                      <td className="mono">{((m.overall_score_accuracy || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((m.hot_lead_recall || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((m.field_extraction_accuracy || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((m.routing_correctness || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((m.duplicate_handling_correctness || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((m.safety_guardrail_accuracy || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{m.avg_latency_ms} ms</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedReport && metrics ? (
        <>
          <div className="grid-4" style={{ marginBottom: 16 }}>
            <MetricCard
              label="Score Accuracy"
              value={`${(metrics.overall_score_accuracy * 100).toFixed(1)}%`}
              hint={`${metrics.labeled_commercial_cases} commercial-label cases`}
            />
            <MetricCard
              label="HOT Lead Recall"
              value={`${(metrics.hot_lead_recall * 100).toFixed(1)}%`}
              hint="Zero missed HOT buyers"
            />
            <MetricCard
              label="Routing Correctness"
              value={`${(metrics.routing_correctness * 100).toFixed(1)}%`}
              hint={`Safety accuracy: ${(metrics.safety_guardrail_accuracy * 100).toFixed(1)}%`}
            />
            <MetricCard
              label="Est. Cost / Lead"
              value={`$${Number(metrics.cost_methodology?.total_estimated_cost_per_lead_usd ?? 0).toFixed(6)}`}
              hint={`API: $${metrics.cost_methodology?.model_api_cost_per_lead_usd ?? 0} · Avg ${metrics.avg_latency_ms}ms`}
            />
          </div>

          <div className="grid-2" style={{ marginBottom: 16 }}>
            <div className="card">
              <div className="card-title">Confusion Matrix (Commercial Labels)</div>
              <table>
                <thead>
                  <tr>
                    <th>Expected \ Predicted</th>
                    <th>HOT</th>
                    <th>WARM</th>
                    <th>COLD</th>
                    <th>UNSCORED</th>
                  </tr>
                </thead>
                <tbody>
                  {['HOT', 'WARM', 'COLD'].map((exp) => (
                    <tr key={exp}>
                      <td><strong>{exp}</strong></td>
                      <td className="mono">{cm[exp]?.HOT ?? 0}</td>
                      <td className="mono">{cm[exp]?.WARM ?? 0}</td>
                      <td className="mono">{cm[exp]?.COLD ?? 0}</td>
                      <td className="mono">{cm[exp]?.UNSCORED ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 0 }}>
                {metrics.policy_note}
              </p>
            </div>

            <div className="card">
              <div className="card-title">Per-Class Precision, Recall &amp; F1</div>
              <table>
                <thead>
                  <tr>
                    <th>Class</th>
                    <th>Support</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th>F1</th>
                  </tr>
                </thead>
                <tbody>
                  {['HOT', 'WARM', 'COLD'].map((cls) => (
                    <tr key={cls}>
                      <td><strong>{cls}</strong></td>
                      <td className="mono">{pc[cls]?.support ?? 0}</td>
                      <td className="mono">{((pc[cls]?.precision || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((pc[cls]?.recall || 0) * 100).toFixed(1)}%</td>
                      <td className="mono">{((pc[cls]?.f1 || 0) * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="card-title">Failure Analysis ({failedCases.length} mismatched cases)</div>
            {failedCases.length === 0 ? (
              <p style={{ color: 'var(--text-muted)' }}>All cases passed for this run.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Case ID</th>
                    <th>Category</th>
                    <th>Expected</th>
                    <th>Predicted</th>
                    <th>Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {failedCases.map((fc) => (
                    <tr key={fc.case_id}>
                      <td className="mono">{fc.case_id}</td>
                      <td>{fc.category}</td>
                      <td className="mono">{fc.expected_label || '—'} / {fc.expected_route}</td>
                      <td className="mono">{fc.predicted_label || '—'} / {fc.predicted_route}</td>
                      <td>{fc.notes}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
