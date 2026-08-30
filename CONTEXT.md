# MetaTrader Candle Connector

This context covers the retrieval of market candles from MetaTrader and their synchronization into an external database. It exists to give the project a stable language for discussing market data without mixing in implementation details.

## Language

**Candle**:
A market data record for a specific `symbol`, `timeframe`, and MetaTrader-provided candle open `time`, represented as a UTC timestamp, carrying OHLC and volume values for that interval.
_Avoid_: Bar, kline, row

**Open Candle**:
A candle whose interval has not yet closed and whose OHLC and volume values are still expected to change on later synchronizations.
_Avoid_: Live bar, partial candle

**Volume**:
The MetaTrader real volume for a candle when the subscription includes volume; otherwise the candle has no volume value.
_Avoid_: Cash volume, tick volume

**Subscription**:
A requested stream of candles for one `symbol` and one `timeframe`, with `include_volume` controlling whether volume is synchronized for that stream. A configuration cannot contain duplicate subscriptions for the same `symbol` and `timeframe`.
_Avoid_: Pair, feed, config row

**Timeframe**:
The canonical MetaTrader-style interval identifier for a candle, represented with uppercase values such as `M5` or `H1`.
_Avoid_: Period, interval string

**Symbol**:
The exact MetaTrader instrument identifier after trimming surrounding configuration whitespace.
_Avoid_: Ticker, asset

**Lookback**:
The number of previous candles to synchronize in addition to the latest candle returned by MetaTrader.
_Avoid_: Limit, batch size

**Synchronization**:
The act of writing observed MetaTrader candles for active subscriptions to the external database. Synchronization updates candle values but does not delete candles.
_Avoid_: Replication, migration

**External Schema**:
The database structure owned outside this connector. The connector writes to it but does not create, migrate, or otherwise own it; the schema defines candle upsert conflicts by candle identity.
_Avoid_: Connector schema, local schema

**Supabase Client**:
The Python client used by the connector to write synchronized candles to the external database.
_Avoid_: Direct Postgres connection, schema owner

**Candle Table**:
The externally owned Supabase table that receives synchronized candles, using fixed candle columns for `symbol`, `timeframe`, `time`, `open`, `high`, `low`, `close`, and nullable `volume`.
_Avoid_: Connector table, generated table

**Connector Configuration**:
The non-secret settings that define synchronization behavior and subscriptions.
_Avoid_: Secrets file, deployment environment

**Interval**:
The configured delay between serialized synchronization cycles, represented in milliseconds.
_Avoid_: Cron schedule, request timeout

**MetaTrader Terminal**:
The external MetaTrader installation and logged-in session that provides candle data to the connector.
_Avoid_: Embedded trading account, managed broker session

**Terminal Health**:
Whether the MetaTrader terminal is still answering the connector. It is judged only by whether a fetch comes back at all, never by what happens to the candles afterwards, and it is measured as the time elapsed since the last answered fetch rather than as a number of synchronization cycles. A terminal that has not answered for longer than the configured period is abandoned rather than waited on.
_Avoid_: Uptime, liveness probe

**Synchronization Cycle**:
One serialized pass over configured subscriptions that fetches recent MetaTrader candles and writes them to the external database.
_Avoid_: Request, job overlap
