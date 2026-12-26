"""Stateless 24/7 Cloud Alert Job for GitHub Actions (runs every 5 min, $0 cost, no PC needed).

Fetches live Solana / Pump.fun tokens from DexScreener's public API, applies transparent
risk & opportunity screening, deduplicates via a local JSON state file (persisted by
GitHub Actions cache), and sends urgent alerts to Telegram via TELEGRAM_BOT_TOKEN &
TELEGRAM_CHAT_ID secrets.

Strictly research alerts only — never executes real trades.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx

DEX_PROFILES_URL = "https://api.dexscreener.com/token-profiles/latest/v1"
DEX_TOKENS_URL = "https://api.dexscreener.com/tokens/v1/solana"
STATE_FILE = Path(os.getenv("ALERT_STATE_FILE", ".alert_state/sent_mints.json"))


def fetch_json_with_retry(client: httpx.Client, url: str, retries: int = 3) -> Optional[Any]:
    """GET JSON with exponential backoff so transient 429/5xx/timeouts never fail the cron job."""
    delay = 1.5
    for attempt in range(1, retries + 1):
        try:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp.json()
            print(f"[WARN] GET {url} returned HTTP {resp.status_code} (attempt {attempt}/{retries})")
        except Exception as exc:
            print(f"[WARN] GET {url} failed: {exc} (attempt {attempt}/{retries})")
        if attempt < retries:
            time.sleep(delay)
            delay *= 2.0
    return None


def load_sent_mints() -> Set[str]:
    if not STATE_FILE.exists():
        return set()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return set(data if isinstance(data, list) else [])
    except Exception:
        return set()


def save_sent_mints(sent: Set[str]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    trimmed = list(sent)[-500:]
    STATE_FILE.write_text(json.dumps(trimmed, indent=2), encoding="utf-8")


def score_pair(pair: Dict[str, Any]) -> Dict[str, Any] | None:
    base = pair.get("baseToken") or {}
    mint = base.get("address")
    if not mint:
        return None

    txns = pair.get("txns") or {}
    m5 = txns.get("m5") or {}
    h1 = txns.get("h1") or {}
    buys = max(int(m5.get("buys") or 0), int(h1.get("buys") or 0))
    sells = max(int(m5.get("sells") or 0), int(h1.get("sells") or 0))
    bs_ratio = (buys / sells) if sells > 0 else (float(buys) if buys > 0 else 0.0)

    liq_usd = float((pair.get("liquidity") or {}).get("usd") or 0.0)
    mcap_usd = float(pair.get("marketCap") or pair.get("fdv") or 0.0)
    vol_usd = float((pair.get("volume") or {}).get("h1") or (pair.get("volume") or {}).get("m5") or 0.0)
    price_usd = float(pair.get("priceUsd") or 0.0)
    price_sol = float(pair.get("priceNative") or 0.0)
    sol_usd_est = (price_usd / price_sol) if (price_usd > 0 and price_sol > 0) else 150.0
    sol_vol = vol_usd / sol_usd_est if sol_usd_est > 0 else 0.0

    info = pair.get("info") or {}
    socials = len(info.get("socials") or []) + (1 if (info.get("websites") or []) else 0)

    flags: List[str] = []
    hard_rejected = False
    if liq_usd < 5000:
        flags.append(f"LOW_LIQUIDITY (${liq_usd:,.0f})")
        if liq_usd < 1500:
            hard_rejected = True
    if sells > buys * 1.5 and sells >= 10:
        flags.append("HEAVY_SELLING_PRESSURE")
        hard_rejected = True
    if mcap_usd > 0 and liq_usd > 0 and (mcap_usd / liq_usd) > 35:
        flags.append("THIN_LIQ_TO_MCAP")

    risk_class = (
        "HIGH RISK SIGNALS"
        if (hard_rejected or len(flags) >= 2)
        else ("MODERATE RISK SIGNALS" if len(flags) == 1 else "LOW RISK SIGNALS")
    )

    vol_pts = 20.0 * min(1.0, sol_vol / 40.0)
    buyer_pts = 20.0 * min(1.0, buys / 60.0)
    bs_pts = 15.0 * min(1.0, bs_ratio / 2.5)
    liq_pts = 20.0 * min(1.0, liq_usd / 15_000.0)
    mcap_pts = 15.0 if (10_000 <= mcap_usd <= 2_000_000) else (7.0 if mcap_usd > 0 else 0.0)
    soc_pts = 10.0 * min(1.0, socials / 3.0)

    raw_score = round(vol_pts + buyer_pts + bs_pts + liq_pts + mcap_pts + soc_pts, 1)
    total_score = min(49.0, raw_score) if hard_rejected else raw_score

    return {
        "mint": mint,
        "name": base.get("name") or "Unnamed",
        "symbol": base.get("symbol") or "N/A",
        "score": total_score,
        "risk_class": risk_class,
        "hard_rejected": hard_rejected,
        "flags": flags,
        "buys": buys,
        "sells": sells,
        "bs_ratio": round(bs_ratio, 2),
        "sol_vol": round(sol_vol, 2),
        "mcap_usd": mcap_usd,
        "liq_usd": liq_usd,
    }


def format_alert(c: Dict[str, Any]) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    flags = ", ".join(c["flags"]) if c["flags"] else "Clean"
    return (
        f"🚨 AYOLYN 24/7 CLOUD PUMP.FUN ALERT\n\n"
        f"🕒 {ts}\n"
        f"Token: {c['name']} (${c['symbol']})\n"
        f"Score: {c['score']:.1f}/100 | Risk: {c['risk_class']}\n\n"
        f"📊 Live Metrics:\n"
        f"• Market Cap: ${c['mcap_usd']:,.0f}\n"
        f"• Liquidity: ${c['liq_usd']:,.0f}\n"
        f"• Buys / Sells: {c['buys']} / {c['sells']} (Ratio: {c['bs_ratio']})\n"
        f"• Est. Volume: {c['sol_vol']:.1f} SOL\n"
        f"• Signals: {flags}\n\n"
        f"CA:\n{c['mint']}\n\n"
        f"🟣 Pump.fun: https://pump.fun/coin/{c['mint']}\n"
        f"🔎 Solscan: https://solscan.io/token/{c['mint']}\n\n"
        f"DYOR — High-risk memecoin screening alert, not financial advice."
    )


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    min_score = float(os.getenv("CLOUD_ALERT_MIN_SCORE", "75"))
    min_bs = float(os.getenv("CLOUD_ALERT_MIN_BS_RATIO", "1.5"))
    min_liq = float(os.getenv("CLOUD_ALERT_MIN_LIQ_USD", "5000"))
    max_per_run = int(os.getenv("CLOUD_ALERT_MAX_PER_RUN", "2"))

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    with httpx.Client(
        timeout=20.0,
        headers={"User-Agent": "AyolynEarlyPumpIntelligence/1.0"},
    ) as client:
        profiles = fetch_json_with_retry(client, DEX_PROFILES_URL)
        if not isinstance(profiles, list):
            print("[WARN] DexScreener profiles temporarily unavailable; skipping this cycle gracefully.")
            return 0

        sol_mints = list(
            dict.fromkeys(
                p["tokenAddress"]
                for p in profiles
                if isinstance(p, dict) and p.get("chainId") == "solana" and p.get("tokenAddress")
            )
        )[:30]

        if not sol_mints:
            print("No Solana tokens returned from DexScreener.")
            return 0

        pairs = fetch_json_with_retry(client, f"{DEX_TOKENS_URL}/{','.join(sol_mints)}")
        if not isinstance(pairs, list):
            print("[WARN] DexScreener token pairs temporarily unavailable; skipping this cycle gracefully.")
            return 0

        best_by_mint: Dict[str, Dict[str, Any]] = {}
        for p in pairs if isinstance(pairs, list) else []:
            mint = (p.get("baseToken") or {}).get("address")
            if not mint:
                continue
            liq = float((p.get("liquidity") or {}).get("usd") or 0.0)
            prev = best_by_mint.get(mint)
            if prev is None or liq > float((prev.get("liquidity") or {}).get("usd") or 0.0):
                best_by_mint[mint] = p

        scored = [s for p in best_by_mint.values() if (s := score_pair(p)) is not None]
        scored.sort(key=lambda x: x["score"], reverse=True)

        sent = load_sent_mints()
        qualifying = [
            c
            for c in scored
            if c["mint"] not in sent
            and not c["hard_rejected"]
            and c["risk_class"] in ("LOW RISK SIGNALS", "MODERATE RISK SIGNALS")
            and c["score"] >= min_score
            and c["bs_ratio"] >= min_bs
            and c["liq_usd"] >= min_liq
        ][:max_per_run]

        print(f"Scanned {len(scored)} live Solana coins; {len(qualifying)} newly qualified.")
        for c in qualifying:
            msg = format_alert(c)
            if dry_run:
                print(f"[DRY-RUN] Would alert: ${c['symbol']} ({c['score']}/100) mint={c['mint']}")
                continue
            if not bot_token or not chat_id:
                print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secrets; skipping send.")
                break
            mint = c["mint"]
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "💰 $5 PnL", "callback_data": f"pnl5:{mint}"},
                        {"text": "💵 $10 PnL", "callback_data": f"pnl10:{mint}"},
                        {"text": "🔄 Refresh", "callback_data": f"ref:{mint}"},
                    ],
                    [
                        {"text": "📢 Callout", "callback_data": f"call:{mint}"},
                        {"text": "🔍 Deep Risk", "callback_data": f"risk:{mint}"},
                    ],
                    [
                        {"text": "🟣 Pump.fun", "url": f"https://pump.fun/coin/{mint}"},
                        {"text": "🔎 Solscan", "url": f"https://solscan.io/token/{mint}"},
                    ],
                ]
            }
            resp = client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": msg,
                    "disable_web_page_preview": True,
                    "reply_markup": reply_markup,
                },
            )
            if resp.status_code == 200 and (resp.json().get("ok") is True):
                print(f"Sent Telegram alert for ${c['symbol']} ({c['score']}/100)")
                sent.add(c["mint"])
            else:
                print(f"Telegram send failed ({resp.status_code}): {resp.text[:200]}")

        if not dry_run:
            save_sent_mints(sent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
