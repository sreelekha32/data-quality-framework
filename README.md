# Data Quality Framework

A small, config-driven data quality framework for Spark and Databricks. Rules are declared in
YAML, compiled to plain SQL, run through a thin executor, and written to a Delta table so
quality can be tracked over time.

Built to run on the Silver layer of
[databricks-medallion-lakehouse](https://github.com/sreelekha32/databricks-medallion-lakehouse).

> **Status:** the engine and all rule types are covered by 34 passing unit tests that run against
> SQLite (`pytest`). The Spark executor and Delta writer have **not yet been run on Databricks**;
> results from that run will be added below.

## Why

Delta Live Tables expectations only exist inside one pipeline, and a 0-rows-dropped result does
not prove the rules would catch bad data. This framework:

- keeps rules in version-controlled YAML instead of code,
- reports **how many** rows break each rule (count and %) instead of only pass/fail,
- separates `error` from `warn` severity and supports per-rule failure thresholds,
- records every run in a table, so trends are queryable,
- is proven against **injected bad data** with known expected counts.

## Rule types

| Type | Fails when | Parameters |
|---|---|---|
| `not_null` | value is NULL | `column` |
| `unique` | a key is shared by more than one row | `column` or `columns` |
| `accepted_values` | value not in list (NULLs ignored) | `column`, `values` |
| `range` | value below `min` or above `max` | `column`, `min` and/or `max` |
| `relationships` | non-NULL value missing from another table | `column`, `to_table`, `to_column` |
| `custom_sql` | the SQL expression is false or NULL | `expression` |
| `row_count` | row count outside `min`/`max` | `min` and/or `max` |
| `freshness` | newest value older than limit | `column`, `max_age_hours` |
| `expected_columns` | a column is missing (schema drift) | `columns` |

Every rule also accepts `severity` (`error` default, or `warn`), `max_failed_pct` (default 0) and `name`.

```yaml
suite: olist_silver
checks:
  - table: workspace.olist.silver_orders
    rules:
      - {type: not_null, column: order_id}
      - {type: unique, column: order_id}
      - {type: range, column: price, min: 0, severity: warn}
      - type: relationships
        column: customer_id
        to_table: workspace.olist.silver_customers
        to_column: customer_id
```

## Usage

```python
from dqf import SparkExecutor, load_config, run_suite, format_report, write_to_delta

suite = load_config("configs/olist_silver.yml")
result = run_suite(SparkExecutor(spark), suite)
print(format_report(result))
write_to_delta(spark, result, "workspace.olist.dq_results")
result.raise_on_failure()   # raises DataQualityError if an error-severity check failed
```

See [examples/run_on_databricks.py](examples/run_on_databricks.py). A rule that cannot run
(for example, a missing table) is recorded with status `error` and the rest of the suite continues.

Sample report from the unit-test data (SQLite, 8 rows with known defects):

```
STATUS  SEV   TABLE                              RULE                                FAILED        %
FAIL    error orders                             accepted_values:status                 2/8    25.00
FAIL    error orders                             not_null:customer_id                   1/8    12.50
FAIL    warn  orders                             range:price                            2/8    25.00
FAIL    error orders                             relationships:customer_id              1/8    12.50
FAIL    error orders                             unique:order_id                        2/8    25.00
PASS    error orders                             row_count                              0/1     0.00
Summary: 1 passed, 5 failed, 0 errored -> FAILED
```

## Proving it catches bad data (Databricks demo)

[scripts/create_dirty_orders.sql](scripts/create_dirty_orders.sql) copies `silver_orders` into
`dirty_orders` and injects known defects. Running `configs/olist_dirty_demo.yml` against it
**should** report:

| Rule | Expected failing rows |
|---|---|
| `not_null:customer_id` | 25 |
| `accepted_values:order_status` | 50 |
| `delivered_after_purchase` | 25 |
| `relationships:customer_id` | 25 |
| `unique:order_id` | 100 (50 duplicated keys x 2 rows) |

Total rows: `silver_orders` + 50. *These are the expected values by construction; measured results
from the Databricks run will replace this note.*

## Design

```
YAML config --load_config--> Suite[Rule]
                                 |  rules.py: Rule -> SQL that counts failing rows
                                 v
                          runner.run_suite --Executor.query(sql)--> SparkExecutor | SqliteExecutor
                                 |
                                 v
                    SuiteResult -> format_report / write_to_delta (Delta table)
```

- Rules become portable SQL, so the same logic is unit-tested on SQLite and run on Spark.
- Table and column names in configs are validated against an identifier pattern before they are
  placed in SQL. `custom_sql.expression` is raw SQL by design, so only load configs you trust.
- `unique` counts every row that shares its key, which is why 50 duplicated keys give 100 failures.

## Development

```
pip install -e ".[dev]"
pytest
```

CI runs the tests on Python 3.10, 3.11 and 3.12 (GitHub Actions).

## Roadmap

- [ ] Run on Databricks and record measured results above
- [ ] Trend query/dashboard over `dq_results`
- [ ] Regex and statistical anomaly rules (row-count drift vs. previous run)
- [ ] Package as a wheel for cluster libraries
