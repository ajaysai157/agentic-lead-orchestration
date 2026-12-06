import React from 'react';
import {
  Activity,
  BarChart3,
  Inbox,
  Send,
  Settings,
  ShieldAlert,
  Users,
} from 'lucide-react';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'leads', label: 'Lead CRM', icon: Users },
  { id: 'ingest', label: 'Ingestion & Simulator', icon: Send },
  { id: 'review', label: 'Human Review', icon: ShieldAlert },
  { id: 'evaluation', label: 'Evaluation Harness', icon: BarChart3 },
  { id: 'settings', label: 'System Settings', icon: Settings },
];

export default function Layout({
  activeTab,
  onNavigate,
  openReviewCount,
  health,
  children,
}) {
  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary Navigation">
        <div className="brand">
          <div className="brand-title">Prewise LeadOps</div>
          <div className="brand-sub">Agentic Workflow Console</div>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id || (activeTab === 'lead-detail' && item.id === 'leads');
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-btn ${isActive ? 'active' : ''}`}
                onClick={() => onNavigate(item.id)}
              >
                <span className="nav-btn-left">
                  <Icon size={16} />
                  <span>{item.label}</span>
                </span>
                {item.id === 'review' && openReviewCount > 0 ? (
                  <span className="nav-count">{openReviewCount}</span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-foot">
          <div style={{ fontWeight: 600, color: '#e7e5e4', marginBottom: 4 }}>
            Runtime Health
          </div>
          <div>
            DB: {health?.database_ok ? 'Connected' : 'Checking...'}
          </div>
          <div>
            LLM: {health?.llm_provider || '—'}
          </div>
          <div>
            Ollama: {health?.ollama_reachable ? 'Online' : 'Offline (Fallback ready)'}
          </div>
          <div>
            Adapter: {health?.communication_adapter || 'simulated'}
          </div>
        </div>
      </aside>

      <main className="main-area">{children}</main>
    </div>
  );
}
