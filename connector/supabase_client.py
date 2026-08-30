import os
from typing import Any


class SupabaseConfigError(Exception):
    pass


class SupabaseWriter:
    def __init__(self, client: Any, table: str) -> None:
        self.client = client
        self.table = table

    @classmethod
    def from_environment(cls, table: str) -> "SupabaseWriter":
        try:
            from supabase import create_client
        except ImportError as exc:
            raise SupabaseConfigError("supabase package is not installed") from exc

        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_KEY")

        if not url:
            raise SupabaseConfigError("missing SUPABASE_URL")
        if not key:
            raise SupabaseConfigError("missing SUPABASE_KEY")

        return cls(create_client(url, key), table)

    def upsert_rows(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        self.client.table(self.table).upsert(rows).execute()
