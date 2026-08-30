# MetaTrader Candle Connector

Reads market candles from a MetaTrader 5 terminal and synchronizes them into a
Supabase table. One worker process fetches the most recent candles for each
configured subscription on a fixed interval and upserts them, so open candles
are corrected in place as they close.

`CONTEXT.md` defines the vocabulary this project uses (candle, subscription,
lookback, synchronization cycle). Read it before changing behavior.

## How it works

Each **synchronization cycle** walks the configured **subscriptions** in order.
For each one it asks MetaTrader for the latest `lookback + 1` candles and
upserts them into the **candle table**, keyed on `(symbol, timeframe, time)`.
Writes are idempotent: re-synchronizing a candle updates its OHLC and volume
rather than inserting a duplicate. Synchronization never deletes.

A failing subscription is logged and skipped; the cycle continues with the next
one.

## Requirements

- A MetaTrader 5 terminal, **already running**, logged in to an account that has
  the configured symbols in its Market Watch. The connector attaches to it and
  never launches or closes it; start it before the worker.
- **The account must not be logged in anywhere else** — not the mobile app, not a
  second terminal. The broker kicks duplicate sessions, and the terminal stops
  answering IPC while it reconnects and re-synchronizes its symbols, which
  surfaces here as `-10002 IPC recv failed`. To check, look for `connection to
  <server> lost` in the terminal's own log (`logs/YYYYMMDD.log` in the terminal
  directory, UTF-16 encoded). A healthy day has none.
- Windows Python 3.11 with the packages in `requirements.txt`.
- A Supabase project with the candle table created (see `docs/schema.sql`).

The `MetaTrader5` package is Windows-only and talks to the terminal over local
IPC, so the worker must run on the same machine and — on Linux — inside the same
Wine prefix as the terminal.

## Configuration

Non-secret settings live in `config.json`:

| Key                        | Meaning                                                                   |
| -------------------------- | ------------------------------------------------------------------------- |
| `interval_ms`              | Delay between cycles, in milliseconds.                                     |
| `lookback`                 | Previous candles to synchronize in addition to the latest one.             |
| `unhealthy_after_ms`       | Time with no answer from the terminal before exiting `1` (`0` disables).   |
| `metatrader.path`          | Path to `terminal64.exe`. Leave unset — see below.                         |
| `metatrader.max_attempts`  | Fetch attempts per subscription, reconnecting between them (default `3`).  |
| `metatrader.retry_delay_ms`| First pause between attempts; doubles per attempt (default `2000`).        |
| `metatrader.retry_max_delay_ms` | Cap for that pause (default `8000`).                                  |
| `metatrader.reconnect_cooldown_ms` | Wait between reconnect attempts once the link is lost (default `5000`). |
| `metatrader.call_timeout_ms` | Deadline for a single terminal call (default `10000`).                   |
| `metatrader.shutdown_timeout_ms` | Deadline for closing the connection at exit (default `5000`).        |
| `supabase.table`           | Table that receives candles (default `candles`).                           |
| `subscriptions[]`          | One `symbol` + `timeframe` + `include_volume` per stream.                  |

Timeframes are canonical MetaTrader identifiers (`M5`, `H1`, `D1`, …); `5M`-style
aliases are accepted and normalized. Two subscriptions cannot share the same
symbol and timeframe. `include_volume: false` synchronizes the candle with a null
volume.

Leave `metatrader.path` unset. Setting it makes the MetaTrader library *own* the
terminal process: closing the connection terminates the terminal and connecting
relaunches it, so every recovery attempt costs a restart and a full
re-synchronization of every symbol the account carries (73,000+ on a Brazilian
broker). Attaching to a terminal you started yourself avoids all of it.

`config.fx.json` is a second profile for the Exness terminal; select it with
`--config`.

Secrets go in `.env`, which is gitignored:

```
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-service-role-key
```

`SUPABASE_KEY` must be the **service role** key. The table has row level
security enabled, so the anon/publishable key is rejected with
`42501 new row violates row-level security policy`.

## Database

Create the table once, before the first run:

```bash
psql "$DATABASE_URL" -f docs/schema.sql
```

Or paste `docs/schema.sql` into the Supabase SQL editor. The primary key on
`(symbol, timeframe, time)` is what makes the upsert resolve against candle
identity — without it, every cycle inserts duplicates.

The connector does not create or migrate this schema; it only writes to it.

## Running

### On Windows

```bash
python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt
```

```bash
python worker.py
```

Add `--once` to run a single cycle and exit, or `--config config.fx.json` to use
another profile. The worker stops cleanly on Ctrl-C or SIGTERM, finishing the
cycle in flight.

Run it under something that restarts it. The worker recovers from a broken link
on its own, but a terminal wedged at the IPC level cannot be repaired from inside
the process, so after `unhealthy_after_ms` without a single answer it logs
`mt5_unhealthy` and exits `1` for a supervisor to deal with:

```bash
until python worker.py; do sleep 5; done
```

### On Linux, through Bottles

`run-in-bottle.sh` runs `worker.py` with the Windows Python inside the Wine
prefix that hosts the terminal, passing its arguments through:

