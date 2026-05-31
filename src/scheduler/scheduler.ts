type SchedulerOptions = {
  pollIntervalMs: number;
  runCycle: () => Promise<void>;
};

export class Scheduler {
  private readonly pollIntervalMs: number;
  private readonly runCycle: () => Promise<void>;
  private stopped = true;
  private loopPromise: Promise<void> | undefined;
  private timeout: NodeJS.Timeout | undefined;
  private resolveSleep: (() => void) | undefined;

  constructor(options: SchedulerOptions) {
    this.pollIntervalMs = options.pollIntervalMs;
    this.runCycle = options.runCycle;
  }

  start(): void {
    if (!this.stopped) {
      return;
    }

    this.stopped = false;
    this.loopPromise = this.loop();
  }

  async stop(): Promise<void> {
    this.stopped = true;

    if (this.timeout !== undefined) {
      clearTimeout(this.timeout);
      this.timeout = undefined;
    }

    if (this.resolveSleep !== undefined) {
      this.resolveSleep();
      this.resolveSleep = undefined;
    }

    await this.loopPromise;
  }

  private async loop(): Promise<void> {
    while (!this.stopped) {
      try {
        await this.runCycle();
      } catch (error) {
        console.error(`Ingestion cycle failed: ${errorMessage(error)}`);
      }

      if (!this.stopped) {
        await this.sleep(this.pollIntervalMs);
      }
    }
  }

  private sleep(milliseconds: number): Promise<void> {
    return new Promise((resolve) => {
      this.resolveSleep = resolve;
      this.timeout = setTimeout(() => {
        this.timeout = undefined;
        this.resolveSleep = undefined;
        resolve();
      }, milliseconds);
    });
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
