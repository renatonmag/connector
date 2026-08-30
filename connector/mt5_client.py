import logging
import threading
import time
from typing import Any

from connector.config import Subscription


logger = logging.getLogger(__name__)


TIMEFRAME_CONSTANTS = {
    "M1": "TIMEFRAME_M1",
    "M2": "TIMEFRAME_M2",
    "M3": "TIMEFRAME_M3",
    "M4": "TIMEFRAME_M4",
    "M5": "TIMEFRAME_M5",
    "M6": "TIMEFRAME_M6",
    "M10": "TIMEFRAME_M10",
    "M12": "TIMEFRAME_M12",
    "M15": "TIMEFRAME_M15",
    "M20": "TIMEFRAME_M20",
    "M30": "TIMEFRAME_M30",
    "H1": "TIMEFRAME_H1",
    "H2": "TIMEFRAME_H2",
    "H3": "TIMEFRAME_H3",
    "H4": "TIMEFRAME_H4",
    "H6": "TIMEFRAME_H6",
    "H8": "TIMEFRAME_H8",
    "H12": "TIMEFRAME_H12",
    "D1": "TIMEFRAME_D1",
    "W1": "TIMEFRAME_W1",
    "MN1": "TIMEFRAME_MN1",
}


# Errors that mean the IPC link to the terminal is broken rather than that the
# request itself was wrong. Reconnecting is the only thing that can fix them.
CONNECTION_ERROR_CODES = frozenset(
    {
        -10000,  # RES_E_INTERNAL_FAIL
        -10001,  # RES_E_INTERNAL_FAIL_SEND
        -10002,  # RES_E_INTERNAL_FAIL_RECEIVE
        -10003,  # RES_E_INTERNAL_FAIL_INIT
        -10004,  # RES_E_INTERNAL_FAIL_CONNECT
        -10005,  # RES_E_INTERNAL_FAIL_TIMEOUT
    }
)


class MetaTraderError(Exception):
    pass


class MetaTraderUnavailable(MetaTraderError):
    """The terminal is known to be down and the cooldown has not elapsed yet.

    An expected wait rather than a surprise, so callers log it plainly instead
    of with a traceback.
    """


class MetaTraderUnhealthy(MetaTraderError):
    """The terminal has been unreachable for long enough to give up on it.

    Raised out of the sync loop so the process exits non-zero and a supervisor
    can restart it: a terminal wedged at the IPC level is not something this
    process can fix from the inside.
    """


