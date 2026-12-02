"""Executors run SQL and report table columns. Rules never touch an engine directly."""
from __future__ import annotations

from typing import Any, List, Protocol, Sequence, Tuple


class Executor(Protocol):
    backslash_escapes: bool  # how string literals are escaped in this SQL dialect

    def query(self, sql: str) -> List[Tuple[Any, ...]]: ...
    def columns(self, table: str) -> List[str]: ...


class SparkExecutor:
    """Runs checks on Databricks / Spark with spark.sql."""

    backslash_escapes = True

    def __init__(self, spark):
        self.spark = spark

    def query(self, sql: str) -> List[Tuple[Any, ...]]:
        return [tuple(row) for row in self.spark.sql(sql).collect()]

    def columns(self, table: str) -> List[str]:
        return list(self.spark.table(table).columns)


class SqliteExecutor:
    """Runs checks on SQLite. Used by the test suite and for local demos."""

    backslash_escapes = False

    def __init__(self, connection):
        self.conn = connection

    def query(self, sql: str) -> List[Tuple[Any, ...]]:
        return list(self.conn.execute(sql).fetchall())

    def columns(self, table: str) -> List[str]:
        rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        if not rows:
            raise LookupError(f"table not found: {table}")
        return [r[1] for r in rows]
