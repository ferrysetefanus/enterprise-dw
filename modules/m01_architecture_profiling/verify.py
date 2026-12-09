#!/usr/bin/env python3
"""Phase 01 / Modul 01 auto-verifier.

Modes
-----
solution  : replay checkpoint m01, create the profile table, run the reference
            pipeline in hop/project/solution/m01, validate the snapshot values,
            prove idempotency, check the Superset DW connection, then replay
            checkpoint m02.
workspace : same data checks against the participant pipeline in
            hop/project/workspace/m01.

The verifier uses live Docker services (pg-oltp, pg-dw, hop-cli, superset) and
the shared library scripts/verifier_lib.py.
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
    wait_http,
)

MODULE = ROOT / "modules" / "m01_architecture_profiling"
README = MODULE / "README.md"
LAB = MODULE / "LAB.md"
DDL = MODULE / "sql" / "01_create_profile_table.sql"
QUERIES = MODULE / "sql" / "02_oltp_profiling_queries.sql"
CHECKPOINT = ROOT / "scripts" / "checkpoint.py"
SOLUTION_PIPELINE = "solution/m01/pl_m01_source_profile.hpl"
WORKSPACE_PIPELINE = "workspace/m01/pl_m01_source_profile.hpl"

REQUIRED_COLUMNS = {
    "profile_id",
    "source_name",
    "row_count",
    "null_key_count",
    "min_metric_val",
    "max_metric_val",
    "profiled_at",
}
SOURCES = {
    "products": "products",
    "pos_transaction_items": "pos_transaction_items",
}


def read_xml(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8"))


def check_metadata(runner: CheckRunner) -> None:
    for name in ("oltp_db", "dw_db"):
        path = ROOT / "hop" / "project" / "metadata" / "rdbms" / f"{name}.json"
        exists = path.exists()
        runner.check(f"Hop metadata {name}.json exists", exists, str(path))
        if not exists:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            ok = payload.get("name") == name and "POSTGRESQL" in payload.get("rdbms", {})
            runner.check(f"Hop metadata {name}.json valid PostgreSQL", ok)
        except Exception as exc:
            runner.check(f"Hop metadata {name}.json valid PostgreSQL", False, str(exc))

    local = ROOT / "hop" / "project" / "metadata" / "pipeline-run-configuration" / "local.json"
    exists = local.exists()
    runner.check("Hop local run configuration exists", exists)
    if exists:
        try:
            payload = json.loads(local.read_text(encoding="utf-8"))
            runner.check("Hop local run configuration valid", payload.get("name") == "local")
        except Exception as exc:
            runner.check("Hop local run configuration valid", False, str(exc))

    env = ROOT / "hop" / "project" / "env-dev.json"
    exists = env.exists()
    runner.check("Hop environment env-dev.json exists", exists)
    if exists:
        try:
            payload = json.loads(env.read_text(encoding="utf-8"))
            names = {item.get("name") for item in payload.get("variables", [])}
            required = {"OLTP_HOST", "OLTP_DB", "DW_HOST", "DW_DB", "LANDING_DIR"}
            runner.check("Hop environment exposes DW/OLTP variables", required <= names)
        except Exception as exc:
            runner.check("Hop environment exposes DW/OLTP variables", False, str(exc))


def check_artifacts(runner: CheckRunner, mode: str) -> Path | None:
    for path in (README, LAB, DDL, QUERIES):
        runner.check(f"artifact {path.relative_to(ROOT)} exists", path.exists())

    ddl_text = DDL.read_text(encoding="utf-8") if DDL.exists() else ""
    runner.check("DDL defines meta.source_profile_snapshot", "meta.source_profile_snapshot" in ddl_text)
    runner.check(
        "DDL defines all required columns",
        all(column in ddl_text for column in REQUIRED_COLUMNS),
    )
    queries_text = QUERIES.read_text(encoding="utf-8") if QUERIES.exists() else ""
    runner.check("profiling queries cover row count", "COUNT(*)" in queries_text)
    runner.check("profiling queries cover orphan FK", "orphan" in queries_text.lower())

    relative = SOLUTION_PIPELINE if mode == "solution" else WORKSPACE_PIPELINE
    pipeline_path = ROOT / "hop" / "project" / relative
    exists = pipeline_path.exists()
    runner.check(f"pipeline {relative} exists", exists, str(pipeline_path))
    if not exists:
        return None

    try:
        root = read_xml(pipeline_path)
    except Exception as exc:
        runner.check("pipeline XML is well-formed", False, str(exc))
        return None
    runner.check("pipeline XML is well-formed", True)

    info = root.find("info")
    runner.check(
        "pipeline name matches filename",
        info is not None
        and info.findtext("name") == pipeline_path.stem
        and info.findtext("name_sync_with_filename") == "Y",
    )

    transforms = root.findall("transform")
    runner.check("pipeline has <20 transforms", len(transforms) <= 20, f"count={len(transforms)}")
    types = [transform.findtext("type") for transform in transforms]
    for needed, minimum in (
        ("TableInput", 2),
        ("GroupBy", 2),
        ("Constant", 2),
        ("Calculator", 2),
        ("SelectValues", 2),
        ("Append", 1),
        ("TableOutput", 1),
    ):
        runner.check(
            f"pipeline uses {needed} >= {minimum}",
            types.count(needed) >= minimum,
            f"count={types.count(needed)}",
        )
    runner.check("pipeline avoids scripting transforms", not any("Script" in (t or "") for t in types))

    note_text = "\n".join(
        (note.text or "") for note in root.findall(".//notepads/notepad/note")
    )
    for tag in ("#Story", "#HowToTest", "#Author"):
        runner.check(f"pipeline notepad contains {tag}", tag in note_text)

    raw = pipeline_path.read_text(encoding="utf-8")
    runner.check(
        "pipeline has no hardcoded absolute path",
        re.search(r"[A-Za-z]:\\\\|/C:/|/D:/", raw) is None,
    )

    names = [transform.findtext("name") or "" for transform in transforms]
    runner.check("pipeline transform names are unique", len(names) == len(set(names)))
    runner.check(
        "pipeline transform names <= 20 characters",
        all(len(name) <= 20 for name in names),
        ", ".join(name for name in names if len(name) > 20),
    )
    grid_ok = True
    for transform in transforms:
        gui = transform.find("GUI")
        x = int(gui.findtext("xloc", "0")) if gui is not None else -1
        y = int(gui.findtext("yloc", "0")) if gui is not None else -1
        if x < 0 or y < 0 or x % 32 or y % 32:
            grid_ok = False
    runner.check("pipeline layout matches 32px grid", grid_ok)
    return pipeline_path


def apply_ddl(runner: CheckRunner) -> bool:
    try:
        run_sql_dw(DDL.read_text(encoding="utf-8"))
        runner.check("apply 01_create_profile_table.sql", True)
        return True
    except Exception as exc:
        runner.check("apply 01_create_profile_table.sql", False, str(exc))
        return False


def check_schema(runner: CheckRunner) -> None:
    rows = fetch_all_dw(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'meta' AND table_name = 'source_profile_snapshot'"
    )
    columns = {row[0] for row in rows}
    runner.check_equal("profile table columns", columns, REQUIRED_COLUMNS)


def run_pipeline(runner: CheckRunner, relative: str, label: str) -> bool:
    result = run_hop_file(relative, timeout=900)
    combined = (result.stderr or result.stdout or "").strip()
    tail = combined.splitlines()[-1] if combined else ""
    ok = result.returncode == 0
    runner.check(f"{label} exit code 0", ok, tail)
    if not ok:
        print(result.stdout)
        print(result.stderr)
    return ok


def check_profile_values(runner: CheckRunner, label: str) -> None:
    rows = fetch_all_dw(
        "SELECT source_name, row_count, null_key_count, min_metric_val, max_metric_val "
        "FROM meta.source_profile_snapshot ORDER BY source_name"
    )
    runner.check_equal(f"{label}: profile snapshot has 2 rows", len(rows), 2)
    actual = {
        row[0]: {
            "row_count": int(row[1]),
            "null_key_count": int(row[2]),
            "min_metric_val": row[3],
            "max_metric_val": row[4],
        }
        for row in rows
    }
    for source, table in SOURCES.items():
        expected = fetch_one_oltp(
            f"SELECT COUNT(*), COUNT(*) FILTER (WHERE sku_code IS NULL), "
            f"MIN(unit_price), MAX(unit_price) FROM {table}"
        )
        package = actual.get(source, {})
        runner.check_equal(
            f"{label}: {source} row_count",
            package.get("row_count"),
            int(expected[0]),
        )
        runner.check_equal(
            f"{label}: {source} null_key_count",
            package.get("null_key_count"),
            int(expected[1]),
        )
        runner.check_equal(
            f"{label}: {source} min_metric_val",
            package.get("min_metric_val"),
            expected[2],
        )
        runner.check_equal(
            f"{label}: {source} max_metric_val",
            package.get("max_metric_val"),
            expected[3],
        )


def check_superset(runner: CheckRunner) -> None:
    import requests

    status = wait_http("http://localhost:8088/health", expected=200, timeout=60)
    runner.check_equal("Superset /health HTTP", status, 200)
    if status != 200:
        return

    session = requests.Session()
    try:
        login = session.post(
            "http://localhost:8088/api/v1/security/login",
            json={
                "username": "admin",
                "password": "admin",
                "provider": "db",
                "refresh": False,
            },
            timeout=20,
        )
        runner.check_equal("Superset admin login HTTP", login.status_code, 200)
        if login.status_code != 200:
            return
        token = login.json().get("access_token", "")
        headers = {"Authorization": f"Bearer {token}"}

        csrf = session.get(
            "http://localhost:8088/api/v1/security/csrf_token/",
            headers=headers,
            timeout=20,
        )
        runner.check_equal("Superset CSRF token HTTP", csrf.status_code, 200)
        headers["X-CSRFToken"] = csrf.json().get("result", "")
        headers["Referer"] = "http://localhost:8088"

        databases = session.get(
            "http://localhost:8088/api/v1/database/",
            headers=headers,
            timeout=20,
        )
        runner.check_equal("Superset database list HTTP", databases.status_code, 200)
        names = {
            item.get("database_name")
            for item in databases.json().get("result", [])
        } if databases.status_code == 200 else set()
        runner.check(
            "Superset has 'NovaRetail DW (PostgreSQL)'",
            "NovaRetail DW (PostgreSQL)" in names,
            ", ".join(sorted(name for name in names if name)),
        )

        tested = session.post(
            "http://localhost:8088/api/v1/database/test_connection",
            headers=headers,
            json={
                "database_name": "NovaRetail DW (PostgreSQL)",
                "sqlalchemy_uri": (
                    "postgresql+psycopg2://dw_user:dw_pass@pg-dw:5432/novaretail_dw"
                ),
            },
            timeout=30,
        )
        runner.check_equal("Superset DW test connection HTTP", tested.status_code, 200)
        runner.check(
            "Superset DW test connection result OK",
            tested.status_code == 200 and tested.json().get("message") == "OK",
            tested.text[:200],
        )
    except Exception as exc:
        runner.check("Superset DW connection check", False, str(exc))


def run_checkpoint(runner: CheckRunner, target: str) -> bool:
    result = subprocess.run(
        [sys.executable, str(CHECKPOINT), "--prepare", target],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )
    combined = (result.stderr or result.stdout or "").strip()
    tail = combined.splitlines()[-1] if combined else ""
    ok = result.returncode == 0
    runner.check(f"checkpoint --prepare {target} exit code 0", ok, tail)
    if not ok:
        print(result.stdout)
        print(result.stderr)
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Modul 01 live verifier")
    parser.add_argument("--mode", choices=["solution", "workspace"], default="solution")
    args = parser.parse_args(argv)

    load_infra_env()
    runner = CheckRunner(f"Modul 01 verification (mode={args.mode})")

    check_metadata(runner)
    pipeline_path = check_artifacts(runner, args.mode)

    if pipeline_path is not None:
        if not run_checkpoint(runner, "m01"):
            return runner.finish()
        if not apply_ddl(runner):
            return runner.finish()
        check_schema(runner)

        relative_pipeline = (
            SOLUTION_PIPELINE if args.mode == "solution" else WORKSPACE_PIPELINE
        )
        if run_pipeline(runner, relative_pipeline, "pipeline run 1"):
            check_profile_values(runner, "run 1")
            # Idempotency: a second run must still leave exactly two rows.
            if run_pipeline(runner, relative_pipeline, "pipeline run 2"):
                check_profile_values(runner, "run 2")

        check_superset(runner)

        if args.mode == "solution":
            if run_checkpoint(runner, "m02"):
                rows = fetch_one_dw("SELECT COUNT(*) FROM meta.source_profile_snapshot")
                runner.check_equal(
                    "checkpoint m02 leaves the M01 snapshot populated",
                    int(rows[0]) if rows else 0,
                    2,
                )

    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(main())