```bash
./run-in-bottle.sh --once
```

It `exec`s the worker once, so supervise it the same way as above:

```bash
until ./run-in-bottle.sh; do sleep 5; done
```

The bottle name, Wine runner, and Windows Python path are variables at the top of
the script. Two things have to be true in that prefix:

- **The project directory must be visible to the Bottles flatpak**, once:

  ```bash
  flatpak override --user --filesystem="$PWD" com.usebottles.bottles
  ```

- **The terminal and the worker must use the same Wine runner.** The terminal's
  wineserver owns the prefix, and a different Wine refuses to talk to it —
  `wine client error:0: version mismatch`. `run-in-bottle.sh` reads the runner
  from the bottle's own `bottle.yml`, so upgrading it in Bottles needs no change
  here; set `RUNNER=<runner>` to override for one run. Recent terminal builds
  also log `unstable and unsupported Wine 8.0 ..., please upgrade to Wine 10.0 or
  later` at startup, which is worth heeding: on Wine 8.0 this terminal dropped
  its broker connection ~111 times a day, and each drop resynchronizes every
  symbol and answers the Python API with `-10002` while it does.

- **numpy must be below 2.x.** numpy 2 calls `ucrtbase.dll.crealf`, which Wine
  does not implement, and `import MetaTrader5` aborts the process:

  ```bash
  wine python.exe -m pip install "numpy<2"
  ```

## Filling a gap after downtime

The worker always fetches a fixed `lookback + 1` candles from the current bar and
never reads back from the database, so it does not know when it last ran. To
cover a gap, run one cycle with a `lookback` large enough to reach back past it.

Because the upsert is idempotent, over-fetching is free apart from bandwidth —
pick a generous number rather than an exact one.

Candles per day: M5 288, M15 96, H1 24, D1 1. Multiply by the days of downtime
and round up.

```bash
./run-in-bottle.sh --once --config config.backfill.json
```

Keep a profile with a large `lookback` (say `20000`, roughly two and a half
months of M5) so backfilling never means editing the live config. Then start the
steady-state loop with the normal small `lookback`:

```bash
./run-in-bottle.sh
```

Fetch counts are capped by the history the terminal actually holds — asking for
20,000 H1 candles returns however many exist, which is not an error.

Leaving a large `lookback` set for continuous running works but re-uploads the
whole window every cycle. Keep it small (`2` is enough to correct the open candle
and the one before it) once the backfill is done.

## Logs

The worker logs one JSON object per line: `cycle_started`, then
`subscription_fetch_started` and `subscription_upsert_succeeded` (with
`row_count`) per subscription, then `cycle_finished`. Failures appear as
`subscription_failed` with a traceback, and startup problems as
`worker_startup_failed`. The process exits `1` if configuration, MetaTrader, or
Supabase setup fails.

A broken IPC link to the terminal (error codes `-10000` to `-10005`, typically
`-10002 IPC recv failed` while the terminal is reconnecting to the broker) is
retried, and each attempt logs `mt5_connection_retry` with the pause before it.
Every retry goes through a fresh connection: those codes mean the pipe itself is
broken, so the same pipe cannot answer the second call — it returns another error
at best, and never returns at worst. A subscription only reports
`subscription_failed` (with `reason: "metatrader"`) once the retries are
exhausted. Errors that are not connection failures — an unknown symbol, for
instance — fail immediately without retrying, and everything downstream of the
fetch fails as `reason: "other"`.

The connector never closes or restarts the terminal to recover; it only drops its
own handle and re-initializes. Once a subscription has spent its retries, the
reconnect cooldown starts, so the rest of the cycle fails fast with `MetaTrader is
not connected; next reconnect attempt in Ns` instead of each subscription
rediscovering the outage on its own. `mt5_reconnect_failed` carries the terminal's
own error code. The worker resumes by itself once the terminal answers again.

No terminal call is allowed to run forever. Each one runs against
`call_timeout_ms`; past it the connector logs `mt5_call_timeout`, abandons the
call, and drops the connection. Because that abandoned call still owns the single
IPC pipe, no further call is issued until it returns — the next attempts fail with
`previous MetaTrader call ... is still pending`. If the terminal never answers
again, `unhealthy_after_ms` without a single successful fetch ends in
`mt5_unhealthy` (carrying `outage_ms`), `worker_unhealthy`, and exit `1`. That
window is wall clock, not cycles: how long the outage lasted is what says the
terminal is gone, while the number of cycles that fit in it only says how short
`interval_ms` is. It must be longer than `reconnect_cooldown_ms` -- a shorter one
would exit before ever retrying the connection, and the configuration is rejected.
Supabase failures never count towards it: they say nothing about the terminal.

While the cooldown runs, each subscription logs one plain `subscription_failed`
warning (`MetaTrader is not connected; next reconnect attempt in Ns`) without a
traceback. Tracebacks are kept for failures that are not an expected wait.

Recurring `-10002` is a symptom, not a connector fault. Check the terminal's log
for repeated `connection to <server> lost` before tuning anything here.
