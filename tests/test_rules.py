"""Each rule type is executed against a small table with known defects (8 rows in `orders`)."""
from datetime import datetime, timezone

import pytest

from dqf import DataQualityError, SparkExecutor, load_config, run_suite
from dqf.rules import sql_literal

NOW = datetime(2026, 12, 2, 16, 0, 0, tzinfo=timezone.utc)  # 24h after the latest purchase


def run(executor, rules, table="orders", now=NOW):
    suite = load_config({"suite": "t", "checks": [{"table": table, "rules": rules}]})
    return run_suite(executor, suite, run_id="test", now=now)


def one(executor, rule, **kw):
    return run(executor, [rule], **kw).results[0]


def test_not_null(executor):
    r = one(executor, {"type": "not_null", "column": "customer_id"})
    assert (r.status, r.failed_count, r.total_count) == ("fail", 1, 8)


def test_unique_counts_all_rows_sharing_a_key(executor):
    r = one(executor, {"type": "unique", "column": "order_id"})
    assert (r.status, r.failed_count) == ("fail", 2)  # o5 appears twice


def test_unique_composite_key(executor):
    r = one(executor, {"type": "unique", "columns": ["order_id", "customer_id"]})
    assert r.failed_count == 2


def test_unique_passes_on_clean_column(executor):
    r = one(executor, {"type": "unique", "column": "price", "max_failed_pct": 100})
    assert r.status == "pass"


def test_accepted_values(executor):
    r = one(executor, {"type": "accepted_values", "column": "status", "values": ["delivered", "shipped"]})
    assert (r.status, r.failed_count) == ("fail", 2)


def test_accepted_values_escapes_quotes(executor):
    r = one(executor, {"type": "accepted_values", "column": "status", "values": ["it's", "delivered", "shipped", "weird"]})
    assert r.status == "pass"


def test_range_min_and_max(executor):
    r = one(executor, {"type": "range", "column": "price", "min": 0, "max": 100})
    assert r.failed_count == 2  # -5 and 500


def test_range_min_only(executor):
    assert one(executor, {"type": "range", "column": "price", "min": 0}).failed_count == 1


def test_relationships_ignores_nulls(executor):
    r = one(executor, {"type": "relationships", "column": "customer_id",
                       "to_table": "customers", "to_column": "customer_id"})
    assert (r.status, r.failed_count) == ("fail", 1)  # only 'ghost'; the NULL is not an orphan


def test_custom_sql(executor):
    r = one(executor, {"type": "custom_sql", "name": "delivered_after_purchase",
                       "expression": "delivered_at IS NULL OR delivered_at >= purchased_at"})
    assert (r.rule_name, r.failed_count) == ("delivered_after_purchase", 1)


def test_row_count(executor):
    assert one(executor, {"type": "row_count", "min": 5, "max": 100}).status == "pass"
    r = one(executor, {"type": "row_count", "min": 10})
    assert (r.status, r.observed) == ("fail", "8")


def test_freshness(executor):
    assert one(executor, {"type": "freshness", "column": "purchased_at", "max_age_hours": 48}).status == "pass"
    r = one(executor, {"type": "freshness", "column": "purchased_at", "max_age_hours": 12})
    assert (r.status, r.observed) == ("fail", "24.0h")


def test_expected_columns(executor):
    assert one(executor, {"type": "expected_columns", "columns": ["order_id", "status"]}).status == "pass"
    r = one(executor, {"type": "expected_columns", "columns": ["order_id", "nope"]})
    assert (r.status, r.failed_count) == ("fail", 1)
    assert "nope" in r.message


def test_threshold_allows_small_failure_rate(executor):
    r = one(executor, {"type": "not_null", "column": "customer_id", "max_failed_pct": 20})
    assert (r.status, r.failed_pct) == ("pass", 12.5)  # 1 of 8


def test_missing_table_is_recorded_as_error_and_suite_continues(executor):
    suite = load_config({"checks": [
        {"table": "no_such_table", "rules": [{"type": "not_null", "column": "x"}]},
        {"table": "orders", "rules": [{"type": "not_null", "column": "order_id"}]},
    ]})
    res = run_suite(executor, suite, now=NOW)
    assert [r.status for r in res.results] == ["error", "pass"]
    assert not res.passed


def test_warn_severity_does_not_fail_the_suite(executor):
    res = run(executor, [{"type": "not_null", "column": "customer_id", "severity": "warn"}])
    assert res.results[0].status == "fail"
    assert res.passed
    res.raise_on_failure()  # must not raise


def test_error_severity_raises(executor):
    res = run(executor, [{"type": "unique", "column": "order_id"}])
    assert not res.passed
    with pytest.raises(DataQualityError):
        res.raise_on_failure()


def test_summary_counts(executor):
    res = run(executor, [
        {"type": "not_null", "column": "order_id"},
        {"type": "unique", "column": "order_id"},
        {"type": "row_count", "min": 1},
    ])
    assert res.summary() == {"pass": 2, "fail": 1, "error": 0}


@pytest.mark.parametrize("value, standard, spark", [
    ("it's", "'it''s'", r"'it\'s'"),
    ("a\\b", r"'a\b'", r"'a\\b'"),
])
def test_string_literals_follow_the_sql_dialect(value, standard, spark):
    assert sql_literal(value) == standard
    assert sql_literal(value, backslash_escapes=True) == spark


def test_spark_executor_sends_backslash_escaped_literals():
    class FakeSpark:
        def __init__(self):
            self.statements = []

        def sql(self, statement):
            self.statements.append(statement)
            return self

        def collect(self):
            return [(0,)]

    spark = FakeSpark()
    suite = load_config({"checks": [{"table": "t", "rules": [
        {"type": "accepted_values", "column": "a", "values": ["it's"]}]}]})
    run_suite(SparkExecutor(spark), suite)
    assert r"'it\'s'" in spark.statements[0]
