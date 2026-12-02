"""Human-readable reports and persistence of results."""
from __future__ import annotations

from .runner import SuiteResult


def format_report(result: SuiteResult) -> str:
    """Plain-text table of all checks, worst first."""
    order = {"error": 0, "fail": 1, "pass": 2}
    rows = sorted(result.results, key=lambda r: (order[r.status], r.table, r.rule_name))
    lines = [f"Suite: {result.suite}   run: {result.run_id}   {result.run_ts:%Y-%m-%d %H:%M:%S %Z}",
             f"{'STATUS':<7} {'SEV':<5} {'TABLE':<34} {'RULE':<32} {'FAILED':>9} {'%':>8}"]
    for r in rows:
        failed = "-" if r.failed_count is None else f"{r.failed_count}/{r.total_count}"
        pct = "-" if r.failed_pct is None else f"{r.failed_pct:.2f}"
        lines.append(f"{r.status.upper():<7} {r.severity:<5} {r.table:<34} {r.rule_name:<32} {failed:>9} {pct:>8}")
    s = result.summary()
    lines.append(f"Summary: {s['pass']} passed, {s['fail']} failed, {s['error']} errored "
                 f"-> {'PASSED' if result.passed else 'FAILED'}")
    return "\n".join(lines)


def write_to_delta(spark, result: SuiteResult, table: str, mode: str = "append") -> None:
    """Append results to a Delta table (Databricks/Spark only)."""
    from pyspark.sql import types as T

    schema = T.StructType([
        T.StructField("run_id", T.StringType()), T.StructField("run_ts", T.TimestampType()),
        T.StructField("suite", T.StringType()), T.StructField("table", T.StringType()),
        T.StructField("rule_type", T.StringType()), T.StructField("rule_name", T.StringType()),
        T.StructField("column", T.StringType()), T.StructField("severity", T.StringType()),
        T.StructField("status", T.StringType()), T.StructField("failed_count", T.LongType()),
        T.StructField("total_count", T.LongType()), T.StructField("failed_pct", T.DoubleType()),
        T.StructField("threshold_pct", T.DoubleType()), T.StructField("observed", T.StringType()),
        T.StructField("message", T.StringType()),
    ])
    names = [f.name for f in schema.fields]
    rows = [tuple(row[n] for n in names) for row in result.to_rows()]
    spark.createDataFrame(rows, schema).write.mode(mode).saveAsTable(table)
