import type Database from "better-sqlite3";
import type { Ohlc, OhlcSubscription } from "../ohlc/ohlc.js";
import { toUtcIsoString } from "../ohlc/ohlc.js";
import { quoteSqliteIdentifier } from "./sqliteIdentifier.js";

type OhlcRow = {
  symbol: string;
  timeframe: string;
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
};

export class SqliteOhlcWriter {
  private readonly writeRows: (rows: OhlcRow[]) => void;

  constructor(db: Database.Database, tableName: string) {
    const table = quoteSqliteIdentifier(tableName);
    const upsert = db.prepare(`
      INSERT INTO ${table} (symbol, timeframe, time, open, high, low, close)
      VALUES (@symbol, @timeframe, @time, @open, @high, @low, @close)
      ON CONFLICT(symbol, timeframe, time)
      DO UPDATE SET
        open = excluded.open,
        high = excluded.high,
        low = excluded.low,
        close = excluded.close
    `);

    this.writeRows = db.transaction((rows: OhlcRow[]) => {
      for (const row of rows) {
        upsert.run(row);
      }
    });
  }

  writeSubscriptionOhlcs(subscription: OhlcSubscription, ohlcs: Ohlc[]): void {
    const rows = ohlcs.map((ohlc) => ({
      symbol: subscription.symbol,
      timeframe: subscription.timeframe,
      time: toUtcIsoString(ohlc.time),
      open: ohlc.open,
      high: ohlc.high,
      low: ohlc.low,
      close: ohlc.close
    }));

    this.writeRows(rows);
  }
}
