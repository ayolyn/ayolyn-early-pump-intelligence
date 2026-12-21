import React, { Suspense, lazy, useEffect, useState } from 'react';
import { api } from './api/client';
import { Layout, type PageKey } from './components/Layout';

const OverviewPage = lazy(() =>
  import('./pages/OverviewPage').then((m) => ({ default: m.OverviewPage }))
);
const LiveDiscoveryPage = lazy(() =>
  import('./pages/LiveDiscoveryPage').then((m) => ({ default: m.LiveDiscoveryPage }))
);
const TokenAnalysisPage = lazy(() =>
  import('./pages/TokenAnalysisPage').then((m) => ({ default: m.TokenAnalysisPage }))
);
const AiAgentPage = lazy(() =>
  import('./pages/AiAgentPage').then((m) => ({ default: m.AiAgentPage }))
);
const PaperTradingPage = lazy(() =>
  import('./pages/PaperTradingPage').then((m) => ({ default: m.PaperTradingPage }))
);
const PerformancePage = lazy(() =>
  import('./pages/PerformancePage').then((m) => ({ default: m.PerformancePage }))
);
const SettingsPage = lazy(() =>
  import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage }))
);
const SystemHealthPage = lazy(() =>
  import('./pages/SystemHealthPage').then((m) => ({ default: m.SystemHealthPage }))
);

export default function App() {
  const [activePage, setActivePage] = useState<PageKey>('overview');
  const [selectedMint, setSelectedMint] = useState<string | null>(null);
  const [scannerConnected, setScannerConnected] = useState(false);

  useEffect(() => {
    const check = () =>
      api
        .getOverview()
        .then((res) => setScannerConnected(res.scanner_connected))
        .catch(() => setScannerConnected(false));
    check();
    const id = setInterval(check, 5000);
    return () => clearInterval(id);
  }, []);

  const handleSelectToken = (mint: string) => {
    setSelectedMint(mint);
    setActivePage('analysis');
  };

  return (
    <Layout
      activePage={activePage}
      onNavigate={setActivePage}
      scannerConnected={scannerConnected}
    >
      <Suspense
        fallback={
          <div className="terminal-card p-6 text-xs font-mono text-zinc-400">
            Loading module...
          </div>
        }
      >
        {activePage === 'overview' && <OverviewPage />}
        {activePage === 'discovery' && <LiveDiscoveryPage onSelectToken={handleSelectToken} />}
        {activePage === 'ai' && <AiAgentPage />}
        {activePage === 'analysis' && (
          <TokenAnalysisPage selectedMint={selectedMint} onSelectMint={setSelectedMint} />
        )}
        {activePage === 'paper' && <PaperTradingPage />}
        {activePage === 'performance' && <PerformancePage />}
        {activePage === 'settings' && <SettingsPage />}
        {activePage === 'health' && <SystemHealthPage />}
      </Suspense>
    </Layout>
  );
}
