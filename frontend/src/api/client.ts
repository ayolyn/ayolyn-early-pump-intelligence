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

const API_BASE = import.meta.env.VITE_API_BASE || '';

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${await res.text()}`);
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
};
