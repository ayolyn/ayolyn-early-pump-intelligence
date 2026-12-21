"""Verified Anchor Borsh decoder for Pump.fun on-chain events and BondingCurve accounts.

Decodes:
- CreateEvent (from Program data: base64 logs or Anchor CPI inner instructions)
- TradeEvent (buy/sell trades with virtual/real reserves)
- CompleteEvent (bonding curve graduation)
- BondingCurve account state (from getAccountInfo base64)
- Fallback creation extraction from getTransaction jsonParsed payloads
"""

from __future__ import annotations

import base64
import struct
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import base58

from backend.constants import (
    ACCOUNT_BONDING_CURVE_DISCRIMINATOR,
    ANCHOR_CPI_EVENT_TAG,
    EVENT_COMPLETE_DISCRIMINATOR,
    EVENT_CREATE_DISCRIMINATOR,
    EVENT_TRADE_DISCRIMINATOR,
    IX_CREATE_DISCRIMINATOR,
    IX_CREATE_V2_DISCRIMINATOR,
    LAMPORTS_PER_SOL,
    PUMP_FUN_PROGRAM_ID,
    PUMP_GRADUATION_SOL_THRESHOLD,
    PUMP_INITIAL_REAL_TOKEN_RESERVES,
    PUMP_TOKEN_SCALE,
)


@dataclass
class ParsedCreateEvent:
    mint: str
    bonding_curve: str
    creator_wallet: str
    name: str
    symbol: str
    uri: str
    signature: str
    slot: int
    timestamp: datetime


@dataclass
class ParsedTradeEvent:
    mint: str
    wallet: str
    is_buy: bool
    sol_amount: float
    token_amount: float
    virtual_sol_reserves: float
    virtual_token_reserves: float
    real_sol_reserves: Optional[float]
    real_token_reserves: Optional[float]
    price_sol: Optional[float]
    bonding_curve_progress_pct: Optional[float]
    signature: str
    slot: int
    timestamp: datetime


@dataclass
class ParsedCompleteEvent:
    mint: str
    bonding_curve: str
    user: str
    timestamp: datetime
    signature: str
    slot: int


@dataclass
class ParsedBondingCurveState:
    virtual_token_reserves: float
    virtual_sol_reserves: float
    real_token_reserves: float
    real_sol_reserves: float
    token_total_supply: float
    complete: bool
    price_sol: Optional[float]
    bonding_curve_progress_pct: float


class _BorshReader:
    """Minimal, bounds-checked Borsh binary reader."""

    def __init__(self, data: bytes, offset: int = 0) -> None:
        self._data = data
        self._offset = offset

    @property
    def remaining(self) -> int:
        return len(self._data) - self._offset

    def read_bytes(self, n: int) -> bytes:
        if self._offset + n > len(self._data):
            raise ValueError(f"Unexpected EOF reading {n} bytes at offset {self._offset}")
        chunk = self._data[self._offset : self._offset + n]
        self._offset += n
        return chunk

    def read_u32(self) -> int:
        return struct.unpack("<I", self.read_bytes(4))[0]

    def read_u64(self) -> int:
        return struct.unpack("<Q", self.read_bytes(8))[0]

    def read_i64(self) -> int:
        return struct.unpack("<q", self.read_bytes(8))[0]

    def read_bool(self) -> bool:
        return self.read_bytes(1)[0] != 0

    def read_string(self) -> str:
        length = self.read_u32()
        if length > 4096:
            raise ValueError(f"Unreasonable Borsh string length: {length}")
        raw = self.read_bytes(length)
        return raw.decode("utf-8", errors="replace").strip("\x00")

    def read_pubkey(self) -> str:
        return base58.b58encode(self.read_bytes(32)).decode("ascii")


def compute_spot_price_sol(virtual_sol_reserves: float, virtual_token_reserves: float) -> Optional[float]:
    if virtual_sol_reserves <= 0 or virtual_token_reserves <= 0:
        return None
    return virtual_sol_reserves / virtual_token_reserves


