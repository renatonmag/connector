import type { Ohlc, OhlcSubscription } from "../ohlc/ohlc.js";
import { subscriptionKey } from "../ohlc/ohlc.js";
import type { MetaTraderApiClient, SubscriptionFailure } from "../metatrader-api/metatraderApiClient.js";
import type { SqliteOhlcWriter } from "../sqlite/sqliteOhlcWriter.js";

export type IngestOhlcCycleOptions = {
  apiClient: MetaTraderApiClient;
  writer: SqliteOhlcWriter;
  subscriptions: OhlcSubscription[];
  lookback: number;
};

export class IngestOhlcCycle {
  private readonly apiClient: MetaTraderApiClient;
  private readonly writer: SqliteOhlcWriter;
  private readonly subscriptions: OhlcSubscription[];
  private readonly lookback: number;

  constructor(options: IngestOhlcCycleOptions) {
    this.apiClient = options.apiClient;
    this.writer = options.writer;
    this.subscriptions = options.subscriptions;
    this.lookback = options.lookback;
  }

  async run(): Promise<void> {
    const result = await this.apiClient.fetchOhlc(this.subscriptions, this.lookback);

    for (const failure of result.failures) {
      reportSubscriptionFailure(failure);
    }

    const grouped = groupOhlcsBySubscription(result.ohlcs);

    for (const [key, ohlcs] of grouped) {
      const subscription = this.findConfiguredSubscription(key, ohlcs[0]);

      try {
        this.writer.writeSubscriptionOhlcs(subscription, ohlcs);
      } catch (error) {
        console.error(
          `SQLite write failed for ${subscription.symbol} ${subscription.timeframe}: ${errorMessage(error)}`
        );
      }
    }
  }

  private findConfiguredSubscription(key: string, fallback: Ohlc | undefined): OhlcSubscription {
    const configured = this.subscriptions.find((subscription) => subscriptionKey(subscription) === key);
    if (configured !== undefined) {
      return configured;
    }

    if (fallback === undefined) {
      throw new Error(`Cannot resolve subscription for empty OHLC group: ${key}`);
    }

    return {
      symbol: fallback.symbol,
      timeframe: fallback.timeframe
    };
  }
}

function groupOhlcsBySubscription(ohlcs: Ohlc[]): Map<string, Ohlc[]> {
  const grouped = new Map<string, Ohlc[]>();

  for (const ohlc of ohlcs) {
    const key = subscriptionKey(ohlc);
    const group = grouped.get(key);

    if (group === undefined) {
      grouped.set(key, [ohlc]);
    } else {
      group.push(ohlc);
    }
  }

  return grouped;
}

function reportSubscriptionFailure(failure: SubscriptionFailure): void {
  console.error(`MetaTrader subscription failed for ${failure.symbol} ${failure.timeframe}: ${failure.message}`);
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
