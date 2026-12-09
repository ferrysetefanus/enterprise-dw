#!/usr/bin/env python3
"""Phase 02 / Modul 02 auto-verifier.

Validates the staging area, incremental watermark extraction, CSV/JSON drops,
soft-delete capture, and batch idempotency against live Docker services.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from verifier_lib import (  # noqa: E402
    CheckRunner,
    fetch_all_dw,
    fetch_one_dw,
    fetch_one_oltp,
    load_infra_env,
    run_hop_file,
    run_sql_dw,
    service_states,
)

MODULE = ROOT / "modules" / "m02_staging_extraction"
README = MODULE / "README.md"
LAB = MODULE / "LAB.md"
DDL = MODULE / "sql" / "01_create_staging_and_watermark.sql"
CHECKPOINT = ROOT / "scripts" / "checkpoint.py"
GENERATOR = ROOT / "scripts" / "data_generator.py"

PIPELINES = [
    "pl_stg_prepare_batch.hpl",
    "pl_stg_extract_oltp_master.hpl",
    "pl_stg_extract_oltp_master_ref.hpl",
    "pl_stg_extract_oltp_tx.hpl",
    "pl_stg_extract_oltp_tx_items.hpl",
    "pl_stg_extract_oltp_tx_inventory.hpl",
    "pl_stg_extract_csv.hpl",
    "pl_stg_extract_json.hpl",
    "pl_stg_update_watermark.hpl",
]
WORKFLOW = "wf_extract_all.hwf"

STAGING_TABLES = [
    "categories", "products", "stores", "employees", "pos_transactions",
    "pos_transaction_items", "ecom_orders", "ecom_order_items",
    "inventory_snapshots", "purchase_orders", "purchase_order_items",
    "crm_customers", "promotions", "vendor_catalog", "fx_rates",
]
OLTP_TABLES = STAGING_TABLES[:11]
FILE_TABLES = ["crm_customers", "promotions", "vendor_catalog", "fx_rates"]

DAY1_COUNTS = {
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
DAY2_FILE_COUNTS = {
    "crm_customers": 500,
    "promotions": 15,
    "vendor_catalog": 20,
    "fx_rates": 3,
}


def read_xml(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8"))


def check_environment(runner: CheckRunner) -> None:
    for name in ("oltp_db", "dw_db"):
        path = ROOT / "hop" / "project" / "metadata" / "rdbms" / f"{name}.json"
        runner.check(f"Hop metadata {name}.json exists", path.exists())
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                runner.check(
                    f"Hop metadata {name}.json valid",
                    payload.get("name") == name and "POSTGRESQL" in payload.get("rdbms", {}),
                )
            except Exception as exc:
                runner.check(f"Hop metadata {name}.json valid", False, str(exc))

    env = ROOT / "hop" / "project" / "env-dev.json"
    if env.exists():
        try:
            payload = json.loads(env.read_text(encoding="utf-8"))
            names = {item.get("name") for item in payload.get("variables", [])}
            runner.check(
                "Hop environment exposes BATCH_NAME/LANDING_DIR",
                {"BATCH_NAME", "LANDING_DIR"} <= names,
            )
        except Exception as exc:
            runner.check("Hop environment exposes BATCH_NAME/LANDING_DIR", False, str(exc))


def check_pipeline_standard(runner: CheckRunner, path: Path) -> None:
    try:
        root = read_xml(path)
    except Exception as exc:
        runner.check(f"{path.name} XML well-formed", False, str(exc))
        return
    info = root.find("info")
    transforms = root.findall("transform")
    runner.check(
        f"{path.name} name matches filename",
        info is not None
        and info.findtext("name") == path.stem
        and info.findtext("name_sync_with_filename") == "Y",
    )
    runner.check(f"{path.name} <20 transforms", len(transforms) < 20, f"count={len(transforms)}")
    params = {p.findtext("name") for p in root.findall(".//parameters/parameter")}
    runner.check(f"{path.name} declares BATCH_NAME parameter", "BATCH_NAME" in params)

    note_text = "\n".join(
        (n.text or "") for n in root.findall(".//notepads/notepad/note")
    )
    for tag in ("#Story", "#HowToTest", "#Author"):
        runner.check(f"{path.name} notepad {tag}", tag in note_text)

    raw = path.read_text(encoding="utf-8")
    runner.check(
        f"{path.name} has no hardcoded absolute path",
        re.search(r"[A-Za-z]:\\\\|/C:/|/D:/", raw) is None,
    )
    names = [t.findtext("name") or "" for t in transforms]
    runner.check(f"{path.name} transform names unique", len(names) == len(set(names)))
    runner.check(
        f"{path.name} transform names <=20 chars",
        all(len(name) <= 20 for name in names),
        ", ".join(name for name in names if len(name) > 20),
    )
    grid = True
    for transform in transforms:
        gui = transform.find("GUI")
        if gui is None:
            grid = False
            continue
        if int(gui.findtext("xloc", "0")) % 32 or int(gui.findtext("yloc", "0")) % 32:
            grid = False
    runner.check(f"{path.name} layout on 32px grid", grid)


def check_artifacts(runner: CheckRunner, mode: str) -> Path:
    for path in (README, LAB, DDL):
        runner.check(f"artifact {path.relative_to(ROOT)} exists", path.exists())

    ddl_text = DDL.read_text(encoding="utf-8") if DDL.exists() else ""
    runner.check("DDL defines meta.etl_watermark", "meta.etl_watermark" in ddl_text)
    for table in STAGING_TABLES:
        runner.check(f"DDL defines stg.{table}", f"stg.{table}" in ddl_text)

    base = ROOT / "hop" / "project" / ("solution" if mode == "solution" else "workspace") / "m02"
    for filename in PIPELINES:
        path = base / filename
        runner.check(f"pipeline {filename} exists", path.exists())
        if path.exists():
            check_pipeline_standard(runner, path)

    workflow_path = base / WORKFLOW
    exists = workflow_path.exists()
    runner.check(f"workflow {WORKFLOW} exists", exists)
    if exists:
        try:
            root = read_xml(workflow_path)
            actions = root.findall("actions/action")
            runner.check(f"{WORKFLOW} <15 actions", len(actions) < 15, f"count={len(actions)}")
            types = [a.findtext("type") for a in actions]
            runner.check(f"{WORKFLOW} has START", "SPECIAL" in types)
            runner.check(f"{WORKFLOW} has SUCCESS", "SUCCESS" in types)
            runner.check(f"{WORKFLOW} logs BATCH_NAME", "WRITE_TO_LOG" in types)
            note_text = "\n".join(
                (n.text or "") for n in root.findall(".//notepads/notepad/note")
            )
            for tag in ("#Story", "#HowToTest", "#Author"):
                runner.check(f"{WORKFLOW} notepad {tag}", tag in note_text)
            referenced = " ".join(
                a.findtext("filename") or "" for a in actions if a.findtext("type") == "PIPELINE"
            )
            for filename in PIPELINES:
                runner.check(
                    f"{WORKFLOW} references {filename}",
                    filename in referenced,
                )
        except Exception as exc:
            runner.check(f"{WORKFLOW} XML well-formed", False, str(exc))
    return base


def run_checkpoint(runner: CheckRunner, target: str) -> bool:
    result = subprocess.run(
        [sys.executable, str(CHECKPOINT), "--prepare", target],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=1200,
    )
    combined = (result.stderr or result.stdout or "").strip()
    tail = combined.splitlines()[-1] if combined else ""
    ok = result.returncode == 0
    runner.check(f"checkpoint --prepare {target} exit code 0", ok, tail)
    if not ok:
        print(result.stdout)
        print(result.stderr)
    return ok


def apply_ddl(runner: CheckRunner) -> bool:
    try:
        run_sql_dw(DDL.read_text(encoding="utf-8"))
        runner.check("apply 01_create_staging_and_watermark.sql", True)
        return True
    except Exception as exc:
        runner.check("apply 01_create_staging_and_watermark.sql", False, str(exc))
        return False


def run_batch(runner: CheckRunner, mode: str, batch: str, label: str) -> bool:
    relative = f"{'solution' if mode == 'solution' else 'workspace'}/m02/{WORKFLOW}"
    result = run_hop_file(relative, params={"BATCH_NAME": batch}, timeout=1200)
    combined = (result.stderr or result.stdout or "").strip()
    tail = combined.splitlines()[-1] if combined else ""
    ok = result.returncode == 0
    runner.check(f"{label} exit code 0", ok, tail)
    if not ok:
        print(result.stdout)
        print(result.stderr)
    return ok


def staging_counts(batch: str) -> dict[str, int]:
    values = {}
    for table in STAGING_TABLES:
        row = fetch_one_dw(
            f"SELECT COUNT(*) FROM stg.{table} WHERE _batch_name = %s", (batch,)
        )
        values[table] = int(row[0]) if row else 0
    return values


def check_batch_counts(runner: CheckRunner, batch: str, expected: dict[str, int], label: str) -> None:
    actual = staging_counts(batch)
    for table, count in expected.items():
        runner.check_equal(f"{label}: stg.{table} rows", actual.get(table), count)
    runner.check_equal(
        f"{label}: all staging rows carry _batch_name={batch}",
        sum(actual.values()),
        sum(expected.values()),
    )


def watermark_map() -> dict[str, tuple]:
    rows = fetch_all_dw(
        "SELECT source_name, last_watermark_ts, last_batch_name FROM meta.etl_watermark"
    )
    return {row[0]: (row[1], row[2]) for row in rows}


def source_delta_count(table: str, watermark) -> int:
    row = fetch_one_oltp(
        f"SELECT COUNT(*) FROM {table} WHERE updated_at > %s", (watermark,)
    )
    return int(row[0]) if row else 0


def run_generator(batch: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--batch", batch],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Modul 02 live verifier")
    parser.add_argument("--mode", choices=["solution", "workspace"], default="solution")
    args = parser.parse_args(argv)

    load_infra_env()
    runner = CheckRunner(f"Modul 02 verification (mode={args.mode})")

    check_environment(runner)
    check_artifacts(runner, args.mode)

    states = service_states()
    for service in ("pg-oltp", "pg-dw", "hop-cli"):
        state = states.get(service, {})
        runner.check(
            f"Docker service {service} available",
            state.get("state") in ("running", "") or service == "hop-cli",
            f"state={state.get('state')}",
        )

    if not run_checkpoint(runner, "m02"):
        return runner.finish()
    if not apply_ddl(runner):
        return runner.finish()

    if not run_batch(runner, args.mode, "day1", "day1 extraction"):
        return runner.finish()
    check_batch_counts(runner, "day1", DAY1_COUNTS, "day1")
    day1_wm = watermark_map()
    runner.check_equal(
        "day1 watermarks recorded for 15 sources",
        sum(1 for _, batch in day1_wm.values() if batch == "day1"),
        15,
    )

    # Idempotency of the same batch.
    before = staging_counts("day1")
    if run_batch(runner, args.mode, "day1", "day1 idempotent rerun"):
        after = staging_counts("day1")
        runner.check_equal("day1 rerun keeps staging row counts", after, before)

    # Day2 delta.
    gen = run_generator("day2")
    runner.check(
        "data_generator --batch day2 exit code 0",
        gen.returncode == 0,
        (gen.stderr or gen.stdout).strip().splitlines()[-1]
        if (gen.stderr or gen.stdout)
        else "",
    )
    if gen.returncode != 0:
        return runner.finish()

    before_day2 = watermark_map()
    if not run_batch(runner, args.mode, "day2", "day2 extraction"):
        return runner.finish()

    expected_day2 = {}
    for table in OLTP_TABLES:
        expected_day2[table] = source_delta_count(table, before_day2[table][0])
    expected_day2.update(DAY2_FILE_COUNTS)
    check_batch_counts(runner, "day2", expected_day2, "day2")

    soft_deleted = fetch_all_dw(
        "SELECT transaction_id, is_deleted FROM stg.pos_transactions "
        "WHERE _batch_name = 'day2' AND is_deleted ORDER BY transaction_id"
    )
    runner.check_equal(
        "day2 staging captures 2 soft-deleted POS headers",
        [row[0] for row in soft_deleted],
        [123, 456],
    )

    after_day2 = watermark_map()
    for table in OLTP_TABLES:
        if expected_day2[table] <= 0:
            continue
        old_ts, _ = before_day2[table]
        new_ts, new_batch = after_day2[table]
        runner.check(
            f"watermark advanced for {table}",
            new_ts > old_ts and new_batch == "day2",
            f"{old_ts} -> {new_ts} ({new_batch})",
        )
    for table in FILE_TABLES:
        new_ts, new_batch = after_day2[table]
        runner.check(
            f"watermark batch recorded for {table}",
            new_batch == "day2" and new_ts >= before_day2[table][0],
            f"{before_day2[table][0]} -> {new_ts} ({new_batch})",
        )

    # Idempotency of the Day 2 batch.
    before_d2 = staging_counts("day2")
    if run_batch(runner, args.mode, "day2", "day2 idempotent rerun"):
        after_d2 = staging_counts("day2")
        runner.check_equal("day2 rerun keeps staging row counts", after_d2, before_d2)

    # checkpoint m03 must replay M01 + M02 Day1.
    if run_checkpoint(runner, "m03"):
        check_batch_counts(runner, "day1", DAY1_COUNTS, "checkpoint m03")
        snapshot = fetch_one_dw("SELECT COUNT(*) FROM meta.source_profile_snapshot")
        runner.check_equal(
            "checkpoint m03 keeps the M01 profile snapshot", int(snapshot[0]) if snapshot else 0, 2
        )

    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(main())
