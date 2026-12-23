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
      window.location.pathname + (params.toString() ? `?${params.toString()}` : '') + window.location.hash;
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

export class ApiConnectionError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = 'ApiConnectionError';
    this.status = status;
  }
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const base = getApiBase();
  const res = await fetch(`${base}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  const contentType = res.headers.get('content-type') || '';
  if (!res.ok) {
    if (res.status === 404 && !contentType.includes('application/json')) {
      throw new ApiConnectionError(
        'Backend API URL is not connected yet. Connect your live scanner URL below (e.g. Cloudflare Tunnel or Render URL).',
        404
      );
    }
    const text = await res.text();
    throw new ApiConnectionError(`API ${res.status}: ${text.slice(0, 180)}`, res.status);
  }
  if (!contentType.includes('application/json')) {
    throw new ApiConnectionError(
      'Received HTML/text instead of JSON. Check your Backend API URL.',
      res.status
    );
  }
  return (await res.json()) as T;
}

export const api = {
  getOverview: () => fetchJson<OverviewData>('/api/overview'),
  getTokens: (limit = 100) =>
    fetchJson<{ tokens: TokenListItem[]; total: number }>(`/api/tokens?limit=${limit}`),
  getTokenDetail: (mint: string) => fetchJson<TokenDetailData>(`/api/tokens/${mint}`),
  getPaperTrades: (status?: string, strategy?: string) => {
    const params = new URLSearchParams();
    if (status) params.set('status', status);
    if (strategy) params.set('strategy', strategy);
    const qs = params.toString();
    return fetchJson<PaperTradesResponse>(`/api/paper-trades${qs ? `?${qs}` : ''}`);
  },
  getPerformance: (period: 'all_time' | 'daily' | 'weekly' | 'monthly' = 'all_time') =>
    fetchJson<PerformanceReport>(`/api/performance?period=${period}`),
  getSettings: () => fetchJson<PublicSettings>('/api/settings'),
  updateSettings: (payload: Partial<PublicSettings>) =>
    fetchJson<PublicSettings>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getHealth: () => fetchJson<SystemHealthData>('/api/health'),
  getAiPresets: () =>
    fetchJson<{ gemini_configured: boolean; model: string; presets: AiPreset[] }>('/api/ai/presets'),
  sendAiChat: (payload: { prompt: string; platform: string; tone: string; mint?: string | null }) =>
    fetchJson<AiChatResponse>('/api/ai/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  testConnection: async (candidateBase: string): Promise<boolean> => {
    const clean = normalizeBase(candidateBase);
    const res = await fetch(`${clean}/api/overview`);
    const ct = res.headers.get('content-type') || '';
    return res.ok && ct.includes('application/json');
  },
};
