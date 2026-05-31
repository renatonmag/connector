const TIMEFRAME_PATTERN = /^(M[1-9]\d*|H[1-9]\d*|D[1-9]\d*|W[1-9]\d*|MN[1-9]\d*)$/;

export function isValidTimeframe(value: string): boolean {
  return TIMEFRAME_PATTERN.test(value);
}

export function describeTimeframePattern(): string {
  return "MetaTrader-style timeframe code such as M1, M5, H1, D1, W1, or MN1";
}
