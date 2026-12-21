"""Recorded-format Pump.fun Anchor Borsh fixtures for deterministic unit testing."""

from __future__ import annotations

import base64
import struct

import base58

from backend.constants import (
    ACCOUNT_BONDING_CURVE_DISCRIMINATOR,
    EVENT_COMPLETE_DISCRIMINATOR,
    EVENT_CREATE_DISCRIMINATOR,
    EVENT_TRADE_DISCRIMINATOR,
    LAMPORTS_PER_SOL,
    PUMP_TOKEN_SCALE,
)


def _pack_string(s: str) -> bytes:
    raw = s.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def _pack_pubkey(addr: str) -> bytes:
    raw = base58.b58decode(addr)
    assert len(raw) == 32, f"Expected 32-byte pubkey, got {len(raw)}"
    return raw


def make_pubkey(seed_byte: int) -> str:
    return base58.b58encode(bytes([seed_byte]) * 32).decode("ascii")


def build_create_event_b64(
    *,
    name: str,
    symbol: str,
    uri: str,
    mint: str,
    bonding_curve: str,
    creator: str,
) -> str:
    payload = (
        EVENT_CREATE_DISCRIMINATOR
        + _pack_string(name)
        + _pack_string(symbol)
        + _pack_string(uri)
        + _pack_pubkey(mint)
        + _pack_pubkey(bonding_curve)
        + _pack_pubkey(creator)
    )
    return base64.b64encode(payload).decode("ascii")


def build_trade_event_b64(
    *,
    mint: str,
    sol_amount: float,
    token_amount: float,
    is_buy: bool,
    user: str,
    timestamp: int,
    virtual_sol_reserves: float = 32.0,
    virtual_token_reserves: float = 1_000_000_000.0,
    real_sol_reserves: float = 2.0,
    real_token_reserves: float = 750_000_000.0,
) -> str:
    payload = (
        EVENT_TRADE_DISCRIMINATOR
        + _pack_pubkey(mint)
        + struct.pack("<Q", int(sol_amount * LAMPORTS_PER_SOL))
        + struct.pack("<Q", int(token_amount * PUMP_TOKEN_SCALE))
        + struct.pack("<?", is_buy)
        + _pack_pubkey(user)
        + struct.pack("<q", timestamp)
        + struct.pack("<Q", int(virtual_sol_reserves * LAMPORTS_PER_SOL))
        + struct.pack("<Q", int(virtual_token_reserves * PUMP_TOKEN_SCALE))
        + struct.pack("<Q", int(real_sol_reserves * LAMPORTS_PER_SOL))
        + struct.pack("<Q", int(real_token_reserves * PUMP_TOKEN_SCALE))
    )
    return base64.b64encode(payload).decode("ascii")


def build_complete_event_b64(*, user: str, mint: str, bonding_curve: str, timestamp: int) -> str:
    payload = (
        EVENT_COMPLETE_DISCRIMINATOR
        + _pack_pubkey(user)
        + _pack_pubkey(mint)
        + _pack_pubkey(bonding_curve)
        + struct.pack("<q", timestamp)
    )
    return base64.b64encode(payload).decode("ascii")


def build_bonding_curve_account_b64(
    *,
    virtual_token_reserves: float = 950_000_000.0,
    virtual_sol_reserves: float = 40.0,
    real_token_reserves: float = 650_000_000.0,
    real_sol_reserves: float = 10.0,
    total_supply: float = 1_000_000_000.0,
    complete: bool = False,
) -> str:
    payload = (
        ACCOUNT_BONDING_CURVE_DISCRIMINATOR
        + struct.pack("<Q", int(virtual_token_reserves * PUMP_TOKEN_SCALE))
        + struct.pack("<Q", int(virtual_sol_reserves * LAMPORTS_PER_SOL))
        + struct.pack("<Q", int(real_token_reserves * PUMP_TOKEN_SCALE))
        + struct.pack("<Q", int(real_sol_reserves * LAMPORTS_PER_SOL))
        + struct.pack("<Q", int(total_supply * PUMP_TOKEN_SCALE))
        + struct.pack("<?", complete)
    )
    return base64.b64encode(payload).decode("ascii")
