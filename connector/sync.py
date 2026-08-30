import logging
import time

from connector.config import Subscription, WorkerConfig
from connector.mapper import mt5_rates_to_supabase_rows
from connector.mt5_client import (
    MetaTraderClient,
    MetaTraderError,
    MetaTraderUnavailable,
    MetaTraderUnhealthy,
)
from connector.supabase_client import SupabaseWriter


logger = logging.getLogger(__name__)


class SyncWorker:
    def __init__(
        self,
        config: WorkerConfig,
        mt5_client: MetaTraderClient,
        supabase_writer: SupabaseWriter,
    ) -> None:
        self.config = config
        self.mt5_client = mt5_client
        self.supabase_writer = supabase_writer
        self._stop_requested = False
        self._cycle = 0
        self._failed_cycles = 0
        # The outage window starts at launch, not at the first failure.
        self._last_answer_at = time.monotonic()

    def request_stop(self) -> None:
        self._stop_requested = True

    def run_once(self) -> None:
        self._cycle += 1
        self.run_cycle(self._cycle)

    def run_forever(self) -> None:
        while not self._stop_requested:
            self.run_once()
            if self._stop_requested:
                break
            time.sleep(self.config.interval_ms / 1000)

    def run_cycle(self, cycle: int) -> None:
        fetch_count = self.config.lookback + 1
        logger.info(
            "cycle_started",
            extra={
                "event": "cycle_started",
                "cycle": cycle,
                "subscription_count": len(self.config.subscriptions),
                "fetch_count": fetch_count,
            },
        )

        answered: list[bool] = []
        for subscription in self.config.subscriptions:
            if self._stop_requested:
                break
            answered.append(self._process_subscription(cycle, subscription, fetch_count))

        logger.info("cycle_finished", extra={"event": "cycle_finished", "cycle": cycle})

        self._update_health(cycle, answered)

    def _update_health(self, cycle: int, answered: list[bool]) -> None:
        """Give up once the terminal has stopped answering for long enough.

        A wedged terminal is not something this process can repair from the
        inside, so it exits and lets a supervisor restart it. Measured in wall
        clock, not cycles: how long the outage has lasted is what says the
        terminal is gone, while the number of cycles that fit in it only says
        how short interval_ms is. Only MetaTrader counts here -- a Supabase
        outage is a different problem, and restarting would not fix it either.
        """
        if not answered:
            return

        if any(answered):
            self._failed_cycles = 0
            self._last_answer_at = time.monotonic()
            return

        self._failed_cycles += 1

        threshold_ms = self.config.unhealthy_after_ms
        outage_ms = int((time.monotonic() - self._last_answer_at) * 1000)

        if not threshold_ms or outage_ms < threshold_ms:
            return

        logger.error(
            "mt5_unhealthy",
            extra={
                "event": "mt5_unhealthy",
                "cycle": cycle,
                "outage_ms": outage_ms,
                "failed_cycles": self._failed_cycles,
                "threshold_ms": threshold_ms,
            },
        )
        raise MetaTraderUnhealthy(
            f"MetaTrader answered no subscription for {outage_ms / 1000:.0f}s "
            f"({self._failed_cycles} consecutive cycles)"
        )

    def _process_subscription(self, cycle: int, subscription: Subscription, fetch_count: int) -> bool:
        """Sync one subscription. Returns whether MetaTrader answered the fetch."""
        extra = {
            "cycle": cycle,
            "symbol": subscription.symbol,
            "timeframe": subscription.timeframe,
        }

        try:
            logger.info("subscription_fetch_started", extra={"event": "subscription_fetch_started", **extra})
            rates = self.mt5_client.fetch_rates(subscription, fetch_count)
        except MetaTraderUnavailable as exc:
            # An expected wait, logged once per subscription per cycle: a
            # traceback here would bury the reconnect attempts that matter.
            logger.warning(
                "subscription_failed",
                extra={
                    "event": "subscription_failed",
                    "reason": "metatrader",
                    "error": str(exc),
                    **extra,
                },
            )
            return False
        except MetaTraderError:
            logger.exception(
                "subscription_failed",
                extra={"event": "subscription_failed", "reason": "metatrader", **extra},
            )
            return False

        # The terminal answered, so nothing that fails below says anything about
        # its health -- a Supabase outage must not count towards giving up on it.
        try:
            if not rates:
                logger.warning("subscription_empty", extra={"event": "subscription_empty", **extra})
                return True

            rows = mt5_rates_to_supabase_rows(rates, subscription)
            self.supabase_writer.upsert_rows(rows)

            logger.info(
                "subscription_upsert_succeeded",
                extra={"event": "subscription_upsert_succeeded", "row_count": len(rows), **extra},
            )
        except Exception:
            logger.exception(
                "subscription_failed",
                extra={"event": "subscription_failed", "reason": "other", **extra},
            )

        return True
