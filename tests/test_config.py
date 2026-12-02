import pytest

from dqf import ConfigError, load_config


def cfg(rule, table="orders"):
    return {"checks": [{"table": table, "rules": [rule]}]}


def test_loads_the_shipped_example_configs():
    from pathlib import Path
    for path in Path(__file__).resolve().parents[1].glob("configs/*.yml"):
        assert load_config(path).rules, path


def test_valid_rule_parses_with_defaults():
    suite = load_config(cfg({"type": "not_null", "column": "id"}))
    rule = suite.rules[0]
    assert (rule.severity, rule.max_failed_pct, rule.table) == ("error", 0.0, "orders")


@pytest.mark.parametrize("rule, text", [
    ({"type": "nope", "column": "a"}, "unknown rule type"),
    ({"column": "a"}, "needs a 'type'"),
    ({"type": "not_null"}, "missing 'column'"),
    ({"type": "accepted_values", "column": "a"}, "missing 'values'"),
    ({"type": "accepted_values", "column": "a", "values": []}, "non-empty"),
    ({"type": "range", "column": "a"}, "at least one of"),
    ({"type": "relationships", "column": "a", "to_table": "t"}, "missing 'to_column'"),
    ({"type": "not_null", "column": "a; DROP TABLE x"}, "invalid column"),
    ({"type": "not_null", "column": "a", "severity": "fatal"}, "severity"),
    ({"type": "not_null", "column": "a", "max_failed_pct": 150}, "max_failed_pct"),
    ({"type": "expected_columns", "columns": []}, "non-empty"),
    ({"type": "not_null", "column": "a", "sevrity": "warn"}, "unknown key.*sevrity"),
    ({"type": "range", "column": "a", "min": 0, "max_failed_pc": 5}, "unknown key.*max_failed_pc"),
])
def test_invalid_rules_are_rejected_with_a_clear_message(rule, text):
    with pytest.raises(ConfigError, match=text):
        load_config(cfg(rule))


def test_invalid_table_name_rejected():
    with pytest.raises(ConfigError, match="invalid table"):
        load_config(cfg({"type": "not_null", "column": "a"}, table="orders; DROP TABLE x"))


def test_three_part_table_names_allowed():
    load_config(cfg({"type": "not_null", "column": "a"}, table="workspace.olist.silver_orders"))


def test_empty_config_rejected():
    with pytest.raises(ConfigError):
        load_config({"checks": []})
    with pytest.raises(ConfigError):
        load_config({"suite": "x"})
