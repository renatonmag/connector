export function quoteSqliteIdentifier(identifier: string): string {
  if (identifier.length === 0) {
    throw new Error("SQLite identifier cannot be empty");
  }

  return `"${identifier.replaceAll('"', '""')}"`;
}
