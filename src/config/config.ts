import { readFile } from "node:fs/promises";
import { z } from "zod";
import { ohlcSubscriptionSchema, subscriptionKey } from "../ohlc/ohlc.js";

const configSchema = z
  .object({
    pollIntervalMs: z.number().int().positive(),
    lookback: z.number().int().positive(),
    metatraderApi: z.object({
      baseUrl: z.string().url()
    }),
    sqlite: z.object({
      path: z.string().trim().min(1),
      ohlcTable: z.string().trim().min(1)
    }),
    subscriptions: z.array(ohlcSubscriptionSchema).min(1)
  })
  .superRefine((value, ctx) => {
    const seen = new Set<string>();

    for (const [index, subscription] of value.subscriptions.entries()) {
      const key = subscriptionKey(subscription);
      if (seen.has(key)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Duplicate subscription",
          path: ["subscriptions", index]
        });
      }
      seen.add(key);
    }
  });

export type AppConfig = z.infer<typeof configSchema>;

export async function loadConfig(path = process.env.CONFIG_PATH ?? "./config.json"): Promise<AppConfig> {
  const raw = await readFile(path, "utf8");
  const parsed: unknown = JSON.parse(raw);
  return configSchema.parse(parsed);
}
