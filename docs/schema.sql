-- External schema for the MetaTrader candle connector.
--
-- The connector writes candles here but does not own, create, or migrate this
-- schema (see CONTEXT.md, "External Schema"). Run this once against the target
-- Postgres/Supabase database before starting the worker.
--
-- The table name must match `supabase.table` in config.json (default: candles).

create table if not exists public.candles (
    symbol      text        not null,
    timeframe   text        not null,
    "time"      timestamptz not null,
    "open"      numeric     not null,
    high        numeric     not null,
    low         numeric     not null,
    "close"     numeric     not null,
    volume      bigint,

    -- Candle identity. The connector upserts without an explicit conflict
    -- target, so PostgREST resolves conflicts against the primary key: this
    -- constraint is what makes synchronization update candles in place
    -- (including still-open candles) instead of inserting duplicates.
    constraint candles_pkey primary key (symbol, timeframe, "time"),

    -- Timeframes are canonical MetaTrader-style identifiers in uppercase.
    constraint candles_timeframe_upper check (timeframe = upper(timeframe))
);

-- Supabase enables row level security by default on tables created through the
-- dashboard; keep the behavior explicit here. With RLS on and no policies, only
-- the service_role key can read or write. Point SUPABASE_KEY at the service
-- role key, or add policies for whichever role the connector authenticates as.
alter table public.candles enable row level security;
