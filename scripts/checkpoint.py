#!/usr/bin/env python3
"""Deterministic checkpoint manager for the NovaRetail course.

`--prepare m01` returns the platform to the clean Day 1 baseline (five empty
DW schemas + OLTP Day 1 + landing/day1). `--prepare m02` additionally replays
Modul 01: creates `meta.source_profile_snapshot` and runs the profiling
pipeline. `--prepare m03` replays Modul 01 and Modul 02 (staging extraction for
day1). `--prepare m04` additionally replays Modul 03 (DQ screens, quarantine,
audit dimension and ODS load for day1). Later phases extend PREPARE_TARGETS
with their replay artefacts.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifier_lib import (  # noqa: E402
    CheckRunner,
    fetch_all_dw,
    fetch_one_dw,
    fetch_one_oltp,
    run_hop_file,
    run_sql_dw,
    run_sql_oltp,
    service_states,
)

LANDING_ROOT = ROOT / "data" / "landing"
M01_PROFILE_SQL = (
    ROOT / "modules" / "m01_architecture_profiling" / "sql" / "01_create_profile_table.sql"
)
M01_PIPELINE = "solution/m01/pl_m01_source_profile.hpl"
M02_STAGING_SQL = (
    ROOT / "modules" / "m02_staging_extraction" / "sql" / "01_create_staging_and_watermark.sql"
)
M02_WORKFLOW = "solution/m02/wf_extract_all.hwf"
M03_DDL = (
    ROOT / "modules" / "m03_dq_quarantine_audit" / "sql" / "01_create_dq_audit_ods.sql"
)
M03_WORKFLOW = "solution/m03/wf_dq_and_ods.hwf"
PREPARE_TARGETS = ["m01", "m02", "m03", "m04"]


def reset_dw_schemas() -> None:
    run_sql_dw(
        """
        DROP SCHEMA IF EXISTS stg CASCADE;
        DROP SCHEMA IF EXISTS dq  CASCADE;
        DROP SCHEMA IF EXISTS ods CASCADE;
        DROP SCHEMA IF EXISTS dw  CASCADE;
        DROP SCHEMA IF EXISTS meta CASCADE;

        CREATE SCHEMA stg;
        CREATE SCHEMA dq;
        CREATE SCHEMA ods;
        CREATE SCHEMA dw;
        CREATE SCHEMA meta;
        """
    )


def reset_oltp() -> None:
    run_sql_oltp(
        """
        TRUNCATE TABLE
            pos_transaction_items,
            pos_transactions,
            ecom_order_items,
            ecom_orders,
            inventory_snapshots,
            purchase_order_items,
            purchase_orders,
            products,
            employees,
            stores,
            categories
        RESTART IDENTITY CASCADE
        """
    )


def reset_landing() -> None:
    if LANDING_ROOT.exists():
        shutil.rmtree(LANDING_ROOT)
    LANDING_ROOT.mkdir(parents=True, exist_ok=True)


def run_generator(batch: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "data_generator.py"), "--batch", batch],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )


def csv_rows(path: Path) -> int:
    with path.open(encoding="utf-8", newline="") as handle:
        return max(0, sum(1 for _ in csv.DictReader(handle)))


def json_rows(path: Path) -> int:
    return len(json.loads(path.read_text(encoding="utf-8")))


def verify_day1(runner: CheckRunner) -> None:
    expected_oltp = {
        "categories": 34,
        "stores": 12,
        "employees": 60,
        "products": 150,
        "pos_transactions": 7000,
        "pos_transaction_items": 21000,
        "ecom_orders": 1500,
        "ecom_order_items": 4000,
        "inventory_snapshots": 10800,
        "purchase_orders": 600,
        "purchase_order_items": 1200,
    }
    for table, expected in expected_oltp.items():
        count = fetch_one_oltp(f"SELECT COUNT(*) FROM {table}")
        runner.check_equal(f"OLTP {table} rows", int(count[0]) if count else 0, expected)

    schemas = {
        row[0]
        for row in fetch_all_dw(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name IN ('stg','dq','ods','dw','meta')"
        )
    }
    runner.check_equal("DW schemas created", schemas, {"stg", "dq", "ods", "dw", "meta"})

    day1 = LANDING_ROOT / "day1"
    runner.check_equal("landing day1 CRM rows", csv_rows(day1 / "crm_customers_day1.csv"), 500)
    runner.check_equal("landing day1 promotion rows", csv_rows(day1 / "promotions_day1.csv"), 15)
    runner.check_equal("landing day1 vendor rows", json_rows(day1 / "vendor_catalog_day1.json"), 20)
    runner.check_equal("landing day1 FX rows", json_rows(day1 / "fx_rates_day1.json"), 270)


def apply_m01(runner: CheckRunner) -> None:
    """Replay Modul 01: create the profile table and run the profiling pipeline."""
    try:
        sql = M01_PROFILE_SQL.read_text(encoding="utf-8")
        run_sql_dw(sql)
        runner.check("M01 profile table created", True)
    except Exception as exc:
        runner.check("M01 profile table created", False, str(exc))
        return

    result = run_hop_file(M01_PIPELINE, timeout=900)
    tail = ""
    combined = (result.stderr or result.stdout or "").strip()
    if combined:
        tail = combined.splitlines()[-1]
    runner.check("M01 profiling pipeline exit code 0", result.returncode == 0, tail)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        return

    rows = fetch_all_dw(
        "SELECT source_name, row_count FROM meta.source_profile_snapshot "
        "ORDER BY source_name"
    )
    sources = {row[0] for row in rows}
    runner.check_equal(
        "M01 profile snapshot has 2 source rows", len(rows), 2
    )
    runner.check_equal(
        "M01 profile snapshot sources",
        sources,
        {"products", "pos_transaction_items"},
    )


def apply_m02(runner: CheckRunner) -> None:
    """Replay Modul 02: create staging/watermark and extract day1."""
    try:
        sql = M02_STAGING_SQL.read_text(encoding="utf-8")
        run_sql_dw(sql)
        runner.check("M02 staging and watermark tables created", True)
    except Exception as exc:
        runner.check("M02 staging and watermark tables created", False, str(exc))
        return

    result = run_hop_file(M02_WORKFLOW, params={"BATCH_NAME": "day1"}, timeout=900)
    tail = ""
    combined = (result.stderr or result.stdout or "").strip()
    if combined:
        tail = combined.splitlines()[-1]
    runner.check("M02 wf_extract_all day1 exit code 0", result.returncode == 0, tail)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        return

    expected = {
        "categories": 34,
        "products": 150,
        "stores": 12,
        "employees": 60,
        "pos_transactions": 7000,
        "pos_transaction_items": 21000,
        "ecom_orders": 1500,
        "ecom_order_items": 4000,
        "inventory_snapshots": 10800,
        "purchase_orders": 600,
        "purchase_order_items": 1200,
        "crm_customers": 500,
        "promotions": 15,
        "vendor_catalog": 20,
        "fx_rates": 270,
    }
    for table, count in expected.items():
        row = fetch_one_dw(
            f"SELECT COUNT(*) FROM stg.{table} WHERE _batch_name = 'day1'"
        )
        runner.check_equal(
            f"M02 staging day1 {table} rows",
            int(row[0]) if row else 0,
            count,
        )

    wm = fetch_one_dw(
        "SELECT COUNT(*) FROM meta.etl_watermark "
        "WHERE last_batch_name = 'day1'"
    )
    runner.check_equal(
        "M02 watermarks advanced for day1 sources",
        int(wm[0]) if wm else 0,
        15,
    )


def apply_m03(runner: CheckRunner) -> None:
    """Replay Modul 03: create DQ/audit/ODS tables and cleanse day1."""
    try:
        sql = M03_DDL.read_text(encoding="utf-8")
        run_sql_dw(sql)
        runner.check("M03 DQ, audit and ODS tables created", True)
    except Exception as exc:
        runner.check("M03 DQ, audit and ODS tables created", False, str(exc))
        return

    result = run_hop_file(M03_WORKFLOW, params={"BATCH_NAME": "day1"}, timeout=900)
    tail = ""
    combined = (result.stderr or result.stdout or "").strip()
    if combined:
        tail = combined.splitlines()[-1]
    runner.check("M03 wf_dq_and_ods day1 exit code 0", result.returncode == 0, tail)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        return

    audit = fetch_one_dw(
        "SELECT status, dq_pass_rate, rows_rejected FROM dw.dim_audit "
        "WHERE batch_name = 'day1'"
    )
    runner.check_equal(
        "M03 day1 audit status/pass-rate/rejected",
        (audit[0], float(audit[1]), audit[2]) if audit else None,
        ("SUCCESS", 100.0, 0),
    )
    pos = fetch_one_dw(
        "SELECT COUNT(*) FROM ods.pos_sales_lines WHERE _batch_name = 'day1'"
    )
    runner.check_equal(
        "M03 ODS day1 pos_sales_lines rows", int(pos[0]) if pos else 0, 21000
    )


def prepare(target: str) -> int:
    runner = CheckRunner(f"Checkpoint --prepare {target}")

    states = service_states()
    for service in ("pg-oltp", "pg-dw"):
        state = states.get(service, {})
        runner.check(
            f"Service {service} running/healthy",
            state.get("state") == "running" and state.get("health") in ("healthy", ""),
            f"state={state.get('state')}, health={state.get('health')}",
        )
    if runner.failed:
        return runner.finish()

    try:
        reset_dw_schemas()
        runner.check("DW schemas reset to stg/dq/ods/dw/meta", True)
    except Exception as exc:
        runner.check("DW schemas reset", False, str(exc))

    try:
        reset_oltp()
        reset_landing()
        runner.check("OLTP tables truncated and landing reset", True)
    except Exception as exc:
        runner.check("OLTP tables truncated and landing reset", False, str(exc))

    result = run_generator("day1")
    runner.check(
        "data_generator --batch day1 exit code 0",
        result.returncode == 0,
        (result.stderr or result.stdout).strip().splitlines()[-1] if (result.stderr or result.stdout) else "",
    )
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        return runner.finish()

    verify_day1(runner)
    if target in ("m02", "m03", "m04"):
        apply_m01(runner)
    if target in ("m03", "m04"):
        apply_m02(runner)
    if target == "m04":
        apply_m03(runner)
    return runner.finish()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NovaRetail checkpoint manager")
    parser.add_argument(
        "--prepare",
        required=True,
        help="Target module checkpoint, e.g. m01, m02, m03 or m04",
    )
    args = parser.parse_args(argv)

    if args.prepare not in PREPARE_TARGETS:
        print(
            f"[FAIL] Checkpoint '{args.prepare}' is not implemented yet. "
            f"Available: {', '.join(PREPARE_TARGETS)}",
            file=sys.stderr,
        )
        return 1

    return prepare(args.prepare)


if __name__ == "__main__":
    raise SystemExit(main())
