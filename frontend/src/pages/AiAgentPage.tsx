import React, { useEffect, useState } from 'react';
import { Check, Copy, Send, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import type { AiChatResponse, AiPreset, TokenListItem } from '../types';

interface ChatItem {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  meta?: string;
}

const DEFAULT_PRESETS: AiPreset[] = [
  {
    id: 'latest_trends',
    label: "What's Trending Now?",
    platform: 'trend_chat',
    tone: 'sharp_terminal',
    prompt: "What are the latest trends and hottest coins on Pump.fun right now?",
  },
  {
    id: 'latest_coins',
    label: 'Latest Coins',
    platform: 'latest_coins',
    tone: 'analytical',
    prompt: 'Show me the latest coins discovered with their market cap, buyers, and risk.',
  },
  {
    id: 'safest_picks',
    label: 'Top Low-Risk Picks',
    platform: 'safest_picks',
    tone: 'analytical',
    prompt: 'Which live coins currently have the best opportunity score and lowest risk signals?',
  },
  {
    id: 'twitter_thread',
    label: 'X / Twitter Thread',
    platform: 'twitter_thread',
    tone: 'sharp_terminal',
    prompt: 'Write a crisp 4-part X thread breaking down the top early Pump.fun mover right now with on-chain proof and risk notes.',
  },
  {
    id: 'twitter_post',
    label: 'Single X Post',
    platform: 'twitter_post',
    tone: 'sharp_terminal',
    prompt: 'Write a punchy single X post (<280 chars) highlighting the most interesting early Pump.fun signal right now.',
  },
  {
    id: 'telegram_call',
    label: 'Telegram Update',
    platform: 'telegram_call',
    tone: 'analytical',
    prompt: 'Draft a clean Telegram community research update with key metrics, liquidity risk, and Solscan/Pump.fun links.',
  },
  {
    id: 'short_hook',
    label: 'TikTok / Reels Hook',
    platform: 'short_hook',
    tone: 'hype_clean',
    prompt: 'Write a 30-second short-form video script & hook explaining what our live Pump.fun radar just caught.',
  },
];

export const AiAgentPage: React.FC<{ initialMint?: string | null }> = ({ initialMint }) => {
  const [presets, setPresets] = useState<AiPreset[]>(DEFAULT_PRESETS);
  const [geminiConfigured, setGeminiConfigured] = useState(false);
  const [tokens, setTokens] = useState<TokenListItem[]>([]);
  const [selectedMint, setSelectedMint] = useState<string>(initialMint || '');
  const [platform, setPlatform] = useState<string>('twitter_thread');
  const [tone, setTone] = useState<string>('sharp_terminal');
  const [prompt, setPrompt] = useState<string>('');
  const [sending, setSending] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatItem[]>([
    {
      id: 'welcome',
      role: 'assistant',
      text:
        'Welcome to AYOLYN AI Copywriter & Research Agent.\n\n' +
        'Pick a quick style below or ask me what to post—I pull live on-chain Pump.fun launches, holder risk, and simulated paper-trading stats directly from your scanner and format ready-to-post copy.',
      meta: 'Live-Data Grounded · DYOR-Compliant',
    },
  ]);

  useEffect(() => {
    api
      .getAiPresets()
      .then((res) => {
        setPresets(res.presets);
        setGeminiConfigured(res.gemini_configured);
      })
      .catch(() => {});
    api
      .getTokens(40)
      .then((res) => setTokens(res.tokens))
      .catch(() => {});
  }, []);

  const runPrompt = async (text: string, plat = platform, tn = tone) => {
    const clean = text.trim();
    if (!clean || sending) return;
    setSending(true);
    const userMsg: ChatItem = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: clean,
      meta: `${plat} · ${tn}`,
    };
    setMessages((prev) => [...prev, userMsg]);
    setPrompt('');

    try {
      const res: AiChatResponse = await api.sendAiChat({
        prompt: clean,
        platform: plat,
        tone: tn,
        mint: selectedMint || null,
      });
      const tokInfo = res.used_token
        ? `$${res.used_token.symbol} (${res.used_token.unique_buyers} buyers)`
        : 'Global Radar';
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          text: res.reply,
          meta: `${res.mode} · ${tokInfo} · ${res.timestamp_utc}`,
        },
      ]);
    } catch (err: unknown) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          text: `Failed to generate copy: ${err instanceof Error ? err.message : String(err)}`,
          meta: 'Error',
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      // Fallback ignored
    }
  };

  return (
    <div className="space-y-4 max-w-5xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-emerald-400" />
            <span>AYOLYN AI Assistant & Copywriter</span>
          </h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Ask what&apos;s trending, browse latest coins, check low-risk picks, or draft ready-to-post copy
          </p>
        </div>
        <span
          className={`px-2.5 py-1 rounded text-[11px] font-mono border ${
            geminiConfigured
              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
              : 'bg-sky-500/15 text-sky-300 border-sky-500/30'
          }`}
        >
          {geminiConfigured ? 'GEMINI LIVE LLM ACTIVE' : 'BUILT-IN LIVE-DATA ENGINE'}
        </span>
      </div>

      {/* Controls Bar */}
      <div className="terminal-card p-3 grid grid-cols-1 sm:grid-cols-3 gap-2.5">
        <label className="text-xs">
          <span className="text-zinc-400 block mb-1">Target Token</span>
          <select
            value={selectedMint}
            onChange={(e) => setSelectedMint(e.target.value)}
            className="w-full bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-2 text-xs font-mono text-zinc-100"
          >
            <option value="">Auto: Top Live Mover</option>
            {tokens.map((t) => (
              <option key={t.mint} value={t.mint}>
                ${t.symbol || 'N/A'} — {t.name || 'Unnamed'} ({t.unique_buyers} buyers)
              </option>
            ))}
          </select>
        </label>

        <label className="text-xs">
          <span className="text-zinc-400 block mb-1">Post Format</span>
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
            className="w-full bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-2 text-xs font-mono text-zinc-100"
          >
            <option value="twitter_thread">X / Twitter Thread</option>
            <option value="twitter_post">Single X Post (&lt;280c)</option>
            <option value="telegram_call">Telegram Channel Update</option>
            <option value="daily_recap">Daily Radar Recap</option>
            <option value="short_hook">TikTok / Reels Script</option>
          </select>
        </label>

        <label className="text-xs">
          <span className="text-zinc-400 block mb-1">Voice & Style</span>
          <select
            value={tone}
            onChange={(e) => setTone(e.target.value)}
            className="w-full bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-2 text-xs font-mono text-zinc-100"
          >
            <option value="sharp_terminal">Sharp Terminal (Alpha)</option>
            <option value="analytical">Analytical & Data-First</option>
            <option value="educational">Educational / Transparent</option>
            <option value="hype_clean">High-Energy Clean</option>
          </select>
        </label>
      </div>

      {/* One-Tap Quick Prompts */}
      <div className="flex flex-wrap gap-2">
        {presets.map((p) => (
          <button
            key={p.id}
            type="button"
            disabled={sending}
            onClick={() => {
              setPlatform(p.platform);
              setTone(p.tone);
              runPrompt(p.prompt, p.platform, p.tone);
            }}
            className="px-3 py-1.5 rounded-full text-xs font-mono bg-[#121824] hover:bg-emerald-500/20 text-zinc-200 hover:text-emerald-300 border border-[#1f2633] hover:border-emerald-500/40 transition-colors"
          >
            ✨ {p.label}
          </button>
        ))}
      </div>

      {/* Chat Output Stream */}
      <div className="terminal-card p-4 space-y-3 min-h-[260px] max-h-[42vh] sm:max-h-[55vh] overflow-y-auto">
        {messages.map((m) => (
          <div
            key={m.id}
            className={`p-3.5 rounded-lg border ${
              m.role === 'user'
                ? 'bg-[#151d2b] border-[#263247] ml-4 sm:ml-16'
                : 'bg-[#0b0f17] border-[#1f2633] mr-0 sm:mr-10'
            }`}
          >
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <span className="text-[11px] font-mono uppercase text-zinc-400">
                {m.role === 'user' ? 'You' : 'AYOLYN AI'} {m.meta ? `· ${m.meta}` : ''}
              </span>
              {m.role === 'assistant' && m.id !== 'welcome' && (
                <button
                  type="button"
                  onClick={() => handleCopy(m.id, m.text)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono bg-[#151b26] hover:bg-emerald-600/30 text-zinc-300 hover:text-emerald-300 border border-[#1f2633]"
                >
                  {copiedId === m.id ? (
                    <>
                      <Check className="w-3 h-3" /> Copied
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" /> Copy Post
                    </>
                  )}
                </button>
              )}
            </div>
            <pre className="whitespace-pre-wrap font-sans text-sm text-zinc-100 leading-relaxed">
              {m.text}
            </pre>
          </div>
        ))}
        {sending && (
          <div className="text-xs font-mono text-emerald-400 animate-pulse">
            Drafting copy from live on-chain data...
          </div>
        )}
      </div>

      {/* Prompt Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          runPrompt(prompt);
        }}
        className="flex gap-2"
      >
        <input
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Ask anything: 'What's trending?', 'Latest coins', 'Safest picks', or 'Write an X post'..."
          className="flex-1 bg-[#10141c] border border-[#1f2633] rounded-lg px-3.5 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-emerald-500"
        />
        <button
          type="submit"
          disabled={sending || !prompt.trim()}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-sm font-medium text-white shrink-0"
        >
          <Send className="w-4 h-4" />
          <span className="hidden sm:inline">Generate</span>
        </button>
      </form>
    </div>
  );
};
