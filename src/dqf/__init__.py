"""dqf: a small, config-driven data quality framework for Spark/Databricks."""
from .config import ConfigError, Rule, Suite, load_config
from .executors import SparkExecutor, SqliteExecutor
from .reporting import format_report, write_to_delta
from .runner import CheckResult, DataQualityError, SuiteResult, run_suite

__all__ = [
    "ConfigError", "Rule", "Suite", "load_config",
    "SparkExecutor", "SqliteExecutor",
    "format_report", "write_to_delta",
    "CheckResult", "DataQualityError", "SuiteResult", "run_suite",
]
__version__ = "0.1.0"
