import Database from "better-sqlite3";
import { ZodError } from "zod";
import { loadConfig } from "./config/config.js";
import { IngestOhlcCycle } from "./ingestion/ingestOhlcCycle.js";
import { MetaTraderApiClient } from "./metatrader-api/metatraderApiClient.js";
import { Scheduler } from "./scheduler/scheduler.js";
import { SqliteOhlcWriter } from "./sqlite/sqliteOhlcWriter.js";
import { validateOhlcSchema } from "./sqlite/sqliteSchemaValidator.js";

async function main(): Promise<void> {
  const config = await loadConfig();
  const db = new Database(config.sqlite.path);

  try {
    validateOhlcSchema(db, config.sqlite.ohlcTable);

    const apiClient = new MetaTraderApiClient(config.metatraderApi.baseUrl);
    const writer = new SqliteOhlcWriter(db, config.sqlite.ohlcTable);
    const ingestCycle = new IngestOhlcCycle({
      apiClient,
      writer,
      subscriptions: config.subscriptions,
      lookback: config.lookback
    });
    const scheduler = new Scheduler({
      pollIntervalMs: config.pollIntervalMs,
      runCycle: () => ingestCycle.run()
    });

    installShutdownHandlers(scheduler, db);
    scheduler.start();
  } catch (error) {
    db.close();
    throw error;
  }
}

function installShutdownHandlers(scheduler: Scheduler, db: Database.Database): void {
  let shuttingDown = false;

  const shutdown = async (signal: NodeJS.Signals) => {
    if (shuttingDown) {
      return;
    }

    shuttingDown = true;
    console.error(`Received ${signal}; shutting down`);
    await scheduler.stop();
    db.close();
  };

  process.once("SIGINT", shutdown);
  process.once("SIGTERM", shutdown);
}

function reportStartupError(error: unknown): void {
  if (error instanceof ZodError) {
    console.error(error.issues.map((issue) => `${issue.path.join(".")}: ${issue.message}`).join("\n"));
    return;
  }

  console.error(error instanceof Error ? error.message : String(error));
}

main().catch((error: unknown) => {
  reportStartupError(error);
  process.exitCode = 1;
});
