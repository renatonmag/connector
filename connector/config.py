import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


CONFIG_PATH = Path("config.json")


TIMEFRAME_ALIASES = {
    "M1": "M1",
    "1M": "M1",
    "M2": "M2",
    "2M": "M2",
    "M3": "M3",
    "3M": "M3",
    "M4": "M4",
    "4M": "M4",
    "M5": "M5",
    "5M": "M5",
    "M6": "M6",
    "6M": "M6",
    "M10": "M10",
    "10M": "M10",
    "M12": "M12",
    "12M": "M12",
    "M15": "M15",
    "15M": "M15",
    "M20": "M20",
    "20M": "M20",
    "M30": "M30",
    "30M": "M30",
    "H1": "H1",
    "1H": "H1",
    "H2": "H2",
    "2H": "H2",
    "H3": "H3",
    "3H": "H3",
    "H4": "H4",
    "4H": "H4",
    "H6": "H6",
    "6H": "H6",
    "H8": "H8",
    "8H": "H8",
    "H12": "H12",
    "12H": "H12",
    "D1": "D1",
    "1D": "D1",
    "W1": "W1",
    "1W": "W1",
    "MN1": "MN1",
    "1MN": "MN1",
}


class ConfigError(Exception):
    pass


class MetaTraderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str | None = None
    max_attempts: int = Field(default=3, ge=1)
    retry_delay_ms: int = Field(default=2000, gt=0)
    retry_max_delay_ms: int = Field(default=8000, gt=0)
    reconnect_cooldown_ms: int = Field(default=5_000, ge=0)
    call_timeout_ms: int = Field(default=10_000, gt=0)
    shutdown_timeout_ms: int = Field(default=5_000, gt=0)

    @field_validator("path")
    @classmethod
    def trim_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class SupabaseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str = "candles"

    @field_validator("table")
    @classmethod
    def validate_table(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("supabase.table cannot be empty")
        return value


class Subscription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    include_volume: bool = True

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("symbol cannot be empty")
        return value

    @field_validator("timeframe")
    @classmethod
    def normalize_timeframe(cls, value: str) -> str:
        normalized = value.strip().upper()
        normalized = TIMEFRAME_ALIASES.get(normalized, normalized)
        if normalized not in TIMEFRAME_ALIASES.values():
            raise ValueError(f"unsupported timeframe: {value}")
        return normalized


class WorkerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interval_ms: int = Field(gt=0)
    lookback: int = Field(ge=0)
    # How long the terminal may go without answering a single fetch before the
    # worker gives up and exits for a supervisor. 0 disables it.
    unhealthy_after_ms: int = Field(default=300_000, ge=0)
    metatrader: MetaTraderConfig = Field(default_factory=MetaTraderConfig)
    supabase: SupabaseConfig = Field(default_factory=SupabaseConfig)
    subscriptions: list[Subscription] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unhealthy_after(self) -> "WorkerConfig":
        """Giving up faster than one reconnect attempt takes can never work.

        The worker would exit while the cooldown is still running, without ever
        having retried the connection.
        """
        cooldown_ms = self.metatrader.reconnect_cooldown_ms

        if self.unhealthy_after_ms and self.unhealthy_after_ms <= cooldown_ms:
            raise ValueError(
                f"unhealthy_after_ms ({self.unhealthy_after_ms}) must be greater than "
                f"metatrader.reconnect_cooldown_ms ({cooldown_ms}), "
                "otherwise the worker exits before it retries the connection"
            )

        return self

    @model_validator(mode="after")
    def validate_unique_subscriptions(self) -> "WorkerConfig":
        seen: set[tuple[str, str]] = set()
        duplicates: list[str] = []

        for subscription in self.subscriptions:
            key = (subscription.symbol, subscription.timeframe)
            if key in seen:
                duplicates.append(f"{subscription.symbol}:{subscription.timeframe}")
            seen.add(key)

        if duplicates:
            duplicate_list = ", ".join(sorted(duplicates))
            raise ValueError(f"duplicate subscriptions: {duplicate_list}")

        return self


def load_config(path: Path = CONFIG_PATH) -> WorkerConfig:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"missing config file: {path}") from exc

    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc

    try:
        return WorkerConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"invalid config in {path}: {exc}") from exc

