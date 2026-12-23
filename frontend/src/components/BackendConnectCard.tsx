import React, { useState } from 'react';
import { Link2, RefreshCw } from 'lucide-react';
import { api, getApiBase, setApiBase } from '../api/client';

interface BackendConnectCardProps {
  title?: string;
  errorMessage?: string | null;
  onConnected?: () => void;
}

export const BackendConnectCard: React.FC<BackendConnectCardProps> = ({
  title = 'Connect Live Scanner Backend',
  errorMessage,
  onConnected,
}) => {
  const [url, setUrl] = useState(getApiBase());
  const [testing, setTesting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setTesting(true);
    setStatusMsg(null);
    try {
      const ok = await api.testConnection(url);
      if (ok) {
        setApiBase(url);
        setStatusMsg('Connected! Loading live data...');
        onConnected?.();
      } else {
        setStatusMsg('Reached URL, but /api/overview did not return JSON. Verify the backend is running.');
      }
    } catch (err: unknown) {
      setStatusMsg(
        `Could not connect: ${err instanceof Error ? err.message : String(err)}`
      );
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="terminal-card p-5 max-w-2xl space-y-3 border-amber-500/30">
      <div className="flex items-center gap-2 text-amber-400 text-sm font-semibold">
        <Link2 className="w-4 h-4 shrink-0" />
        <span>{title}</span>
      </div>
      {errorMessage && (
        <div className="text-xs font-mono text-zinc-400 bg-[#0b0e14] p-2.5 rounded border border-[#1f2633]">
          {errorMessage}
        </div>
      )}
      <p className="text-xs text-zinc-400 leading-relaxed">
        Paste your live AYOLYN backend URL below (e.g. your Cloudflare Quick Tunnel{' '}
        <span className="font-mono text-zinc-300">https://xxxx.trycloudflare.com</span>, Render URL,
        or <span className="font-mono text-zinc-300">http://127.0.0.1:8000</span> locally). It saves
        in your browser instantly without redeploying Vercel.
      </p>
      <form onSubmit={handleSave} className="flex flex-col sm:flex-row gap-2">
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://your-tunnel.trycloudflare.com"
          className="flex-1 bg-[#0b0e14] border border-[#1f2633] rounded px-3 py-2 text-xs font-mono text-zinc-100 focus:outline-none focus:border-emerald-500"
        />
        <button
          type="submit"
          disabled={testing}
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-xs font-medium text-white shrink-0"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${testing ? 'animate-spin' : ''}`} />
          <span>{testing ? 'Testing...' : 'Connect'}</span>
        </button>
      </form>
      {statusMsg && (
        <div className="text-xs font-mono text-emerald-400">{statusMsg}</div>
      )}
    </div>
  );
};
