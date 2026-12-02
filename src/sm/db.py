from __future__ import annotations

from pathlib import Path

import duckdb

from .config import settings

_SCHEMA = Path(__file__).with_name("schema.sql")


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    settings.ensure_dirs()
    return duckdb.connect(str(settings.db_path), read_only=read_only)


def init_db() -> duckdb.DuckDBPyConnection:
    con = connect()
    con.execute(_SCHEMA.read_text(encoding="utf-8"))
    return con


def query(sql: str, params: list | None = None):
    con = connect(read_only=True)
    try:
        return con.sql(sql, params=params).pl()
    finally:
        con.close()
