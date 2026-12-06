import React, { useEffect, useState } from 'react';
import { api } from './api/client';
import Layout from './components/Layout';
import EvaluationPage from './pages/EvaluationPage';
import HumanReviewPage from './pages/HumanReviewPage';
import IngestSimulatorPage from './pages/IngestSimulatorPage';
import LeadDetailPage from './pages/LeadDetailPage';
import LeadsPage from './pages/LeadsPage';
import OverviewPage from './pages/OverviewPage';
import SettingsPage from './pages/SettingsPage';

export default function App() {
  const [activeTab, setActiveTab] = useState('overview');
  const [selectedLeadId, setSelectedLeadId] = useState(null);
  const [health, setHealth] = useState(null);
  const [openReviewCount, setOpenReviewCount] = useState(0);

  async function refreshChrome() {
    try {
      const [h, tasks] = await Promise.all([api.health(), api.listReviewTasks('OPEN')]);
      setHealth(h && typeof h === 'object' ? h : null);
      setOpenReviewCount(Array.isArray(tasks) ? tasks.length : 0);
    } catch {
      // Handled per-page with visible error banners
    }
  }

  useEffect(() => {
    refreshChrome();
  }, [activeTab]);

  function openLead(leadId) {
    setSelectedLeadId(leadId);
    setActiveTab('lead-detail');
  }

  function navigate(tab) {
    setActiveTab(tab);
  }

  return (
    <Layout
      activeTab={activeTab}
      onNavigate={navigate}
      openReviewCount={openReviewCount}
      health={health}
    >
      {activeTab === 'overview' && (
        <OverviewPage onOpenLead={openLead} onNavigate={navigate} />
      )}
      {activeTab === 'leads' && <LeadsPage onOpenLead={openLead} />}
      {activeTab === 'lead-detail' && (
        <LeadDetailPage leadId={selectedLeadId} onBack={() => navigate('leads')} />
      )}
      {activeTab === 'ingest' && <IngestSimulatorPage onOpenLead={openLead} />}
      {activeTab === 'review' && (
        <HumanReviewPage onOpenLead={openLead} onTasksChanged={refreshChrome} />
      )}
      {activeTab === 'evaluation' && <EvaluationPage />}
      {activeTab === 'settings' && <SettingsPage />}
    </Layout>
  );
}
