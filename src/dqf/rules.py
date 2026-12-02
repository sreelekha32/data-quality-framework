"""Translate rules into portable SQL that counts failing rows."""
from __future__ import annotations

from typing import Optional

from .config import Rule


def sql_literal(value, backslash_escapes: bool = False) -> str:
    """Render a Python value as a SQL literal (strings are escaped).

    Spark SQL escapes with a backslash (it reads 'it''s' as its), while
    SQLite and standard SQL double the quote.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    if backslash_escapes:
        text = text.replace("\\", "\\\\").replace("'", "\\'")
    else:
        text = text.replace("'", "''")
    return f"'{text}'"


def total_sql(rule: Rule) -> str:
    return f"SELECT COUNT(*) FROM {rule.table}"


def failing_rows_sql(rule: Rule, backslash_escapes: bool = False) -> Optional[str]:
    """SQL returning one number: how many rows violate the rule.

    Returns None for table-level rules (row_count, freshness, expected_columns),
    which the runner evaluates differently.
    """
    t, p = rule.table, rule.params
    col = p.get("column")

    if rule.type == "not_null":
        return f"SELECT COUNT(*) FROM {t} WHERE {col} IS NULL"

    if rule.type == "unique":
        cols = rule.columns
        group = ", ".join(cols)
        not_null = " AND ".join(f"{c} IS NOT NULL" for c in cols)
        # failing rows = every row that shares its key with at least one other row
        return (f"SELECT COALESCE(SUM(n), 0) FROM (SELECT COUNT(*) AS n FROM {t} "
                f"WHERE {not_null} GROUP BY {group} HAVING COUNT(*) > 1) d")

    if rule.type == "accepted_values":
        values = ", ".join(sql_literal(v, backslash_escapes) for v in p["values"])
        return f"SELECT COUNT(*) FROM {t} WHERE {col} IS NOT NULL AND {col} NOT IN ({values})"

    if rule.type == "range":
        parts = []
        if "min" in p:
            parts.append(f"{col} < {sql_literal(p['min'], backslash_escapes)}")
        if "max" in p:
            parts.append(f"{col} > {sql_literal(p['max'], backslash_escapes)}")
        return f"SELECT COUNT(*) FROM {t} WHERE {col} IS NOT NULL AND ({' OR '.join(parts)})"

    if rule.type == "relationships":
        return (f"SELECT COUNT(*) FROM {t} a LEFT JOIN {p['to_table']} b "
                f"ON a.{col} = b.{p['to_column']} "
                f"WHERE a.{col} IS NOT NULL AND b.{p['to_column']} IS NULL")

    if rule.type == "custom_sql":
        # rows where the expression is false or NULL count as failures
        return f"SELECT COUNT(*) FROM {t} WHERE CASE WHEN ({p['expression']}) THEN 0 ELSE 1 END = 1"

    return None
