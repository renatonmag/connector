import { z } from "zod";
import { isValidTimeframe } from "./timeframe.js";

export type Timeframe = string;

export type OhlcSubscription = {
  symbol: string;
  timeframe: Timeframe;
};

export type Ohlc = {
  symbol: string;
  timeframe: Timeframe;
  time: Date;
  open: number;
  high: number;
  low: number;
  close: number;
};

export const ohlcSubscriptionSchema = z.object({
  symbol: z.string().trim().min(1),
  timeframe: z.string().trim().refine(isValidTimeframe, {
    message: "Invalid MetaTrader timeframe code"
  })
});

export const rawOhlcSchema = z
  .object({
    time: z.string().datetime({ offset: true }),
    open: z.number().finite(),
    high: z.number().finite(),
    low: z.number().finite(),
    close: z.number().finite()
  })
  .superRefine((value, ctx) => {
    if (value.high < value.low) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "high must be greater than or equal to low",
        path: ["high"]
      });
    }

    if (value.high < value.open || value.high < value.close) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "high must be greater than or equal to open and close",
        path: ["high"]
      });
    }

    if (value.low > value.open || value.low > value.close) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "low must be less than or equal to open and close",
        path: ["low"]
      });
    }
  });

export function subscriptionKey(subscription: OhlcSubscription): string {
  return `${subscription.symbol}\u0000${subscription.timeframe}`;
}

export function toUtcIsoString(time: Date): string {
  return time.toISOString();
}
