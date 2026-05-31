# Market Data Connector

This context describes market data collected from MetaTrader and stored for downstream use.

## Language

**OHLC**:
A market data record for one symbol over one timeframe, identified by its UTC opening time and containing open, high, low, and close prices. Its identity is the combination of symbol, timeframe, and UTC opening time.
_Avoid_: Bar, candle

**Forming OHLC**:
An OHLC for the current timeframe that can still change while new market prices arrive. A forming OHLC becomes closed when the next timeframe begins.
_Avoid_: Live bar, current candle

**Closed OHLC**:
An OHLC for a completed timeframe whose market prices are no longer expected to change.
_Avoid_: Final bar, completed candle

**OHLC Subscription**:
A configured request for OHLC data for one symbol and one timeframe. Timeframes use MetaTrader-style codes such as M1, M5, H1, and D1.
_Avoid_: Candle feed, bar query

**OHLC Lookback**:
The most recent OHLC records requested for a subscription during ingestion. The connector uses a lookback so recent forming and newly closed OHLCs can be refreshed safely.
_Avoid_: History batch, candle range

**Subscription Failure**:
A failure to retrieve OHLC data for one subscription while other subscriptions in the same source request may still succeed.
_Avoid_: Batch failure, feed error
