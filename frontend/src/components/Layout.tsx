import React, { useState } from 'react';
import {
  Activity,
  BarChart3,
  Coins,
  FileSearch,
  HeartPulse,
  LayoutDashboard,
  Menu,
  Settings,
  Sparkles,
  X,
} from 'lucide-react';

export type PageKey =
  | 'overview'
  | 'discovery'
  | 'analysis'
  | 'ai'
  | 'paper'
  | 'performance'
  | 'settings'
  | 'health';

interface LayoutProps {
  activePage: PageKey;
  onNavigate: (page: PageKey) => void;
  scannerConnected: boolean;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{ key: PageKey; label: string; shortLabel: string; icon: React.FC<{ className?: string }> }> = [
  { key: 'overview', label: 'Overview', shortLabel: 'Home', icon: LayoutDashboard },
  { key: 'discovery', label: 'Live Discovery', shortLabel: 'Live', icon: Activity },
  { key: 'ai', label: 'AI Copywriter', shortLabel: 'AI Post', icon: Sparkles },
  { key: 'analysis', label: 'Token Analysis', shortLabel: 'Inspect', icon: FileSearch },
  { key: 'paper', label: 'Paper Trading', shortLabel: 'Paper', icon: Coins },
  { key: 'performance', label: 'Performance', shortLabel: 'Stats', icon: BarChart3 },
  { key: 'settings', label: 'Settings', shortLabel: 'Config', icon: Settings },
  { key: 'health', label: 'System Health', shortLabel: 'Health', icon: HeartPulse },
];

const MOBILE_BOTTOM_KEYS: PageKey[] = ['overview', 'discovery', 'ai', 'paper', 'performance'];

export const Layout: React.FC<LayoutProps> = ({
  activePage,
  onNavigate,
  scannerConnected,
  children,
}) => {
  const [drawerOpen, setDrawerOpen] = useState(false);

  const handleNav = (key: PageKey) => {
    onNavigate(key);
    setDrawerOpen(false);
  };

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#090b0f] text-zinc-100">
      {/* Mobile Sticky Top Header */}
      <header className="md:hidden sticky top-0 z-30 bg-[#0d1118]/95 backdrop-blur border-b border-[#1f2633] px-4 py-3 flex items-center justify-between">
        <div>
          <div className="text-[11px] font-mono tracking-widest text-emerald-400">AYOLYN</div>
          <div className="text-xs font-semibold text-zinc-100">EARLY PUMP INTELLIGENCE</div>
        </div>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-[10px] font-mono text-zinc-300">
            <span
              className={`h-2 w-2 rounded-full ${
                scannerConnected ? 'bg-emerald-400 animate-pulse' : 'bg-amber-500'
              }`}
            />
            {scannerConnected ? 'LIVE' : 'STANDBY'}
          </span>
          <button
            type="button"
            onClick={() => setDrawerOpen((v) => !v)}
            aria-label="Toggle Menu"
            className="p-1.5 rounded border border-[#1f2633] text-zinc-300"
          >
            {drawerOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Mobile Slide-Down Drawer */}
      {drawerOpen && (
        <div className="md:hidden bg-[#0d1118] border-b border-[#1f2633] p-2 grid grid-cols-2 gap-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activePage === item.key;
            return (
              <button
                key={item.key}
                onClick={() => handleNav(item.key)}
                className={`flex items-center gap-2 px-3 py-2.5 rounded-md text-xs font-medium ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'text-zinc-300 bg-[#121722] border border-[#1f2633]'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 bg-[#0d1118] border-r border-[#1f2633] flex-col shrink-0">
        <div className="p-4 border-b border-[#1f2633]">
          <div className="text-xs font-mono tracking-widest text-emerald-400">AYOLYN</div>
          <div className="text-sm font-semibold text-zinc-100 mt-0.5">
            EARLY PUMP INTELLIGENCE
          </div>
          <div className="mt-2 inline-flex items-center gap-2 text-[11px] font-mono text-zinc-400">
            <span
              className={`h-2 w-2 rounded-full ${
                scannerConnected ? 'bg-emerald-400 animate-pulse' : 'bg-amber-500'
              }`}
            />
            <span>{scannerConnected ? 'WS STREAM LIVE' : 'SCANNER STANDBY'}</span>
          </div>
        </div>

        <nav className="p-2 flex flex-col gap-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activePage === item.key;
            return (
              <button
                key={item.key}
                onClick={() => handleNav(item.key)}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-md text-sm whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'text-zinc-400 hover:bg-[#151b26] hover:text-zinc-100 border border-transparent'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-auto p-4 border-t border-[#1f2633]">
          <div className="text-[11px] font-mono text-amber-400/90">PAPER TRADING ONLY</div>
          <div className="text-[11px] text-zinc-500 mt-1">
            $0 real funds. No wallet keys or live execution.
          </div>
        </div>
      </aside>

      {/* Main Content (extra bottom padding on mobile for sticky tab bar) */}
      <main className="flex-1 p-3.5 sm:p-5 md:p-6 pb-20 md:pb-6 overflow-x-hidden">{children}</main>

      {/* Mobile Sticky Bottom Tab Bar */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[#0d1118]/95 backdrop-blur border-t border-[#1f2633] grid grid-cols-5">
        {NAV_ITEMS.filter((i) => MOBILE_BOTTOM_KEYS.includes(i.key)).map((item) => {
          const Icon = item.icon;
          const active = activePage === item.key;
          return (
            <button
              key={item.key}
              onClick={() => handleNav(item.key)}
              className={`py-2 flex flex-col items-center justify-center gap-0.5 text-[10px] font-mono ${
                active ? 'text-emerald-400' : 'text-zinc-400'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{item.shortLabel}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
};
