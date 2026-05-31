import { z } from "zod";
import { ohlcSubscriptionSchema, rawOhlcSchema } from "../ohlc/ohlc.js";

export const metatraderApiResponseSchema = z.object({
  results: z
    .array(
      ohlcSubscriptionSchema.extend({
        ohlc: z.array(rawOhlcSchema)
      })
    )
    .default([]),
  failures: z
    .array(
      ohlcSubscriptionSchema.extend({
        message: z.string().min(1)
      })
    )
    .default([])
});

export type MetatraderApiResponse = z.infer<typeof metatraderApiResponseSchema>;
