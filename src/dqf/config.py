"""Load and validate data quality suites defined in YAML."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml

TABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")
COLUMN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# rule type -> (required params, "at least one of" params)
RULE_SPECS: Dict[str, Dict[str, Any]] = {
    "not_null": {"required": [], "needs_column": True},
    "unique": {"required": [], "needs_column": True},
    "accepted_values": {"required": ["values"], "needs_column": True},
    "range": {"required": [], "any_of": ["min", "max"], "needs_column": True},
    "relationships": {"required": ["to_table", "to_column"], "needs_column": True},
    "custom_sql": {"required": ["expression"], "needs_column": False},
    "row_count": {"required": [], "any_of": ["min", "max"], "needs_column": False},
    "freshness": {"required": ["max_age_hours"], "needs_column": True},
    "expected_columns": {"required": ["columns"], "needs_column": False},
}
SEVERITIES = ("error", "warn")


class ConfigError(ValueError):
    """Raised when a suite definition is invalid."""


@dataclass
class Rule:
    type: str
    table: str
    params: Dict[str, Any] = field(default_factory=dict)
    severity: str = "error"
    max_failed_pct: float = 0.0
    name: Optional[str] = None

    @property
    def columns(self) -> List[str]:
        if "columns" in self.params and self.type == "unique":
            return list(self.params["columns"])
        col = self.params.get("column")
        return [col] if col else []


@dataclass
class Suite:
    name: str
    rules: List[Rule]


def _check_ident(value: Any, regex: re.Pattern, what: str, where: str) -> str:
    if not isinstance(value, str) or not regex.match(value):
        raise ConfigError(f"{where}: invalid {what} {value!r}")
    return value


def _parse_rule(table: str, raw: Dict[str, Any], where: str) -> Rule:
    if not isinstance(raw, dict) or "type" not in raw:
        raise ConfigError(f"{where}: each rule needs a 'type'")
    rtype = raw["type"]
    spec = RULE_SPECS.get(rtype)
    if spec is None:
        raise ConfigError(f"{where}: unknown rule type {rtype!r} (known: {', '.join(sorted(RULE_SPECS))})")

    params = {k: v for k, v in raw.items() if k not in ("type", "severity", "max_failed_pct", "name")}
    where = f"{where} ({rtype})"

    allowed = set(spec["required"]) | set(spec.get("any_of", []))
    if spec["needs_column"]:
        allowed.add("column")
    if rtype == "unique":
        allowed.add("columns")
    unknown = sorted(str(k) for k in params if k not in allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")

    if spec["needs_column"]:
        if rtype == "unique" and "columns" in params:
            cols = params["columns"]
            if not isinstance(cols, list) or not cols:
                raise ConfigError(f"{where}: 'columns' must be a non-empty list")
            for c in cols:
                _check_ident(c, COLUMN_RE, "column", where)
        elif "column" in params:
            _check_ident(params["column"], COLUMN_RE, "column", where)
        else:
            raise ConfigError(f"{where}: missing 'column'")

    for key in spec["required"]:
        if key not in params:
            raise ConfigError(f"{where}: missing '{key}'")
    if "any_of" in spec and not any(k in params for k in spec["any_of"]):
        raise ConfigError(f"{where}: needs at least one of {spec['any_of']}")

    if rtype == "accepted_values" and (not isinstance(params["values"], list) or not params["values"]):
        raise ConfigError(f"{where}: 'values' must be a non-empty list")
    if rtype == "relationships":
        _check_ident(params["to_table"], TABLE_RE, "table", where)
        _check_ident(params["to_column"], COLUMN_RE, "column", where)
    if rtype == "expected_columns":
        if not isinstance(params["columns"], list) or not params["columns"]:
            raise ConfigError(f"{where}: 'columns' must be a non-empty list")
        for c in params["columns"]:
            _check_ident(c, COLUMN_RE, "column", where)

    severity = raw.get("severity", "error")
    if severity not in SEVERITIES:
        raise ConfigError(f"{where}: severity must be one of {SEVERITIES}")
    pct = raw.get("max_failed_pct", 0.0)
    if not isinstance(pct, (int, float)) or isinstance(pct, bool) or not 0 <= pct <= 100:
        raise ConfigError(f"{where}: max_failed_pct must be a number between 0 and 100")

    return Rule(type=rtype, table=table, params=params, severity=severity,
                max_failed_pct=float(pct), name=raw.get("name"))


def load_config(source: Union[str, Path, Dict[str, Any]]) -> Suite:
    """Load a suite from a YAML file path or an already-parsed dict."""
    if isinstance(source, (str, Path)):
        with open(source, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    else:
        data = source
    if not isinstance(data, dict) or "checks" not in data:
        raise ConfigError("config must be a mapping with a 'checks' list")

    rules: List[Rule] = []
    for i, check in enumerate(data["checks"]):
        where = f"checks[{i}]"
        table = _check_ident(check.get("table") if isinstance(check, dict) else None, TABLE_RE, "table", where)
        for j, raw in enumerate(check.get("rules") or []):
            rules.append(_parse_rule(table, raw, f"{where}.rules[{j}] table={table}"))
    if not rules:
        raise ConfigError("config contains no rules")
    return Suite(name=str(data.get("suite", "unnamed_suite")), rules=rules)
