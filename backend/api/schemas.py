"""Pydantic request/response schemas for the local FastAPI API."""

from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from backend.config import ScoringWeights, StrategyConfig


class SettingsUpdateRequest(BaseModel):
    """Sanitized runtime-configurable settings (no secret fields accepted here)."""

    score_watchlist_threshold: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    score_opportunity_threshold: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    score_high_priority_threshold: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    monitor_poll_interval_seconds: Optional[int] = Field(default=None, ge=5, le=300)
    monitor_shortlist_duration_seconds: Optional[int] = Field(default=None, ge=300, le=86400)
    paper_trading_enabled: Optional[bool] = None
    paper_starting_balance_usd: Optional[float] = Field(default=None, ge=1.0, le=1_000_000.0)
    paper_position_size_usd: Optional[float] = Field(default=None, ge=0.5, le=100_000.0)
    paper_max_concurrent_positions: Optional[int] = Field(default=None, ge=1, le=50)
    telegram_enabled: Optional[bool] = None
    scoring_weights: Optional[ScoringWeights] = None
    strategy_config: Optional[StrategyConfig] = None

    def to_clean_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in self.model_dump(exclude_none=True).items():
            out[k] = v
        return out


class AiChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=2000)
    platform: str = Field(default="twitter_thread")
    tone: str = Field(default="sharp_terminal")
    mint: Optional[str] = Field(default=None)