def compute_curve_progress_pct(
    real_sol_reserves: Optional[float],
    real_token_reserves: Optional[float] = None,
    complete: bool = False,
) -> Optional[float]:
    if complete:
        return 100.0
    if real_token_reserves is not None and real_token_reserves >= 0:
        initial_tokens = PUMP_INITIAL_REAL_TOKEN_RESERVES / PUMP_TOKEN_SCALE
        sold = max(0.0, initial_tokens - real_token_reserves)
        return round(min(100.0, (sold / initial_tokens) * 100.0), 2)
    if real_sol_reserves is not None and real_sol_reserves >= 0:
        return round(min(100.0, (real_sol_reserves / PUMP_GRADUATION_SOL_THRESHOLD) * 100.0), 2)
    return None


def _strip_event_prefix(raw: bytes) -> Tuple[Optional[bytes], bytes]:
    """Return (8-byte event discriminator, payload) from raw Anchor event bytes."""
    if len(raw) < 8:
        return None, b""
    if raw.startswith(ANCHOR_CPI_EVENT_TAG):
        if len(raw) < 16:
            return None, b""
        return raw[8:16], raw[16:]
    return raw[:8], raw[8:]


def decode_create_event_bytes(
    raw: bytes,
    *,
    signature: str,
    slot: int,
    fallback_timestamp: Optional[datetime] = None,
) -> Optional[ParsedCreateEvent]:
    disc, payload = _strip_event_prefix(raw)
    if disc != EVENT_CREATE_DISCRIMINATOR:
        return None
    try:
        r = _BorshReader(payload)
        name = r.read_string()
        symbol = r.read_string()
        uri = r.read_string()
        mint = r.read_pubkey()
        bonding_curve = r.read_pubkey()
        user = r.read_pubkey()
        ts = fallback_timestamp or datetime.now(timezone.utc)
        return ParsedCreateEvent(
            mint=mint,
            bonding_curve=bonding_curve,
            creator_wallet=user,
            name=name,
            symbol=symbol,
            uri=uri,
            signature=signature,
            slot=slot,
            timestamp=ts,
        )
    except Exception:
        return None


def decode_trade_event_bytes(
    raw: bytes,
    *,
    signature: str,
    slot: int,
    fallback_timestamp: Optional[datetime] = None,
) -> Optional[ParsedTradeEvent]:
    disc, payload = _strip_event_prefix(raw)
    if disc != EVENT_TRADE_DISCRIMINATOR:
        return None
    try:
        r = _BorshReader(payload)
        mint = r.read_pubkey()
        sol_lamports = r.read_u64()
        token_raw = r.read_u64()
        is_buy = r.read_bool()
        user = r.read_pubkey()
        ts_unix = r.read_i64()
        v_sol_raw = r.read_u64()
        v_tok_raw = r.read_u64()

        r_sol: Optional[float] = None
        r_tok: Optional[float] = None
        if r.remaining >= 16:
            r_sol = r.read_u64() / LAMPORTS_PER_SOL
            r_tok = r.read_u64() / PUMP_TOKEN_SCALE

        sol_amount = sol_lamports / LAMPORTS_PER_SOL
        token_amount = token_raw / PUMP_TOKEN_SCALE
        v_sol = v_sol_raw / LAMPORTS_PER_SOL
        v_tok = v_tok_raw / PUMP_TOKEN_SCALE

        if 1_600_000_000 <= ts_unix <= 2_500_000_000:
            ts = datetime.fromtimestamp(ts_unix, tz=timezone.utc)
        else:
            ts = fallback_timestamp or datetime.now(timezone.utc)

        price_sol = compute_spot_price_sol(v_sol, v_tok)
        progress = compute_curve_progress_pct(r_sol, r_tok, complete=False)

        return ParsedTradeEvent(
            mint=mint,
            wallet=user,
            is_buy=is_buy,
            sol_amount=sol_amount,
            token_amount=token_amount,
            virtual_sol_reserves=v_sol,
            virtual_token_reserves=v_tok,
            real_sol_reserves=r_sol,
            real_token_reserves=r_tok,
            price_sol=price_sol,
            bonding_curve_progress_pct=progress,
            signature=signature,
            slot=slot,
            timestamp=ts,
        )
    except Exception:
        return None


