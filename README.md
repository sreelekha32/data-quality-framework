# Data Quality Framework

A small, config-driven data quality framework for Spark and Databricks. Rules are declared in
YAML, compiled to plain SQL, run through a thin executor, and written to a Delta table so
quality can be tracked over time.

Built to run on the Silver layer of
[databricks-medallion-lakehouse](https://github.com/sreelekha32/databricks-medallion-lakehouse).

> **Status:** run on Databricks Free Edition (serverless). All 5 injected defect types were
> detected with the exact expected counts, and the 14 checks on the clean Silver tables passed.
> 39 unit tests run against SQLite (`pytest`).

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
`dirty_orders` and injects known defects (99,441 rows + 50 duplicates = 99,491):

![Injected defects](docs/dirty-data-injected.png)

Measured result of `configs/olist_dirty_demo.yml` against that table:

| Rule | Expected failing rows | Measured |
|---|---|---|
| `not_null:customer_id` | 25 | 25 |
| `accepted_values:order_status` | 50 | 50 |
| `delivered_after_purchase` | 25 | 25 |
| `relationships:customer_id` | 25 | 25 |
| `unique:order_id` | 100 (50 duplicated keys x 2 rows) | 100 |

![Dirty data report](docs/dirty-demo-report.png)

## Results on the clean Silver tables

`configs/olist_silver.yml`: 14 passed, 0 failed, 0 errored across `silver_orders` (99,441 rows),
`silver_order_items` (112,650) and `silver_customers` (99,441).

![Silver report](docs/silver-report.png)

Each run is appended to the `dq_results` Delta table (19 rows after the first run of both suites):

![Results table](docs/dq-results-table.png)

## Tracking results over time

Because every run is stored, quality can be charted per run. This is three runs of each suite:
the dirty table fails the same 5 checks every time and the clean Silver tables pass all 14.

```sql
SELECT date_format(run_ts, 'HH:mm:ss') AS run_time, suite, COUNT(*) AS checks, status
FROM workspace.olist.dq_results
GROUP BY ALL
ORDER BY run_time;
```

![Check results per run](docs/dq-trend.png)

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

- [x] Run on Databricks and record measured results above
- [x] Trend query and chart over `dq_results`
- [ ] Dashboard over `dq_results`
- [ ] Regex and statistical anomaly rules (row-count drift vs. previous run)
- [ ] Package as a wheel for cluster libraries
