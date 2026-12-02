"""Run a suite of rules and collect structured results."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from .config import Rule, Suite
from .executors import Executor
from .rules import failing_rows_sql, total_sql


class DataQualityError(Exception):
    """Raised by SuiteResult.raise_on_failure when error-severity checks fail."""


@dataclass
class CheckResult:
    run_id: str
    run_ts: datetime
    suite: str
    table: str
    rule_type: str
    rule_name: str
    column: Optional[str]
    severity: str
    status: str  # pass | fail | error
    failed_count: Optional[int]
    total_count: Optional[int]
    failed_pct: Optional[float]
    threshold_pct: float
    observed: Optional[str]
    message: str


@dataclass
class SuiteResult:
    suite: str
    run_id: str
    run_ts: datetime
    results: List[CheckResult]

    @property
    def passed(self) -> bool:
        """True unless an error-severity check failed or could not run."""
        return not any(r.severity == "error" and r.status in ("fail", "error") for r in self.results)

    def failures(self) -> List[CheckResult]:
        return [r for r in self.results if r.status in ("fail", "error")]

    def summary(self) -> Dict[str, int]:
        out = {"pass": 0, "fail": 0, "error": 0}
        for r in self.results:
            out[r.status] += 1
        return out

    def to_rows(self) -> List[Dict[str, Any]]:
        return [asdict(r) for r in self.results]

    def raise_on_failure(self) -> None:
        bad = [r for r in self.failures() if r.severity == "error"]
        if bad:
            lines = "; ".join(f"{r.table}.{r.rule_name} ({r.message})" for r in bad)
            raise DataQualityError(f"{len(bad)} error-severity check(s) failed: {lines}")


def _to_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _scalar(executor: Executor, sql: str) -> Any:
    rows = executor.query(sql)
    return rows[0][0] if rows else None


def _evaluate(rule: Rule, executor: Executor, now: datetime):
    """Return (failed_count, total_count, observed, message) for one rule."""
    p = rule.params

    if rule.type == "row_count":
        n = int(_scalar(executor, total_sql(rule)))
        lo, hi = p.get("min"), p.get("max")
        ok = (lo is None or n >= lo) and (hi is None or n <= hi)
        return (0 if ok else 1), 1, str(n), f"row count {n}, expected min={lo} max={hi}"

    if rule.type == "freshness":
        latest = _scalar(executor, f"SELECT MAX({p['column']}) FROM {rule.table}")
        if latest is None:
            return 1, 1, None, "no non-null values to measure freshness"
        age_h = (now - _to_datetime(latest)).total_seconds() / 3600
        ok = age_h <= p["max_age_hours"]
        return (0 if ok else 1), 1, f"{age_h:.1f}h", f"latest value is {age_h:.1f}h old, limit {p['max_age_hours']}h"

    if rule.type == "expected_columns":
        actual = {c.lower() for c in executor.columns(rule.table)}
        missing = [c for c in p["columns"] if c.lower() not in actual]
        return len(missing), len(p["columns"]), None, (f"missing columns: {missing}" if missing else "all expected columns present")

    failed = int(_scalar(executor, failing_rows_sql(rule, executor.backslash_escapes)) or 0)
    total = int(_scalar(executor, total_sql(rule)) or 0)
    return failed, total, None, f"{failed} of {total} rows violate the rule"


def run_suite(executor: Executor, suite: Suite, run_id: Optional[str] = None,
              now: Optional[datetime] = None) -> SuiteResult:
    """Run every rule. A rule that cannot run (e.g. missing table) is recorded as 'error'."""
    now = now or datetime.now(timezone.utc)
    run_id = run_id or uuid.uuid4().hex[:12]
    results: List[CheckResult] = []

    for rule in suite.rules:
        col = ",".join(rule.columns) or None
        base = dict(run_id=run_id, run_ts=now, suite=suite.name, table=rule.table,
                    rule_type=rule.type, rule_name=rule.name or rule.type + (f":{col}" if col else ""),
                    column=col, severity=rule.severity, threshold_pct=rule.max_failed_pct)
        try:
            failed, total, observed, message = _evaluate(rule, executor, now)
            pct = round(100.0 * failed / total, 4) if total else 0.0
            status = "pass" if pct <= rule.max_failed_pct else "fail"
            results.append(CheckResult(**base, status=status, failed_count=failed, total_count=total,
                                       failed_pct=pct, observed=observed, message=message))
        except Exception as exc:  # keep the suite running; record the problem
            results.append(CheckResult(**base, status="error", failed_count=None, total_count=None,
                                       failed_pct=None, observed=None, message=f"{type(exc).__name__}: {exc}"))
    return SuiteResult(suite=suite.name, run_id=run_id, run_ts=now, results=results)
