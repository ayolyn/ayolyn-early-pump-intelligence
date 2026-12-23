import type {
  AiChatResponse,
  AiPreset,
  OverviewData,
  PaperTradesResponse,
  PerformanceReport,
  PublicSettings,
  SystemHealthData,
  TokenDetailData,
  TokenListItem,
} from '../types';
import { CLOUD_PRESETS, cloudRadar, openCloudPaperTrade } from './cloudRadar';

const STORAGE_KEY = 'ayolyn_api_base';

function normalizeBase(url: string): string {
  return url.trim().replace(/\/+$/, '');
}

// Allow passing ?api=https://... once in the URL to configure & save automatically
if (typeof window !== 'undefined') {
  const params = new URLSearchParams(window.location.search);
  const apiParam = params.get('api');
  if (apiParam && (apiParam.startsWith('http://') || apiParam.startsWith('https://'))) {
    window.localStorage.setItem(STORAGE_KEY, normalizeBase(apiParam));
    params.delete('api');
    const cleanUrl =
      window.location.pathname +
      (params.toString() ? `?${params.toString()}` : '') +
      window.location.hash;
    window.history.replaceState({}, '', cleanUrl);
  }
}

export function getApiBase(): string {
  if (typeof window !== 'undefined') {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) return normalizeBase(saved);
  }
  const envBase = import.meta.env.VITE_API_BASE || '';
  return normalizeBase(envBase);
}

export function setApiBase(url: string): string {
  const clean = normalizeBase(url);
  if (typeof window !== 'undefined') {
    if (clean) {
      window.localStorage.setItem(STORAGE_KEY, clean);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  }
  return clean;
}

function isLocalhostHost(): boolean {
  if (typeof window === 'undefined') return false;
  return (
    window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
  );
}

async function fetchBackendJson<T>(path: string, init?: RequestInit): Promise<T> {
  const base = getApiBase();
  // On hosted Vercel with no custom backend URL set, skip straight to Live Cloud Radar
  if (!base && !isLocalhostHost()) {
    throw new Error('NO_CUSTOM_BACKEND');
  }
  const res = await fetch(`${base}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  const contentType = res.headers.get('content-type') || '';
  if (!res.ok || !contentType.includes('application/json')) {
    throw new Error(`BACKEND_UNAVAILABLE_${res.status}`);
  }
  return (await res.json()) as T;
}

async function withCloudFallback<T>(
  backendFn: () => Promise<T>,
  cloudFn: () => Promise<T>
): Promise<T> {
  try {
    return await backendFn();
  } catch {
    return await cloudFn();
  }
}

export const api = {
  getOverview: () =>
    withCloudFallback(
      () => fetchBackendJson<OverviewData>('/api/overview'),
      () => cloudRadar.getOverview()
    ),
  getTokens: (limit = 100) =>
    withCloudFallback(
      () => fetchBackendJson<{ tokens: TokenListItem[]; total: number }>(`/api/tokens?limit=${limit}`),
      () => cloudRadar.getTokens()
    ),
  getTokenDetail: (mint: string) =>
    withCloudFallback(
      () => fetchBackendJson<TokenDetailData>(`/api/tokens/${mint}`),
      () => cloudRadar.getTokenDetail(mint)
    ),
  getPaperTrades: (status?: string, strategy?: string) => {
    const params = new URLSearchParams();
    if (status) params.set('status', status);
    if (strategy) params.set('strategy', strategy);
    const qs = params.toString();
    return withCloudFallback(
      () => fetchBackendJson<PaperTradesResponse>(`/api/paper-trades${qs ? `?${qs}` : ''}`),
      () => cloudRadar.getPaperTrades(strategy)
    );
  },
  getPerformance: (period: 'all_time' | 'daily' | 'weekly' | 'monthly' = 'all_time') =>
    withCloudFallback(
      () => fetchBackendJson<PerformanceReport>(`/api/performance?period=${period}`),
      () => cloudRadar.getPerformance(period)
    ),
  getSettings: () =>
    withCloudFallback(
      () => fetchBackendJson<PublicSettings>('/api/settings'),
      () => cloudRadar.getSettings()
    ),
  updateSettings: (payload: Partial<PublicSettings>) =>
    withCloudFallback(
      () =>
        fetchBackendJson<PublicSettings>('/api/settings', {
          method: 'PUT',
          body: JSON.stringify(payload),
        }),
      () => cloudRadar.updateSettings(payload)
    ),
  getHealth: () =>
    withCloudFallback(
      () => fetchBackendJson<SystemHealthData>('/api/health'),
      () => cloudRadar.getHealth()
    ),
  getAiPresets: () =>
    withCloudFallback(
      () =>
        fetchBackendJson<{ gemini_configured: boolean; model: string; presets: AiPreset[] }>(
          '/api/ai/presets'
        ),
      async () => ({
        gemini_configured: false,
        model: 'cloud-live-copywriter',
        presets: CLOUD_PRESETS,
      })
    ),
  sendAiChat: (payload: { prompt: string; platform: string; tone: string; mint?: string | null }) =>
    withCloudFallback(
      () =>
        fetchBackendJson<AiChatResponse>('/api/ai/chat', {
          method: 'POST',
          body: JSON.stringify(payload),
        }),
      () => cloudRadar.sendAiChat(payload)
    ),
  simulateQuickPaperBuy: (mint: string) => openCloudPaperTrade(mint),
  testConnection: async (candidateBase: string): Promise<boolean> => {
    const clean = normalizeBase(candidateBase);
    if (!clean) return true;
    const res = await fetch(`${clean}/api/overview`);
    const ct = res.headers.get('content-type') || '';
    return res.ok && ct.includes('application/json');
  },
};
