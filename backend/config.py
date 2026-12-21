"""Application configuration using Pydantic Settings.

Secrets are loaded strictly from environment variables / .env.
No private keys or live-trading wallet credentials are accepted or supported.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Dict, List

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ScoringWeights(BaseModel):
    """Configurable 100-point opportunity scoring weights."""

    trading_volume_acceleration: float = Field(default=20.0, ge=0.0, le=100.0)
    unique_buyer_growth: float = Field(default=20.0, ge=0.0, le=100.0)
    buy_sell_activity: float = Field(default=15.0, ge=0.0, le=100.0)
    holder_distribution: float = Field(default=15.0, ge=0.0, le=100.0)
    creator_wallet_history: float = Field(default=10.0, ge=0.0, le=100.0)
    liquidity_exit_conditions: float = Field(default=10.0, ge=0.0, le=100.0)
    organic_community_activity: float = Field(default=10.0, ge=0.0, le=100.0)

    def total(self) -> float:
        return (
            self.trading_volume_acceleration
            + self.unique_buyer_growth
            + self.buy_sell_activity
            + self.holder_distribution
            + self.creator_wallet_history
            + self.liquidity_exit_conditions
            + self.organic_community_activity
        )


class StrategyConfig(BaseModel):
    """Configurable exit parameters for the four independent paper-trading strategies."""

    strategy_a_stop_loss_pct: float = Field(default=-20.0, le=-1.0, ge=-99.0)
    strategy_a_take_profit_pct: float = Field(default=40.0, ge=1.0, le=1000.0)
    strategy_b_activation_pct: float = Field(default=20.0, ge=1.0, le=1000.0)
    strategy_b_trailing_drawdown_pct: float = Field(default=12.0, ge=1.0, le=90.0)
    strategy_b_hard_stop_loss_pct: float = Field(default=-25.0, le=-1.0, ge=-99.0)
    strategy_c_exit_minutes: int = Field(default=15, ge=1, le=240)
    strategy_d_max_hold_minutes: int = Field(default=60, ge=5, le=1440)


class Settings(BaseSettings):
    """Main application settings loaded from .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Environment & Storage
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    database_url: str = Field(default="sqlite+aiosqlite:///./data/ayolyn.db")

    # Helius / Solana RPC & WebSocket
    helius_api_key: str = Field(default="")
    solana_rpc_url: str = Field(default="")
    solana_ws_url: str = Field(default="")
    solana_fallback_rpc_url: str = Field(default="https://api.mainnet-beta.solana.com")
    solana_fallback_ws_url: str = Field(default="wss://api.mainnet-beta.solana.com")

    # DexScreener
    dexscreener_base_url: str = Field(default="https://api.dexscreener.com")

    # Telegram
    telegram_enabled: bool = Field(default=False)
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    # Optional Free Gemini AI API Key for AI Copywriter & Intelligence Agent
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")

    # Scanner & Monitoring
    target_max_launch_age_seconds: int = Field(default=300, ge=30, le=3600)
    monitor_poll_interval_seconds: int = Field(default=15, ge=5, le=300)
    monitor_shortlist_duration_seconds: int = Field(default=3600, ge=300, le=86400)
    rpc_max_rps: float = Field(default=8.0, ge=0.5, le=50.0)
    dexscreener_max_rpm: int = Field(default=240, ge=10, le=300)

    # Opportunity Scoring Thresholds
    score_watchlist_threshold: float = Field(default=50.0, ge=0.0, le=100.0)
    score_opportunity_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    score_high_priority_threshold: float = Field(default=85.0, ge=0.0, le=100.0)

    # Paper Trading (SIMULATED ONLY — $0 REAL MONEY)
    paper_trading_enabled: bool = Field(default=True)
    paper_starting_balance_usd: float = Field(default=100.0, ge=1.0, le=1_000_000.0)
    paper_position_size_usd: float = Field(default=5.0, ge=0.5, le=100_000.0)
    paper_max_concurrent_positions: int = Field(default=5, ge=1, le=50)
    paper_slippage_bps: float = Field(default=150.0, ge=0.0, le=5000.0)
    paper_fee_bps: float = Field(default=100.0, ge=0.0, le=2000.0)
    paper_price_impact_coeff: float = Field(default=0.5, ge=0.0, le=10.0)

    # Local API
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1024, le=65535)
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Nested default configs
    scoring_weights: ScoringWeights = Field(default_factory=ScoringWeights)
    strategy_config: StrategyConfig = Field(default_factory=StrategyConfig)

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            return "INFO"
        return upper

    @property
    def effective_rpc_url(self) -> str:
        if self.solana_rpc_url and "your_helius_api_key_here" not in self.solana_rpc_url:
            return self.solana_rpc_url
        if self.helius_api_key and self.helius_api_key != "your_helius_api_key_here":
            return f"https://mainnet.helius-rpc.com/?api-key={self.helius_api_key}"
        return self.solana_fallback_rpc_url

    @property
    def effective_ws_url(self) -> str:
        if self.solana_ws_url and "your_helius_api_key_here" not in self.solana_ws_url:
            return self.solana_ws_url
        if self.helius_api_key and self.helius_api_key != "your_helius_api_key_here":
            return f"wss://mainnet.helius-rpc.com/?api-key={self.helius_api_key}"
        return self.solana_fallback_ws_url

    @property
    def has_helius_key(self) -> bool:
        return bool(
            self.helius_api_key and self.helius_api_key != "your_helius_api_key_here"
        ) or ("helius-rpc.com" in self.effective_rpc_url and "your_helius_api_key_here" not in self.effective_rpc_url)

    @property
    def has_telegram_credentials(self) -> bool:
        return (
            self.telegram_enabled
            and bool(self.telegram_bot_token)
            and self.telegram_bot_token != "your_telegram_bot_token_here"
            and bool(self.telegram_chat_id)
            and self.telegram_chat_id != "your_telegram_chat_id_here"
        )

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key) and self.gemini_api_key != "your_gemini_api_key_here"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def public_settings_dict(self) -> Dict[str, object]:
        """Return safe, non-secret settings for API/UI consumption."""
        return {
            "target_max_launch_age_seconds": self.target_max_launch_age_seconds,
            "monitor_poll_interval_seconds": self.monitor_poll_interval_seconds,
            "monitor_shortlist_duration_seconds": self.monitor_shortlist_duration_seconds,
            "score_watchlist_threshold": self.score_watchlist_threshold,
            "score_opportunity_threshold": self.score_opportunity_threshold,
            "score_high_priority_threshold": self.score_high_priority_threshold,
            "paper_trading_enabled": self.paper_trading_enabled,
            "paper_starting_balance_usd": self.paper_starting_balance_usd,
            "paper_position_size_usd": self.paper_position_size_usd,
            "paper_max_concurrent_positions": self.paper_max_concurrent_positions,
            "paper_slippage_bps": self.paper_slippage_bps,
            "paper_fee_bps": self.paper_fee_bps,
            "paper_price_impact_coeff": self.paper_price_impact_coeff,
            "telegram_enabled": self.telegram_enabled,
            "telegram_configured": self.has_telegram_credentials,
            "helius_configured": self.has_helius_key,
            "gemini_configured": self.has_gemini_key,
            "rpc_max_rps": self.rpc_max_rps,
            "dexscreener_max_rpm": self.dexscreener_max_rpm,
            "scoring_weights": self.scoring_weights.model_dump(),
            "strategy_config": self.strategy_config.model_dump(),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