def decode_complete_event_bytes(
    raw: bytes,
    *,
    signature: str,
    slot: int,
    fallback_timestamp: Optional[datetime] = None,
) -> Optional[ParsedCompleteEvent]:
    disc, payload = _strip_event_prefix(raw)
    if disc != EVENT_COMPLETE_DISCRIMINATOR:
        return None
    try:
        r = _BorshReader(payload)
        user = r.read_pubkey()
        mint = r.read_pubkey()
        bonding_curve = r.read_pubkey()
        ts_unix = r.read_i64()
        if 1_600_000_000 <= ts_unix <= 2_500_000_000:
            ts = datetime.fromtimestamp(ts_unix, tz=timezone.utc)
        else:
            ts = fallback_timestamp or datetime.now(timezone.utc)
        return ParsedCompleteEvent(
            mint=mint,
            bonding_curve=bonding_curve,
            user=user,
            timestamp=ts,
            signature=signature,
            slot=slot,
        )
    except Exception:
        return None


def decode_bonding_curve_account(b64_data: str) -> Optional[ParsedBondingCurveState]:
    """Decode raw base64 account data of a Pump.fun BondingCurve PDA."""
    try:
        raw = base64.b64decode(b64_data)
    except Exception:
        return None
    if len(raw) < 49:
        return None
    if raw[:8] != ACCOUNT_BONDING_CURVE_DISCRIMINATOR:
        return None
    try:
        r = _BorshReader(raw, offset=8)
        v_tok = r.read_u64() / PUMP_TOKEN_SCALE
        v_sol = r.read_u64() / LAMPORTS_PER_SOL
        r_tok = r.read_u64() / PUMP_TOKEN_SCALE
        r_sol = r.read_u64() / LAMPORTS_PER_SOL
        supply = r.read_u64() / PUMP_TOKEN_SCALE
        complete = r.read_bool()
        price_sol = compute_spot_price_sol(v_sol, v_tok)
        progress = compute_curve_progress_pct(r_sol, r_tok, complete=complete) or 0.0
        return ParsedBondingCurveState(
            virtual_token_reserves=v_tok,
            virtual_sol_reserves=v_sol,
            real_token_reserves=r_tok,
            real_sol_reserves=r_sol,
            token_total_supply=supply,
            complete=complete,
            price_sol=price_sol,
            bonding_curve_progress_pct=progress,
        )
    except Exception:
        return None


def parse_program_logs(
    logs: List[str],
    *,
    signature: str,
    slot: int,
    fallback_timestamp: Optional[datetime] = None,
) -> Dict[str, List[Any]]:
    """Parse Pump.fun Anchor events from Solana transaction/logsSubscribe log lines."""
    creates: List[ParsedCreateEvent] = []
    trades: List[ParsedTradeEvent] = []
    completes: List[ParsedCompleteEvent] = []
    saw_create_instruction = False

    for line in logs:
        if "Instruction: Create" in line:
            saw_create_instruction = True
        if not line.startswith("Program data: "):
            continue
        b64_str = line[len("Program data: ") :].strip()
        try:
            raw = base64.b64decode(b64_str)
        except Exception:
            continue

        ce = decode_create_event_bytes(
            raw, signature=signature, slot=slot, fallback_timestamp=fallback_timestamp
        )
        if ce is not None:
            creates.append(ce)
            continue

        te = decode_trade_event_bytes(
            raw, signature=signature, slot=slot, fallback_timestamp=fallback_timestamp
        )
        if te is not None:
            trades.append(te)
            continue

        comp = decode_complete_event_bytes(
            raw, signature=signature, slot=slot, fallback_timestamp=fallback_timestamp
        )
        if comp is not None:
            completes.append(comp)

    return {
        "creates": creates,
        "trades": trades,
        "completes": completes,
        "needs_tx_fetch": saw_create_instruction and not creates,
    }


