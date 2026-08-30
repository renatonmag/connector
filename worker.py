import argparse
import logging
import signal
import sys
from pathlib import Path

from dotenv import load_dotenv

from connector.config import CONFIG_PATH, ConfigError, load_config
from connector.logging import configure_logging
from connector.mt5_client import MetaTraderClient, MetaTraderError, MetaTraderUnhealthy
from connector.supabase_client import SupabaseConfigError, SupabaseWriter
from connector.sync import SyncWorker


logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync MetaTrader candles to Supabase.")
    parser.add_argument("--once", action="store_true", help="Run one synchronization cycle and exit.")
    parser.add_argument(
        "--config",
        type=Path,
        default=CONFIG_PATH,
        metavar="PATH",
        help="Path to the configuration file (default: config.json).",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    configure_logging()
    args = parse_args()

    mt5_client: MetaTraderClient | None = None

    try:
        logger.info("worker_starting", extra={"event": "worker_starting", "once": args.once})

        config = load_config(args.config)
        logger.info(
            "config_loaded",
            extra={
                "event": "config_loaded",
                "interval_ms": config.interval_ms,
                "lookback": config.lookback,
                "subscription_count": len(config.subscriptions),
                "supabase_table": config.supabase.table,
                "unhealthy_after_ms": config.unhealthy_after_ms,
            },
        )

        mt5_client = MetaTraderClient(
            path=config.metatrader.path,
            max_attempts=config.metatrader.max_attempts,
            retry_delay_ms=config.metatrader.retry_delay_ms,
            retry_max_delay_ms=config.metatrader.retry_max_delay_ms,
            reconnect_cooldown_ms=config.metatrader.reconnect_cooldown_ms,
            call_timeout_ms=config.metatrader.call_timeout_ms,
            shutdown_timeout_ms=config.metatrader.shutdown_timeout_ms,
        )
        mt5_client.initialize()
        logger.info("mt5_initialized", extra={"event": "mt5_initialized"})

        supabase_writer = SupabaseWriter.from_environment(config.supabase.table)
        logger.info("supabase_initialized", extra={"event": "supabase_initialized"})

        worker = SyncWorker(config, mt5_client, supabase_writer)

        def request_shutdown(signum, _frame) -> None:
            logger.info("worker_shutdown_requested", extra={"event": "worker_shutdown_requested", "signal": signum})
            worker.request_stop()

        signal.signal(signal.SIGINT, request_shutdown)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, request_shutdown)

        if args.once:
            worker.run_once()
        else:
            worker.run_forever()

        logger.info("worker_stopped", extra={"event": "worker_stopped"})
        return 0
    except MetaTraderUnhealthy as exc:
        # The terminal is wedged. Exit non-zero so the supervisor restarts us.
        logger.error("worker_unhealthy", extra={"event": "worker_unhealthy", "error": str(exc)})
        return 1
    except (ConfigError, MetaTraderError, SupabaseConfigError) as exc:
        logger.error("worker_startup_failed", extra={"event": "worker_startup_failed", "error": str(exc)})
        return 1
    except Exception:
        logger.exception("worker_failed", extra={"event": "worker_failed"})
        return 1
    finally:
        if mt5_client is not None:
            mt5_client.shutdown()


if __name__ == "__main__":
    sys.exit(main())