class MetaTraderClient:
    def __init__(
        self,
        path: str | None = None,
        max_attempts: int = 3,
        retry_delay_ms: int = 2000,
        retry_max_delay_ms: int = 8000,
        reconnect_cooldown_ms: int = 30_000,
        call_timeout_ms: int = 10_000,
        shutdown_timeout_ms: int = 5_000,
    ) -> None:
        self.path = path
        self.max_attempts = max_attempts
        self.retry_delay_ms = retry_delay_ms
        self.retry_max_delay_ms = retry_max_delay_ms
        self.reconnect_cooldown_ms = reconnect_cooldown_ms
        self.call_timeout_ms = call_timeout_ms
        self.shutdown_timeout_ms = shutdown_timeout_ms
        self._mt5: Any | None = None
        self._connect_failed_at: float | None = None
        self._pending_call: threading.Thread | None = None

    def _call(self, name: str, fn: Any, *args: Any) -> Any:
        """Run one terminal call with a deadline.

        The MetaTrader5 package has no timeout of its own: against a half-open
        IPC pipe a call blocks forever and takes the worker with it. Run it in a
        daemon thread the interpreter can leave behind, the same way shutdown()
        does.
        """
        if self._pending_call is not None:
            if self._pending_call.is_alive():
                # Every call shares one IPC pipe, so issuing another one while
                # the terminal is still holding the last would only wedge a
                # second thread.
                raise MetaTraderError(
                    f"previous MetaTrader call ({self._pending_call.name}) is still pending"
                )
            self._pending_call = None

        outcome: dict[str, Any] = {}

        def run() -> None:
            try:
                outcome["value"] = fn(*args)
            except BaseException as exc:  # noqa: BLE001 - reported to the caller
                outcome["error"] = exc

        thread = threading.Thread(target=run, name=name, daemon=True)
        thread.start()
        thread.join(timeout=self.call_timeout_ms / 1000)

        if thread.is_alive():
            self._pending_call = thread
            self._mark_connection_lost()
            logger.warning(
                "mt5_call_timeout",
                extra={
                    "event": "mt5_call_timeout",
                    "call": name,
                    "timeout_ms": self.call_timeout_ms,
                },
            )
            raise MetaTraderError(f"MetaTrader call {name} timed out after {self.call_timeout_ms} ms")

        if "error" in outcome:
            raise MetaTraderError(f"MetaTrader call {name} failed: {outcome['error']}") from outcome["error"]

        return outcome.get("value")

    def initialize(self) -> None:
        try:
            import MetaTrader5 as mt5
        except ImportError as exc:
            raise MetaTraderError("MetaTrader5 package is not installed") from exc

        if self.path:
            initialized = self._call("initialize", lambda: mt5.initialize(path=self.path))
        else:
            initialized = self._call("initialize", mt5.initialize)

        if not initialized:
            code, message = mt5.last_error()
            raise MetaTraderError(f"MetaTrader initialization failed: {code} {message}")

        self._mt5 = mt5

    def shutdown(self) -> None:
        """Close the connection at exit. Never blocks for more than the timeout.

        The terminal answers shutdown over the same IPC pipe as everything else,
        so a stalled terminal makes it block indefinitely. Run it in a daemon
        thread the interpreter can leave behind.
        """
        if self._mt5 is None:
            return

        mt5 = self._mt5
        self._mt5 = None

        thread = threading.Thread(target=mt5.shutdown, daemon=True)
        thread.start()
        thread.join(timeout=self.shutdown_timeout_ms / 1000)

        if thread.is_alive():
            logger.warning("mt5_shutdown_timeout", extra={"event": "mt5_shutdown_timeout"})

    def _forget_connection(self) -> None:
        """Drop our reference so the next fetch re-initializes.

        Deliberately does not call shutdown(): the terminal is unresponsive
        exactly when we get here, and with a launched terminal shutdown() also
        kills it, forcing a restart and a full symbol resynchronization.
        """
        self._mt5 = None

    def _mark_connection_lost(self) -> None:
        """Forget the connection and start the cooldown.

        Used once a subscription has spent its whole retry budget: without the
        cooldown every other subscription in the same cycle would rediscover the
        outage on its own and pay the same budget again.
        """
        self._forget_connection()
        self._connect_failed_at = time.monotonic()

    def _ensure_connected(self) -> None:
        """Reconnect if disconnected, at most once per cooldown after a failure."""
        if self._mt5 is not None:
            return

        # Only a failed connect starts the cooldown, so a plain IPC drop
        # reconnects immediately; an unreachable terminal is not relaunched
        # once per cycle.
        if self._connect_failed_at is not None:
            remaining = self.reconnect_cooldown_ms / 1000 - (
                time.monotonic() - self._connect_failed_at
            )
            if remaining > 0:
                raise MetaTraderUnavailable(
                    f"MetaTrader is not connected; next reconnect attempt in {remaining:.0f}s"
                )

        try:
            self.initialize()
        except MetaTraderError as exc:
            self._connect_failed_at = time.monotonic()
            logger.warning(
                "mt5_reconnect_failed",
                extra={"event": "mt5_reconnect_failed", "error": str(exc)},
            )
            raise

        self._connect_failed_at = None
        logger.info("mt5_reconnected", extra={"event": "mt5_reconnected"})

    def fetch_rates(self, subscription: Subscription, count: int) -> list[dict[str, Any]]:
        for attempt in range(1, self.max_attempts + 1):
            # Reconnects when a previous attempt dropped the connection. A
            # failure here (a dead terminal, or the cooldown) is not worth
            # retrying inside this loop.
            self._ensure_connected()

            timeframe = self._timeframe_constant(subscription.timeframe)

            # A timeout here propagates: _call has already dropped the
            # connection and armed the cooldown, and the wedged call still owns
            # the pipe, so there is nothing left to retry this cycle.
            rates = self._call(
                "copy_rates_from_pos",
                self._mt5.copy_rates_from_pos,
                subscription.symbol,
                timeframe,
                0,
                count,
            )

            if rates is not None:
                return self._rates_to_dicts(rates)

            code, message = self._mt5.last_error()

            if code in CONNECTION_ERROR_CODES:
                if attempt < self.max_attempts:
                    self._pause_before_retry(subscription, attempt, code)
                    continue

                # Out of retries: the connection looks genuinely gone, so drop
                # it and let the next cycle initialize a fresh one.
                self._mark_connection_lost()

            raise MetaTraderError(
                f"failed to fetch rates for {subscription.symbol}:{subscription.timeframe}: {code} {message}"
            )

        # The loop always returns or raises; max_attempts must be at least 1.
        raise MetaTraderError(f"invalid max_attempts: {self.max_attempts}")

    def _pause_before_retry(self, subscription: Subscription, attempt: int, code: int) -> None:
        delay_ms = min(self.retry_delay_ms * 2 ** (attempt - 1), self.retry_max_delay_ms)

        logger.warning(
            "mt5_connection_retry",
            extra={
                "event": "mt5_connection_retry",
                "symbol": subscription.symbol,
                "timeframe": subscription.timeframe,
                "attempt": attempt,
                "error_code": code,
                "delay_ms": delay_ms,
            },
        )

        # Drop the connection before retrying. These codes mean the IPC link
        # itself is broken, so the same link cannot answer the second call -- it
        # returns another error at best, and never returns at worst. The next
        # attempt goes through _ensure_connected() and gets a fresh one.
        self._forget_connection()
        time.sleep(delay_ms / 1000)

    def _timeframe_constant(self, timeframe: str) -> int:
        if self._mt5 is None:
            raise MetaTraderError("MetaTrader is not initialized")

        constant_name = TIMEFRAME_CONSTANTS[timeframe]
        try:
            return getattr(self._mt5, constant_name)
        except AttributeError as exc:
            raise MetaTraderError(f"MetaTrader package does not expose {constant_name}") from exc

    def _rates_to_dicts(self, rates) -> list[dict[str, Any]]:
        field_names = getattr(getattr(rates, "dtype", None), "names", None)
        if field_names:
            return [
                {
                    field: rate[field].item() if hasattr(rate[field], "item") else rate[field]
                    for field in field_names
                }
                for rate in rates
            ]

        return [dict(rate) for rate in rates]