def parse_get_transaction_response(tx_result: Dict[str, Any], signature: str) -> Dict[str, List[Any]]:
    """Parse Pump.fun events from a full getTransaction (jsonParsed) RPC response.

    Inspects both meta.logMessages and CPI inner instructions + top-level create instructions.
    """
    meta = tx_result.get("meta") or {}
    if meta.get("err") is not None:
        return {"creates": [], "trades": [], "completes": []}

    slot = int(tx_result.get("slot") or 0)
    block_time = tx_result.get("blockTime")
    ts = (
        datetime.fromtimestamp(int(block_time), tz=timezone.utc)
        if block_time is not None
        else datetime.now(timezone.utc)
    )

    logs = meta.get("logMessages") or []
    parsed = parse_program_logs(logs, signature=signature, slot=slot, fallback_timestamp=ts)
    creates: List[ParsedCreateEvent] = list(parsed["creates"])
    trades: List[ParsedTradeEvent] = list(parsed["trades"])
    completes: List[ParsedCompleteEvent] = list(parsed["completes"])

    # Also check innerInstructions for Anchor emit_cpi! events
    for group in meta.get("innerInstructions") or []:
        for ix in group.get("instructions") or []:
            if ix.get("programId") != PUMP_FUN_PROGRAM_ID:
                continue
            data_b58 = ix.get("data")
            if not isinstance(data_b58, str):
                continue
            try:
                raw = base58.b58decode(data_b58)
            except Exception:
                continue
            ce = decode_create_event_bytes(raw, signature=signature, slot=slot, fallback_timestamp=ts)
            if ce and not any(c.mint == ce.mint for c in creates):
                creates.append(ce)
                continue
            te = decode_trade_event_bytes(raw, signature=signature, slot=slot, fallback_timestamp=ts)
            if te:
                trades.append(te)
                continue
            comp = decode_complete_event_bytes(raw, signature=signature, slot=slot, fallback_timestamp=ts)
            if comp:
                completes.append(comp)

    # Fallback: decode top-level create / create_v2 instruction directly if event not emitted in logs
    if not creates:
        message = (tx_result.get("transaction") or {}).get("message") or {}
        for ix in message.get("instructions") or []:
            if ix.get("programId") != PUMP_FUN_PROGRAM_ID:
                continue
            data_b58 = ix.get("data")
            accounts = ix.get("accounts") or []
            if not isinstance(data_b58, str) or len(accounts) < 8:
                continue
            try:
                raw = base58.b58decode(data_b58)
            except Exception:
                continue
            if raw[:8] in (IX_CREATE_DISCRIMINATOR, IX_CREATE_V2_DISCRIMINATOR):
                try:
                    r = _BorshReader(raw, offset=8)
                    name = r.read_string()
                    symbol = r.read_string()
                    uri = r.read_string()
                    mint = accounts[0]
                    bonding_curve = accounts[2] if len(accounts) > 2 else accounts[1]
                    # In verified create account order: 0=mint, 1=mint_authority or bonding_curve, 7=user
                    # Account order from docs: 0=mint, 1=bonding_curve, 2=associated_bonding_curve, ..., 6 or 7=user
                    creator_wallet = accounts[7] if len(accounts) > 7 else accounts[6]
                    creates.append(
                        ParsedCreateEvent(
                            mint=mint,
                            bonding_curve=accounts[1],
                            creator_wallet=creator_wallet,
                            name=name,
                            symbol=symbol,
                            uri=uri,
                            signature=signature,
                            slot=slot,
                            timestamp=ts,
                        )
                    )
                except Exception:
                    continue

    return {"creates": creates, "trades": trades, "completes": completes}
