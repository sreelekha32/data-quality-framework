# Databricks notebook-style example. Copy cells into a notebook or run as a file.
# Assumes this repository is cloned as a Git folder in the workspace.
import sys

# 1) Make the library importable: point at the src/ folder of the Git folder
REPO = "/Workspace/Users/<your-user>/data-quality-framework"   # <- edit
sys.path.insert(0, f"{REPO}/src")
# pyyaml ships with Databricks runtimes; otherwise: %pip install pyyaml

from dqf import SparkExecutor, load_config, run_suite, format_report, write_to_delta

# 2) Load a suite and run it (spark is predefined in notebooks)
suite = load_config(f"{REPO}/configs/olist_silver.yml")      # or olist_dirty_demo.yml
result = run_suite(SparkExecutor(spark), suite)

# 3) Print a readable report and persist results to a Delta table
print(format_report(result))
write_to_delta(spark, result, "workspace.olist.dq_results")

# 4) Optional: stop the job when error-severity checks fail (raises DataQualityError)
result.raise_on_failure()
