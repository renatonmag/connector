from datetime import datetime, timezone
from typing import Any, Mapping

from connector.config import Subscription


def mt5_rate_to_supabase_row(rate: Mapping[str, Any], subscription: Subscription) -> dict[str, Any]:
    timestamp = datetime.fromtimestamp(int(rate["time"]), timezone.utc)

    return {
        "symbol": subscription.symbol,
        "timeframe": subscription.timeframe,
        "time": timestamp.isoformat().replace("+00:00", "Z"),
        "open": rate["open"],
        "high": rate["high"],
        "low": rate["low"],
        "close": rate["close"],
        "volume": rate["real_volume"] if subscription.include_volume else None,
    }


def mt5_rates_to_supabase_rows(rates: list[Mapping[str, Any]], subscription: Subscription) -> list[dict[str, Any]]:
    return [mt5_rate_to_supabase_row(rate, subscription) for rate in rates]

