import type Database from "better-sqlite3";

const REQUIRED_COLUMNS = ["id", "symbol", "timeframe", "time", "open", "high", "low", "close"] as const;
const REQUIRED_UNIQUE_COLUMNS = ["symbol", "timeframe", "time"] as const;

type TableInfoRow = {
  name: string;
};

type IndexListRow = {
  name: string;
  unique: number;
};

type IndexInfoRow = {
  seqno: number;
  name: string;
};

export function validateOhlcSchema(db: Database.Database, tableName: string): void {
  const tableRows = db.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?").all(tableName);
  if (tableRows.length === 0) {
    throw new Error(`SQLite table "${tableName}" does not exist`);
  }

  const columns = db.prepare("SELECT name FROM pragma_table_info(?)").all(tableName) as TableInfoRow[];
  const columnNames = new Set(columns.map((column) => column.name));
  const missingColumns = REQUIRED_COLUMNS.filter((column) => !columnNames.has(column));

  if (missingColumns.length > 0) {
    throw new Error(`SQLite table "${tableName}" is missing required columns: ${missingColumns.join(", ")}`);
  }

  if (!hasRequiredUniqueIndex(db, tableName)) {
    throw new Error(
      `SQLite table "${tableName}" must have a unique index or constraint on (${REQUIRED_UNIQUE_COLUMNS.join(", ")})`
    );
  }
}

function hasRequiredUniqueIndex(db: Database.Database, tableName: string): boolean {
  const indexes = db.prepare("SELECT name, [unique] FROM pragma_index_list(?)").all(tableName) as IndexListRow[];

  return indexes.some((index) => {
    if (index.unique !== 1) {
      return false;
    }

    const columns = db
      .prepare("SELECT seqno, name FROM pragma_index_info(?) ORDER BY seqno ASC")
      .all(index.name) as IndexInfoRow[];

    const indexColumnNames = columns.map((column) => column.name);
    return arraysEqual(indexColumnNames, [...REQUIRED_UNIQUE_COLUMNS]);
  });
}

function arraysEqual(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}
