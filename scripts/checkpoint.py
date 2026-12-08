#!/usr/bin/env python3
"""Checkpoint manager for the NovaRetail Enterprise DW course.

``--prepare mXX`` rebuilds a clean, deterministic environment at the exact
starting point of module ``mXX``:

1. drop & recreate the OLTP source schema, then re-run its DDL;
2. drop & recreate the five DW schemas, then re-run their DDL;
3. load the required simulator batches (day1, day2, day3, day3b);
4. replay the reference solution workflows of all prerequisite modules
   (when they exist);
5. verify that the baseline row counts and landing files are present.

Phase 00 only requires ``--prepare m01`` (Day 1 baseline). The same framework
is intentionally extensible for Phase 01–12.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import data_generator as generator  # noqa: E402
import verifier_lib as vlib  # noqa: E402

MODULES = [f"m{index:02d}" for index in range(1, 13)]

# Simulator batches required as the baseline for each module.
BATCH_PLAN: dict[str, list[str]] = {
    "m01": ["day1"],
    "m02": ["day1"],
    "m03": ["day1", "day2"],
    "m04": ["day1", "day2"],
    "m05": ["day1", "day2"],
    "m06": ["day1", "day2"],
    "m07": ["day1", "day2"],
    "m08": ["day1", "day2", "day3"],
    "m09": ["day1", "day2", "day3", "day3b"],
    "m10": ["day1", "day2", "day3", "day3b"],
    "m11": ["day1", "day2", "day3", "day3b"],
    "m12": ["day1", "day2", "day3", "day3b"],
}

# Reference solutions that must be replayed before entering the module.
SOLUTION_PLAN: dict[str, list[str]] = {
    module: MODULES[: index] for index, module in enumerate(MODULES)
}

# Module DDL scripts (relative to modules/<module>/) that must be applied
# before the reference pipeline/workflow of that module is replayed.
MODULE_SQL: dict[str, list[str]] = {
    "m01": ["sql/01_create_profile_table.sql"],
}

# Batch name passed to each module solution when it is replayed.
SOLUTION_BATCH: dict[str, str] = {
    "m01": "day1",
    "m02": "day1",
    "m03": "day2",
    "m04": "day2",
    "m05": "day2",
    "m06": "day2",
    "m07": "day2",
    "m08": "day3",
    "m09": "day3b",
    "m10": "day3b",
    "m11": "day3b",
    "m12": "day3b",
}

OLTP_TABLES = [
    "categories",
    "products",
    "stores",
    "employees",
    "pos_transactions",
    "pos_transaction_items",
    "ecom_orders",
    "ecom_order_items",
    "inventory_snapshots",
    "purchase_orders",
    "purchase_order_items",
]

LANDING_FILES = [
    ("day1", "crm_customers_day1.csv"),
    ("day1", "promotions_day1.csv"),
    ("day1", "vendor_catalog_day1.json"),
    ("day1", "fx_rates_day1.json"),
]


def psql(service: str, db: str, user: str, *args: str) -> None:
    result = vlib.run_compose(
        ["exec", "-T", service, "psql", "-U", user, "-d", db, "-v", "ON_ERROR_STOP=1", *args],
        timeout=600,
    )
    if result.returncode != 0:
        print(result.stdout or "")
        print(result.stderr or "", file=sys.stderr)
        raise RuntimeError(f"psql failed in service {service}")


def psql_file(service: str, db: str, user: str, sql_file: Path) -> None:
    """Execute a host-side .sql file through psql inside a container."""
    result = subprocess.run(
        vlib.compose_command(
            [
                "exec",
                "-T",
                service,
                "psql",
                "-U",
                user,
                "-d",
                db,
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                "-",
            ]
        ),
        cwd=str(vlib.ROOT),
        input=sql_file.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        print(result.stdout or "")
        print(result.stderr or "", file=sys.stderr)
        raise RuntimeError(f"psql file failed: {sql_file}")


def module_dir(module: str) -> Path | None:
    matches = sorted((vlib.ROOT / "modules").glob(f"{module}_*"))
    return matches[0] if matches else None


def apply_module_sql(module: str) -> None:
    """Apply the DDL scripts registered for a module (idempotent)."""
    directory = module_dir(module)
    if directory is None:
        return
    for relative in MODULE_SQL.get(module, []):
        sql_file = directory / relative
        if not sql_file.exists():
            raise RuntimeError(f"Registered SQL file is missing: {sql_file}")
        print(f"[checkpoint] applying {sql_file.relative_to(vlib.ROOT).as_posix()} ...")
        psql_file(
            "pg-dw",
            vlib.get_env("DW_DB", "novaretail_dw"),
            vlib.get_env("DW_USER", "dw_user"),
            sql_file,
        )



def reset_oltp() -> None:
    user = vlib.get_env("OLTP_USER", "oltp_user")
    db = vlib.get_env("OLTP_DB", "novaretail_oltp")
    print("[checkpoint] resetting OLTP source schema...")
    psql(
        "pg-oltp",
        db,
        user,
        "-c",
        "DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;",
    )
    psql("pg-oltp", db, user, "-f", "/docker-entrypoint-initdb.d/10-init.sql")


def reset_dw() -> None:
    user = vlib.get_env("DW_USER", "dw_user")
    db = vlib.get_env("DW_DB", "novaretail_dw")
    print("[checkpoint] resetting DW schemas (stg, dq, ods, dw, meta)...")
    psql(
        "pg-dw",
        db,
        user,
        "-c",
        "DROP SCHEMA IF EXISTS stg CASCADE; "
        "DROP SCHEMA IF EXISTS dq CASCADE; "
        "DROP SCHEMA IF EXISTS ods CASCADE; "
        "DROP SCHEMA IF EXISTS dw CASCADE; "
        "DROP SCHEMA IF EXISTS meta CASCADE;",
    )
    psql("pg-dw", db, user, "-f", "/docker-entrypoint-initdb.d/10-init.sql")


def replay_solutions(modules: Sequence[str]) -> None:
    for module in modules:
        solution_dir = vlib.HOP_PROJECT / "solution" / module
        apply_module_sql(module)
        if not solution_dir.exists():
            print(f"[checkpoint] no solution folder for {module}; skipping replay")
            continue
        workflows = sorted(solution_dir.glob("*.hwf"))
        pipelines = sorted(solution_dir.glob("*.hpl"))
        if workflows:
            for workflow in workflows:
                relative = workflow.relative_to(vlib.HOP_PROJECT).as_posix()
                print(f"[checkpoint] replaying {relative} ...")
                result = vlib.run_hop_file(
                    relative, {"BATCH_NAME": SOLUTION_BATCH.get(module, "day1")}
                )
                if result.returncode != 0:
                    print(result.stdout or "")
                    print(result.stderr or "", file=sys.stderr)
                    raise RuntimeError(f"Hop workflow failed: {relative}")
        elif pipelines:
            for pipeline in pipelines:
                relative = pipeline.relative_to(vlib.HOP_PROJECT).as_posix()
                print(f"[checkpoint] replaying {relative} ...")
                result = vlib.run_hop_file(
                    relative, {"BATCH_NAME": SOLUTION_BATCH.get(module, "day1")}
                )
                if result.returncode != 0:
                    print(result.stdout or "")
                    print(result.stderr or "", file=sys.stderr)
                    raise RuntimeError(f"Hop pipeline failed: {relative}")
        else:
            print(f"[checkpoint] no Hop solution for {module}; skipping replay")


def verify_baseline(runner: vlib.CheckRunner) -> None:
    for table in OLTP_TABLES:
        try:
            count = vlib.fetch_scalar_oltp(f"SELECT COUNT(*) FROM {table}")
            runner.check(f"OLTP table {table} is populated", count and count > 0, f"rows={count}")
        except Exception as exc:  # noqa: BLE001
            runner.check(f"OLTP table {table} is populated", False, str(exc))

    for batch, filename in LANDING_FILES:
        path = vlib.LANDING_DIR / batch / filename
        runner.check(
            f"Landing file {batch}/{filename} exists",
            path.exists() and path.stat().st_size > 0,
            f"bytes={path.stat().st_size if path.exists() else 0}",
        )


def prepare(module: str, with_perf: bool = False) -> int:
    if module not in BATCH_PLAN:
        raise SystemExit(f"Unknown module: {module}")

    print("=" * 78)
    print(f"PREPARING CHECKPOINT {module}")
    print("=" * 78)

    reset_oltp()
    reset_dw()

    batches = BATCH_PLAN[module]
    for batch in batches:
        generator.run_batch(batch)

    replay_solutions(SOLUTION_PLAN[module])

    if with_perf:
        generator.run_batch("perf_large", "large")

    runner = vlib.CheckRunner(f"Checkpoint {module} baseline verification")
    verify_baseline(runner)
    return runner.summary()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare a deterministic NovaRetail checkpoint")
    parser.add_argument("--prepare", required=True, choices=MODULES, help="Target module checkpoint")
    parser.add_argument(
        "--with-perf",
        action="store_true",
        help="Also load the ~1M row perf_large staging dataset (Module 10).",
    )
    args = parser.parse_args(argv)
    return prepare(args.prepare, with_perf=args.with_perf)


if __name__ == "__main__":
    raise SystemExit(main())
