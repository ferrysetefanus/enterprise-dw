#!/usr/bin/env python3
"""Phase 03 / Modul 03 auto-verifier.

Validates the 3-tier DQ screens, quarantine tables, error-event schema,
audit dimension, deduplication into ods.*, and the Superset DQ view
against live Docker services (Day 1 clean + Day 3 dirty batches).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from verifier_lib import (  # noqa: E402
    CheckRunner,
    fetch_all_dw,
    fetch_one_dw,
    load_infra_env,
    run_hop_file,
    run_sql_dw,
    service_states,
)

MODULE = ROOT / "modules" / "m03_dq_quarantine_audit"
README = MODULE / "README.md"
LAB = MODULE / "LAB.md"
DDL = MODULE / "sql" / "01_create_dq_audit_ods.sql"
SUPERSET_ZIP = MODULE / "solution" / "superset_m03_dq_charts.zip"
CHECKPOINT = ROOT / "scripts" / "checkpoint.py"
GENERATOR = ROOT / "scripts" / "data_generator.py"

PIPELINES = [
    "pl_meta_start_audit.hpl",
    "pl_dq_clean_pos_sales.hpl",
    "pl_dq_clean_customers.hpl",
    "pl_ods_passthrough_masters.hpl",
]
WORKFLOW = "wf_dq_and_ods.hwf"
M02_WORKFLOW = "solution/m02/wf_extract_all.hwf"

ODS_TABLES = [
    "categories", "products", "stores", "employees", "pos_sales_lines",
    "crm_customers", "promotions", "vendors", "fx_rates", "ecom_orders",
    "ecom_order_items", "inventory_snapshots", "purchase_orders",
    "purchase_order_items",
]
RULE_CODES = {
    "COL_SKU_NOT_NULL", "BIZ_PRICE_POSITIVE", "STR_STORE_EXISTS",
    "COL_EMAIL_FORMAT", "BIZ_CUST_DEDUP",
}
DAY1_ODS_COUNTS = {
    "categories": 34, "products": 150, "stores": 12, "employees": 60,
    "pos_sales_lines": 21000, "crm_customers": 500, "promotions": 15,
    "vendors": 20, "fx_rates": 270, "ecom_orders": 1500,
    "ecom_order_items": 4000, "inventory_snapshots": 10800,
    "purchase_orders": 600, "purchase_order_items": 1200,
}


def q1(sql: str, params=None) -> int:
    row = fetch_one_dw(sql, params)
    return int(row[0]) if row else 0


def read_xml(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8"))


def check_environment(runner: CheckRunner) -> None:
    path = ROOT / "hop" / "project" / "metadata" / "rdbms" / "dw_db.json"
    runner.check("Hop metadata dw_db.json exists", path.exists())
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            runner.check(
                "Hop metadata dw_db.json valid",
                payload.get("name") == "dw_db" and "POSTGRESQL" in payload.get("rdbms", {}),
            )
        except Exception as exc:
            runner.check("Hop metadata dw_db.json valid", False, str(exc))

    env = ROOT / "hop" / "project" / "env-dev.json"
    if env.exists():
        try:
            payload = json.loads(env.read_text(encoding="utf-8"))
            names = {item.get("name") for item in payload.get("variables", [])}
            runner.check("Hop environment exposes BATCH_NAME", "BATCH_NAME" in names)
        except Exception as exc:
            runner.check("Hop environment exposes BATCH_NAME", False, str(exc))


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

    note_text = "\n".join((n.text or "") for n in root.findall(".//notepads/notepad/note"))
    for tag in ("#Story", "#HowToTest", "#Author"):
        runner.check(f"{path.name} notepad {tag}", tag in note_text)

    raw = path.read_text(encoding="utf-8")
    runner.check(
        f"{path.name} has no hardcoded absolute path",
        re.search(r"[A-Za-z]:\\|/C:/|/D:/", raw) is None,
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
    for path in (README, LAB, DDL, SUPERSET_ZIP):
        runner.check(f"artifact {path.relative_to(ROOT)} exists", path.exists())

    ddl_text = DDL.read_text(encoding="utf-8") if DDL.exists() else ""
    runner.check("DDL defines dw.dim_audit", "dw.dim_audit" in ddl_text)
    runner.check("DDL defines dq.dim_dq_rule", "dq.dim_dq_rule" in ddl_text)
    for code in sorted(RULE_CODES):
        runner.check(f"DDL seeds rule {code}", code in ddl_text)
    runner.check("DDL defines dq.fact_dq_error_event", "dq.fact_dq_error_event" in ddl_text)
    runner.check("DDL defines dq.quarantine_pos_sales", "dq.quarantine_pos_sales" in ddl_text)
    runner.check("DDL defines dq.quarantine_customers", "dq.quarantine_customers" in ddl_text)
    for table in ODS_TABLES:
        runner.check(f"DDL defines ods.{table}", f"ods.{table}" in ddl_text)
    runner.check("DDL defines dq.v_bi_dq_summary", "dq.v_bi_dq_summary" in ddl_text)

    if SUPERSET_ZIP.exists():
        try:
            with zipfile.ZipFile(SUPERSET_ZIP) as zf:
                names = zf.namelist()
            runner.check("Superset zip has manifest.json", "manifest.json" in names)
            runner.check(
                "Superset zip has both chart definitions",
                "charts/m03_dq_error_count_by_rule_severity.json" in names
                and "charts/m03_pass_vs_quarantine_rate_by_source.json" in names,
            )
        except Exception as exc:
            runner.check("Superset zip is a valid zip", False, str(exc))

    base = ROOT / "hop" / "project" / ("solution" if mode == "solution" else "workspace") / "m03"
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
                runner.check(f"{WORKFLOW} references {filename}", filename in referenced)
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
        runner.check("apply 01_create_dq_audit_ods.sql", True)
        return True
    except Exception as exc:
        runner.check("apply 01_create_dq_audit_ods.sql", False, str(exc))
        return False


def run_workflow(runner: CheckRunner, mode: str, batch: str, label: str) -> bool:
    relative = f"{'solution' if mode == 'solution' else 'workspace'}/m03/{WORKFLOW}"
    result = run_hop_file(relative, params={"BATCH_NAME": batch}, timeout=1200)
    combined = (result.stderr or result.stdout or "").strip()
    tail = combined.splitlines()[-1] if combined else ""
    ok = result.returncode == 0
    runner.check(f"{label} exit code 0", ok, tail)
    if not ok:
        print(result.stdout)
        print(result.stderr)
    return ok


def run_staging(batch: str) -> subprocess.CompletedProcess:
    return run_hop_file(M02_WORKFLOW, params={"BATCH_NAME": batch}, timeout=1200)


def run_generator(batch: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--batch", batch],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )


def audit_row(batch: str):
    return fetch_one_dw(
        "SELECT audit_sk, status, rows_extracted, rows_rejected, dq_pass_rate "
        "FROM dw.dim_audit WHERE batch_name = %s ORDER BY audit_sk DESC LIMIT 1",
        (batch,),
    )


def audit_sk(batch: str) -> int:
    row = audit_row(batch)
    return int(row[0]) if row else -999


def check_day1(runner: CheckRunner) -> None:
    audit = audit_row("day1")
    runner.check_equal("day1 audit rows recorded", 1 if audit else 0, 1)
    if audit:
        runner.check_equal("day1 audit status", audit[1], "SUCCESS")
        runner.check_equal("day1 audit rows_extracted", audit[2], 21500)
        runner.check_equal("day1 audit rows_rejected", audit[3], 0)
        runner.check_equal("day1 audit dq_pass_rate", float(audit[4]), 100.0)

    sk = audit_sk("day1")
    runner.check_equal("day1 quarantine_pos_sales rows", q1("SELECT COUNT(*) FROM dq.quarantine_pos_sales WHERE audit_sk = %s", (sk,)), 0)
    runner.check_equal("day1 quarantine_customers rows", q1("SELECT COUNT(*) FROM dq.quarantine_customers WHERE audit_sk = %s", (sk,)), 0)
    runner.check_equal("day1 fact_dq_error_event rows", q1("SELECT COUNT(*) FROM dq.fact_dq_error_event WHERE audit_sk = %s", (sk,)), 0)

    for table, expected in DAY1_ODS_COUNTS.items():
        runner.check_equal(
            f"day1 ods.{table} rows",
            q1(f"SELECT COUNT(*) FROM ods.{table} WHERE audit_sk = %s", (sk,)),
            expected,
        )
    runner.check_equal(
        "day1 ods.crm_customers distinct customer_code",
        q1("SELECT COUNT(DISTINCT customer_code) FROM ods.crm_customers WHERE audit_sk = %s", (sk,)),
        500,
    )
    runner.check_equal(
        "day1 ods.pos_sales_lines null sku leaks",
        q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE audit_sk = %s AND sku_code IS NULL", (sk,)),
        0,
    )
    runner.check_equal(
        "day1 ods.pos_sales_lines bad price leaks",
        q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE audit_sk = %s AND unit_price <= 0", (sk,)),
        0,
    )
    runner.check_equal(
        "day1 dq.v_bi_dq_summary error total",
        q1("SELECT COALESCE(SUM(error_count),0) FROM dq.v_bi_dq_summary WHERE batch_name = 'day1'"),
        0,
    )


def check_day3(runner: CheckRunner, staged_pos_lines: int, staged_crm: int) -> None:
    audit = audit_row("day3")
    runner.check_equal("day3 audit rows recorded", 1 if audit else 0, 1)
    sk = audit_sk("day3")
    expected_extracted = staged_pos_lines + staged_crm
    expected_rate = round(100.0 * (expected_extracted - 25) / expected_extracted, 2) if expected_extracted else 0.0
    if audit:
        runner.check_equal("day3 audit status", audit[1], "SUCCESS")
        runner.check_equal("day3 audit rows_extracted", audit[2], expected_extracted)
        runner.check_equal("day3 audit rows_rejected", audit[3], 25)
        runner.check_equal("day3 audit dq_pass_rate", float(audit[4]), expected_rate)

    runner.check_equal(
        "seed audit_sk -1 exists",
        q1("SELECT COUNT(*) FROM dw.dim_audit WHERE audit_sk = -1"),
        1,
    )
    rules = {row[0] for row in fetch_all_dw("SELECT rule_code FROM dq.dim_dq_rule")}
    runner.check_equal("dq rule catalogue", rules, RULE_CODES)

    reasons = {
        row[0]: row[1]
        for row in fetch_all_dw(
            "SELECT error_reason, COUNT(*) FROM dq.quarantine_pos_sales WHERE audit_sk = %s GROUP BY error_reason",
            (sk,),
        )
    }
    runner.check_equal(
        "day3 quarantine_pos_sales by reason",
        reasons,
        {"COL_SKU_NOT_NULL": 5, "BIZ_PRICE_POSITIVE": 5, "STR_STORE_EXISTS": 5},
    )
    tx_ids = [
        row[0]
        for row in fetch_all_dw(
            "SELECT transaction_id FROM dq.quarantine_pos_sales WHERE audit_sk = %s ORDER BY transaction_id",
            (sk,),
        )
    ]
    runner.check_equal("day3 quarantined transaction ids", tx_ids, list(range(8101, 8116)))

    runner.check_equal(
        "day3 quarantine_customers rows",
        q1("SELECT COUNT(*) FROM dq.quarantine_customers WHERE audit_sk = %s", (sk,)),
        10,
    )
    runner.check_equal(
        "day3 quarantine_customers all BIZ_CUST_DEDUP",
        q1("SELECT COUNT(*) FROM dq.quarantine_customers WHERE audit_sk = %s AND error_reason = 'BIZ_CUST_DEDUP'", (sk,)),
        10,
    )

    events = {
        row[0]: row[1]
        for row in fetch_all_dw(
            "SELECT r.rule_code, COUNT(*) FROM dq.fact_dq_error_event e "
            "JOIN dq.dim_dq_rule r ON r.dq_rule_sk = e.dq_rule_sk "
            "WHERE e.audit_sk = %s GROUP BY r.rule_code",
            (sk,),
        )
    }
    runner.check_equal(
        "day3 error events by rule",
        events,
        {
            "COL_SKU_NOT_NULL": 5,
            "BIZ_PRICE_POSITIVE": 5,
            "STR_STORE_EXISTS": 5,
            "COL_EMAIL_FORMAT": 10,
            "BIZ_CUST_DEDUP": 10,
        },
    )

    runner.check_equal(
        "day3 ods.pos_sales_lines rows (staged - 15 dirty)",
        q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE audit_sk = %s", (sk,)),
        staged_pos_lines - 15,
    )
    runner.check_equal(
        "day3 ods.pos_sales_lines null sku leaks",
        q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE audit_sk = %s AND sku_code IS NULL", (sk,)),
        0,
    )
    runner.check_equal(
        "day3 ods.pos_sales_lines bad price leaks",
        q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE audit_sk = %s AND unit_price <= 0", (sk,)),
        0,
    )
    runner.check_equal(
        "day3 ods.pos_sales_lines orphan store leaks",
        q1(
            "SELECT COUNT(*) FROM ods.pos_sales_lines p WHERE p.audit_sk = %s "
            "AND NOT EXISTS (SELECT 1 FROM stg.stores s WHERE s.store_id = p.store_id)",
            (sk,),
        ),
        0,
    )

    runner.check_equal(
        "day3 ods.crm_customers rows",
        q1("SELECT COUNT(*) FROM ods.crm_customers WHERE audit_sk = %s", (sk,)),
        500,
    )
    runner.check_equal(
        "day3 ods.crm_customers distinct customer_code",
        q1("SELECT COUNT(DISTINCT customer_code) FROM ods.crm_customers WHERE audit_sk = %s", (sk,)),
        500,
    )
    runner.check_equal(
        "day3 ods.crm_customers invalid emails normalized",
        q1("SELECT COUNT(*) FROM ods.crm_customers WHERE audit_sk = %s AND email = 'invalid@unknown.local'", (sk,)),
        10,
    )
    runner.check_equal(
        "day3 ods.crm_customers remaining invalid emails",
        q1("SELECT COUNT(*) FROM ods.crm_customers WHERE audit_sk = %s AND email NOT LIKE '%%@%%.%%'", (sk,)),
        0,
    )

    fk_unions = " UNION ALL ".join(
        f"SELECT COUNT(*) FROM ods.{t} o WHERE NOT EXISTS "
        f"(SELECT 1 FROM dw.dim_audit a WHERE a.audit_sk = o.audit_sk)"
        for t in ODS_TABLES
    )
    runner.check_equal(
        "ods audit_sk referential integrity (all tables)",
        q1(f"SELECT COALESCE(SUM(c),0) FROM ({fk_unions}) x(c)"),
        0,
    )

    view_rows = fetch_all_dw(
        "SELECT severity, SUM(error_count) FROM dq.v_bi_dq_summary "
        "WHERE batch_name = 'day3' GROUP BY severity ORDER BY severity"
    )
    runner.check_equal(
        "day3 dq.v_bi_dq_summary errors by severity",
        {row[0]: int(row[1]) for row in view_rows},
        {"FATAL": 15, "WARNING": 20},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Modul 03 live verifier")
    parser.add_argument("--mode", choices=["solution", "workspace"], default="solution")
    args = parser.parse_args(argv)

    load_infra_env()
    runner = CheckRunner(f"Modul 03 verification (mode={args.mode})")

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

    if not run_checkpoint(runner, "m03"):
        return runner.finish()
    if not apply_ddl(runner):
        return runner.finish()

    # Day 1: clean batch must pass 100%.
    if not run_workflow(runner, args.mode, "day1", "day1 DQ cleanse"):
        return runner.finish()
    check_day1(runner)

    # Idempotency of the same batch.
    if run_workflow(runner, args.mode, "day1", "day1 idempotent rerun"):
        runner.check_equal(
            "day1 rerun keeps single audit row",
            q1("SELECT COUNT(*) FROM dw.dim_audit WHERE batch_name = 'day1'"),
            1,
        )
        runner.check_equal(
            "day1 rerun keeps ods.pos_sales_lines rows",
            q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE _batch_name = 'day1'"),
            21000,
        )

    # Day 3: dirty data must be quarantined, never leaked into ods.
    gen = run_generator("day3")
    runner.check(
        "data_generator --batch day3 exit code 0",
        gen.returncode == 0,
        (gen.stderr or gen.stdout).strip().splitlines()[-1] if (gen.stderr or gen.stdout) else "",
    )
    if gen.returncode != 0:
        return runner.finish()

    staging = run_staging("day3")
    tail = (staging.stderr or staging.stdout or "").strip()
    runner.check(
        "day3 staging extraction (M02 workflow) exit code 0",
        staging.returncode == 0,
        tail.splitlines()[-1] if tail else "",
    )
    if staging.returncode != 0:
        print(staging.stdout)
        print(staging.stderr)
        return runner.finish()

    staged_pos_lines = q1(
        "SELECT COUNT(*) FROM stg.pos_transaction_items i "
        "JOIN stg.pos_transactions t ON t.transaction_id = i.transaction_id "
        "WHERE t._batch_name = 'day3' AND i._batch_name = 'day3'"
    )
    staged_crm = q1("SELECT COUNT(*) FROM stg.crm_customers WHERE _batch_name = 'day3'")
    runner.check_equal("day3 staged CRM rows (500 + 10 duplicates)", staged_crm, 510)
    runner.check_ge("day3 staged POS lines carry the 15 dirty rows", staged_pos_lines, 15)

    if not run_workflow(runner, args.mode, "day3", "day3 DQ cleanse"):
        return runner.finish()
    check_day3(runner, staged_pos_lines, staged_crm)

    # Idempotency of the Day 3 batch.
    if run_workflow(runner, args.mode, "day3", "day3 idempotent rerun"):
        sk = audit_sk("day3")
        runner.check_equal(
            "day3 rerun keeps single audit row",
            q1("SELECT COUNT(*) FROM dw.dim_audit WHERE batch_name = 'day3'"),
            1,
        )
        runner.check_equal(
            "day3 rerun keeps quarantine_pos_sales rows",
            q1("SELECT COUNT(*) FROM dq.quarantine_pos_sales WHERE audit_sk = %s", (sk,)),
            15,
        )
        runner.check_equal(
            "day3 rerun keeps error events",
            q1("SELECT COUNT(*) FROM dq.fact_dq_error_event WHERE audit_sk = %s", (sk,)),
            35,
        )

    # checkpoint m04 must replay M01 + M02 + M03 (day1 clean) from scratch.
    if run_checkpoint(runner, "m04"):
        audit = audit_row("day1")
        runner.check_equal(
            "checkpoint m04 replayed day1 audit is SUCCESS/100%",
            (audit[1], float(audit[4])) if audit else None,
            ("SUCCESS", 100.0),
        )
        runner.check_equal(
            "checkpoint m04 replayed ods day1 pos_sales_lines",
            q1("SELECT COUNT(*) FROM ods.pos_sales_lines WHERE _batch_name = 'day1'"),
            21000,
        )
        runner.check_equal(
            "checkpoint m04 replayed quarantine is empty",
            q1("SELECT COUNT(*) FROM dq.quarantine_pos_sales"),
            0,
        )

    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(main())
