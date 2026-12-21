"""Verified Solana and Pump.fun on-chain constants and Anchor discriminators.

All discriminators are computed deterministically from official Anchor conventions
using SHA-256 rather than hardcoded magic strings without provenance.
"""

from __future__ import annotations

import hashlib


def anchor_discriminator(namespace: str, name: str) -> bytes:
    """Compute the 8-byte Anchor discriminator: sha256('<namespace>:<name>')[:8]."""
    return hashlib.sha256(f"{namespace}:{name}".encode("utf-8")).digest()[:8]


# --- Verified Solana / Pump.fun Program IDs ---
PUMP_FUN_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
PUMP_SWAP_AMM_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
PUMP_GLOBAL_STATE_ADDRESS = "4wTV1YmiEkRvAtNtsSGPtUrqRYQMe5SKy2uB4Jjaxnjf"
MPL_TOKEN_METADATA_PROGRAM_ID = "metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s"
SYSTEM_PROGRAM_ID = "11111111111111111111111111111111"
SPL_TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
SOL_MINT_ADDRESS = "So11111111111111111111111111111111111111112"
RAYDIUM_SOL_USDC_PAIR = "58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUWBkwMihLYQo2"

# --- Verified Anchor Instruction Discriminators ---
IX_CREATE_DISCRIMINATOR = anchor_discriminator("global", "create")
IX_CREATE_V2_DISCRIMINATOR = anchor_discriminator("global", "create_v2")
IX_BUY_DISCRIMINATOR = anchor_discriminator("global", "buy")
IX_SELL_DISCRIMINATOR = anchor_discriminator("global", "sell")

# --- Verified Anchor Event Discriminators ---
# Standard Anchor CPI self-invocation event tag (sha256("anchor:event")[:8] little-endian constant)
ANCHOR_CPI_EVENT_TAG = bytes([228, 69, 165, 46, 81, 203, 154, 29])
EVENT_CREATE_DISCRIMINATOR = anchor_discriminator("event", "CreateEvent")
EVENT_TRADE_DISCRIMINATOR = anchor_discriminator("event", "TradeEvent")
EVENT_COMPLETE_DISCRIMINATOR = anchor_discriminator("event", "CompleteEvent")

# --- Verified Anchor Account Discriminators ---
ACCOUNT_BONDING_CURVE_DISCRIMINATOR = anchor_discriminator("account", "BondingCurve")

# --- Pump.fun Token & Bonding Curve Units ---
LAMPORTS_PER_SOL = 1_000_000_000
PUMP_TOKEN_DECIMALS = 6
PUMP_TOKEN_SCALE = 10**PUMP_TOKEN_DECIMALS
PUMP_INITIAL_REAL_TOKEN_RESERVES = 793_100_000 * PUMP_TOKEN_SCALE
PUMP_DEFAULT_TOTAL_SUPPLY = 1_000_000_000 * PUMP_TOKEN_SCALE
# Approximate real SOL reserves required to complete bonding curve (~85 SOL)
PUMP_GRADUATION_SOL_THRESHOLD = 85.0
