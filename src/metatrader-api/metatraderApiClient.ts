import type { Ohlc, OhlcSubscription } from "../ohlc/ohlc.js";
import { metatraderApiResponseSchema } from "./metatraderApiSchemas.js";

export type SubscriptionFailure = OhlcSubscription & {
  message: string;
};

export type FetchOhlcResult = {
  ohlcs: Ohlc[];
  failures: SubscriptionFailure[];
};

export class MetaTraderApiClient {
  private readonly endpoint: URL;

  constructor(baseUrl: string) {
    this.endpoint = new URL("/ohlc", baseUrl);
  }

  async fetchOhlc(subscriptions: OhlcSubscription[], lookback: number): Promise<FetchOhlcResult> {
    const response = await fetch(this.endpoint, {
      method: "POST",
      headers: {
        "content-type": "application/json"
      },
      body: JSON.stringify({
        lookback,
        subscriptions
      })
    });

    if (!response.ok) {
      throw new Error(`MetaTrader API request failed with HTTP ${response.status}`);
    }

    const body: unknown = await response.json();
    const parsed = metatraderApiResponseSchema.parse(body);

    return {
      failures: parsed.failures,
      ohlcs: parsed.results.flatMap((result) =>
        result.ohlc.map((ohlc) => ({
          symbol: result.symbol,
          timeframe: result.timeframe,
          time: new Date(ohlc.time),
          open: ohlc.open,
          high: ohlc.high,
          low: ohlc.low,
          close: ohlc.close
        }))
      )
    };
  }
}
