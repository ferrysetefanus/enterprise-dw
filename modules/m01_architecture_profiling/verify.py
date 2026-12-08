#!/usr/bin/env python3
"""Auto-verifier for Phase 01 (Module 01) — Architecture, Bus Matrix & Profiling.

The verifier is independent of the build order: in ``--mode solution`` it
applies the module DDL, executes the reference Hop workflow twice to prove
idempotency, and then checks the metadata, XML standards, exact OLTP profile
numbers and the Superset connection to ``pg-dw``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import verifier_lib as vlib  # noqa: E402

MODULE_DIR = ROOT / "modules" / "m01_architecture_profiling"
SQL_DIR = MODULE_DIR / "sql"
SOLUTION_PIPELINE = vlib.HOP_PROJECT / "solution" / "m01" / "pl_m01_source_profile.hpl"
SOLUTION_WORKFLOW = vlib.HOP_PROJECT / "solution" / "m01" / "wf_m01_source_profile.hwf"
WORKSPACE_PIPELINE = vlib.HOP_PROJECT / "workspace" / "m01" / "pl_m01_source_profile.hpl"

REQUIRED_TRANSFORMS = {"TableInput", "GroupBy", "Constant", "SelectValues", "TableOutput"}
REQUIRED_COLUMNS = {
    "profile_id",
    "source_name",
    "row_count",
    "null_key_count",
    "min_metric_val",
    "max_metric_val",
    "profiled_at",
}
PROFILE_SOURCES = ("products", "pos_transaction_items")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def compose_exec(service: str, command: Sequence[str], stdin: str | None = None):
    return subprocess.run(
        vlib.compose_command(["exec", "-T", service, *command]),
        cwd=str(vlib.ROOT),
        input=stdin,
        capture_output=True,
        text=True,
        timeout=600,
    )


def apply_ddl(runner: vlib.CheckRunner) -> None:
    ddl = SQL_DIR / "01_create_profile_table.sql"
    runner.check("SQL 01_create_profile_table.sql exists", ddl.exists(), str(ddl))
    if not ddl.exists():
        return
    result = compose_exec(
        "pg-dw",
        [
            "psql",
            "-U",
            vlib.get_env("DW_USER", "dw_user"),
            "-d",
            vlib.get_env("DW_DB", "novaretail_dw"),
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            "-",
        ],
        stdin=ddl.read_text(encoding="utf-8"),
    )
    runner.check(
        "DDL 01_create_profile_table.sql applies (live)",
        result.returncode == 0,
        (result.stderr or result.stdout or "").strip()[-300:],
    )


def check_sql_artifacts(runner: vlib.CheckRunner) -> None:
    queries = SQL_DIR / "02_oltp_profiling_queries.sql"
    runner.check("SQL 02_oltp_profiling_queries.sql exists", queries.exists(), str(queries))
    if queries.exists():
        text = queries.read_text(encoding="utf-8").lower()
        for token in ("null", "count(*)", "left join", "min(", "max("):
            runner.check(f"Profiling SQL covers {token!r}", token in text)


def check_hop_metadata(runner: vlib.CheckRunner) -> None:
    rdbms_dir = vlib.HOP_PROJECT / "metadata" / "rdbms"
    for name, db_var, host_var in (
        ("oltp_db", "${OLTP_DB}", "${OLTP_HOST}"),
        ("dw_db", "${DW_DB}", "${DW_HOST}"),
    ):
        path = rdbms_dir / f"{name}.json"
        exists = path.exists()
        runner.check(f"Hop metadata {name}.json exists", exists, str(path))
        if not exists:
            continue
        try:
            payload: Any = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            runner.check(f"Hop metadata {name}.json is valid JSON", False, str(exc))
            continue
        runner.check(f"Hop metadata {name}.json is valid JSON", True)
        runner.check_equal(f"Hop metadata {name} object name", payload.get("name"), name)
        rdbms = payload.get("rdbms") or {}
        connection = rdbms.get("PostgreSQL") or {}
        runner.check_equal(
            f"Hop metadata {name} pluginId", connection.get("pluginId"), "PostgreSQL"
        )
        runner.check(
            f"Hop metadata {name} database variable",
            connection.get("databaseName") == db_var,
            f"actual={connection.get('databaseName')!r}",
        )
        runner.check(
            f"Hop metadata {name} host variable",
            connection.get("hostname") == host_var,
            f"actual={connection.get('hostname')!r}",
        )

    local = (
        vlib.HOP_PROJECT / "metadata" / "pipeline-run-configuration" / "local.json"
    )
    exists = local.exists()
    runner.check("Hop run configuration local.json exists", exists, str(local))
    if exists:
        try:
            payload = json.loads(local.read_text(encoding="utf-8"))
            runner.check("Hop run configuration local.json is valid JSON", True)
            runner.check_equal("Hop run configuration name", payload.get("name"), "local")
            runner.check(
                "Hop run configuration is Local engine",
                "Local" in (payload.get("engineRunConfiguration") or {}),
            )
        except json.JSONDecodeError as exc:
            runner.check("Hop run configuration local.json is valid JSON", False, str(exc))

    env_path = vlib.HOP_PROJECT / "env-dev.json"
    if runner.check("Hop environment env-dev.json exists", env_path.exists(), str(env_path)):
        try:
            payload = json.loads(env_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            runner.check("Hop environment env-dev.json is valid JSON", False, str(exc))
        else:
            names = {item.get("name") for item in payload.get("variables", [])}
            for variable in ("PROJECT_HOME", "LANDING_DIR", "BATCH_NAME", "OLTP_HOST", "DW_HOST"):
                runner.check(f"Environment variable {variable} is defined", variable in names)


def check_pipeline_xml(runner: vlib.CheckRunner, pipeline: Path) -> None:
    exists = pipeline.exists()
    runner.check(f"Pipeline {pipeline.name} exists", exists, str(pipeline))
    if not exists:
        return

    raw = pipeline.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        runner.check("Pipeline XML is well formed", False, str(exc))
        return
    runner.check("Pipeline XML is well formed", True)
    runner.check_equal("Pipeline root element", root.tag, "pipeline")

    info = root.find("info")
    runner.check("Pipeline info block exists", info is not None)
    if info is not None:
        runner.check_equal(
            "Pipeline name_sync_with_filename",
            info.findtext("name_sync_with_filename"),
            "Y",
        )

    transforms = root.findall("transform")
    runner.check(
        "Pipeline has fewer than 20 transforms",
        0 < len(transforms) < 20,
        f"transforms={len(transforms)}",
    )
    types = {transform.findtext("type") for transform in transforms}
    missing = REQUIRED_TRANSFORMS - types
    runner.check(
        "Pipeline uses the required native transforms",
        not missing,
        f"missing={sorted(missing)}" if missing else f"types={sorted(types)}",
    )
    runner.check(
        "Pipeline has an idempotency Delete transform",
        "Delete" in types,
        f"types={sorted(types)}",
    )
    runner.check(
        "Pipeline reads at least two sources",
        sum(1 for transform in transforms if transform.findtext("type") == "TableInput") >= 2,
    )
    connections = {
        transform.findtext("connection")
        for transform in transforms
        if transform.findtext("type") in {"TableInput", "TableOutput", "Delete"}
    }
    runner.check(
        "Pipeline uses oltp_db and dw_db metadata connections",
        {"oltp_db", "dw_db"}.issubset(connections),
        f"connections={sorted(connections)}",
    )

    notepads = root.find("notepads")
    notes = (
        "\n".join((note.findtext("note") or "") for note in notepads.findall("notepad"))
        if notepads is not None
        else ""
    )
    for marker in ("#Story", "#HowToTest", "#Author"):
        runner.check(f"Pipeline has notepad {marker}", marker in notes)

    hardcoded = [
        token
        for token in ("C:\\", "C:/", "/Users/", "/home/", "/files/project")
        if token in raw
    ]
    runner.check(
        "Pipeline has no hardcoded local paths",
        not hardcoded,
        f"found={hardcoded}" if hardcoded else "uses ${PROJECT_HOME}/${java.io.tmpdir} only",
    )

    gui_coords = [
        (int(transform.findtext("GUI/xloc")), int(transform.findtext("GUI/yloc")))
        for transform in transforms
        if transform.find("GUI") is not None
    ]
    runner.check(
        "Pipeline layout uses the 50px grid",
        all(x % 50 == 0 and y % 50 == 0 for x, y in gui_coords),
        f"coords={gui_coords}",
    )
    runner.check(
        "Pipeline layout has no overlapping transforms",
        len(gui_coords) == len(set(gui_coords)),
    )


def check_workflow_xml(runner: vlib.CheckRunner, workflow: Path) -> None:
    exists = workflow.exists()
    runner.check(f"Workflow {workflow.name} exists", exists, str(workflow))
    if not exists:
        return
    try:
        root = ET.fromstring(workflow.read_text(encoding="utf-8"))
    except ET.ParseError as exc:
        runner.check("Workflow XML is well formed", False, str(exc))
        return
    runner.check("Workflow XML is well formed", True)
    runner.check_equal("Workflow root element", root.tag, "workflow")
    actions = root.findall("actions/action")
    runner.check(
        "Workflow has fewer than 15 actions",
        0 < len(actions) < 15,
        f"actions={len(actions)}",
    )
    action_types = [action.findtext("type") for action in actions]
    runner.check("Workflow starts with a START action", action_types[0] == "SPECIAL")
    runner.check("Workflow logs parameters at startup", "WRITE_TO_LOG" in action_types)
    runner.check("Workflow runs a pipeline", "PIPELINE" in action_types)
    notepads = root.find("notepads")
    notes = (
        "\n".join((note.findtext("note") or "") for note in notepads.findall("notepad"))
        if notepads is not None
        else ""
    )
    for marker in ("#Story", "#HowToTest", "#Author"):
        runner.check(f"Workflow has notepad {marker}", marker in notes)


def expected_profile(source: str) -> tuple[int, int, Decimal | None, Decimal | None]:
    row = vlib.fetch_one_oltp(
        f"""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE sku_code IS NULL),
               MIN(unit_price),
               MAX(unit_price)
        FROM public.{source}
        """
    )
    return row  # type: ignore[return-value]


def check_profile_data(runner: vlib.CheckRunner) -> None:
    try:
        exists = vlib.fetch_scalar_dw(
            "SELECT to_regclass('meta.source_profile_snapshot') IS NOT NULL"
        )
    except Exception as exc:  # noqa: BLE001
        runner.check("Table meta.source_profile_snapshot exists", False, str(exc))
        return
    if not runner.check("Table meta.source_profile_snapshot exists", exists):
        return

    columns = {
        row[0]
        for row in vlib.fetch_all_dw(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'meta' AND table_name = 'source_profile_snapshot'
            """
        )
    }
    runner.check(
        "Table meta.source_profile_snapshot has the contracted columns",
        REQUIRED_COLUMNS.issubset(columns),
        f"missing={sorted(REQUIRED_COLUMNS - columns)}",
    )

    unique_index = vlib.fetch_scalar_dw(
        """
        SELECT COUNT(*) FROM pg_indexes
        WHERE schemaname = 'meta'
          AND tablename = 'source_profile_snapshot'
          AND strpos(upper(indexdef), 'UNIQUE') > 0
          AND strpos(lower(indexdef), 'source_name') > 0
        """
    )
    runner.check("Snapshot enforces one row per source_name", unique_index and unique_index >= 1)

    rows = vlib.fetch_all_dw(
        """
        SELECT source_name, row_count, null_key_count, min_metric_val, max_metric_val,
               profiled_at
        FROM meta.source_profile_snapshot
        ORDER BY source_name
        """
    )
    runner.check_equal("Snapshot contains exactly two profile rows", len(rows), 2)
    by_source = {row[0]: row for row in rows}
    runner.check_equal("Snapshot sources", sorted(by_source), sorted(PROFILE_SOURCES))

    for source in PROFILE_SOURCES:
        if source not in by_source:
            continue
        actual = by_source[source]
        row_count, null_count, min_val, max_val = expected_profile(source)
        runner.check_equal(
            f"{source} row_count matches OLTP", actual[1], row_count
        )
        runner.check_equal(
            f"{source} null_key_count matches OLTP", actual[2], null_count
        )
        runner.check(
            f"{source} min_metric_val matches OLTP",
            Decimal(actual[3]) == Decimal(min_val),
            f"expected={min_val} actual={actual[3]}",
        )
        runner.check(
            f"{source} max_metric_val matches OLTP",
            Decimal(actual[4]) == Decimal(max_val),
            f"expected={max_val} actual={actual[4]}",
        )
        runner.check(f"{source} profiled_at is populated", actual[5] is not None)


def check_superset(runner: vlib.CheckRunner) -> None:
    runner.check(
        "Superset is healthy on http://localhost:8088/health",
        vlib.http_status("http://localhost:8088/health") == 200,
    )
    script = (
        "from superset.app import create_app;"
        "app=create_app();"
        "ctx=app.app_context();ctx.push();"
        "from superset import db;"
        "from superset.models.core import Database;"
        "from sqlalchemy import text;"
        "d=db.session.query(Database).filter_by("
        "database_name='NovaRetail DW (PostgreSQL)').one();"
        "eng=d.get_sqla_engine();"
        "conn=eng.__enter__();"
        "print('CONN_OK', conn.execute(text('select 1')).scalar())"
    )
    try:
        result = compose_exec("superset", ["python", "-c", script])
    except subprocess.TimeoutExpired:
        runner.check("Superset can query pg-dw via the registered connection", False, "timeout")
        return
    output = (result.stdout or "") + (result.stderr or "")
    runner.check(
        "Superset can query pg-dw via the registered connection",
        result.returncode == 0 and "CONN_OK 1" in output,
        output.strip()[-300:],
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run_live_pipeline(runner: vlib.CheckRunner, mode: str) -> None:
    if mode == "solution":
        for attempt in (1, 2):
            result = vlib.run_hop_file(
                "solution/m01/wf_m01_source_profile.hwf", {"BATCH_NAME": "day1"}
            )
            runner.check(
                f"Hop workflow run #{attempt} exits 0 (idempotent)",
                result.returncode == 0,
                (result.stderr or result.stdout or "").strip()[-400:],
            )
    else:
        pipeline = WORKSPACE_PIPELINE
        if not pipeline.exists():
            runner.check("Workspace pipeline can be executed", False, str(pipeline))
            return
        relative = pipeline.relative_to(vlib.HOP_PROJECT).as_posix()
        result = vlib.run_hop_file(relative, {"BATCH_NAME": "day1"})
        runner.check(
            "Workspace pipeline exits 0",
            result.returncode == 0,
            (result.stderr or result.stdout or "").strip()[-400:],
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 01 (Module 01)")
    parser.add_argument(
        "--mode",
        choices=("solution", "workspace"),
        default="solution",
        help="Which artifact set to verify (default: solution).",
    )
    args = parser.parse_args(argv)

    pipeline = SOLUTION_PIPELINE if args.mode == "solution" else WORKSPACE_PIPELINE
    runner = vlib.CheckRunner(
        f"Phase 01 (M01) verification — mode={args.mode} — {pipeline}"
    )

    check_hop_metadata(runner)
    check_sql_artifacts(runner)
    check_pipeline_xml(runner, pipeline)
    if args.mode == "solution":
        check_workflow_xml(runner, SOLUTION_WORKFLOW)

    apply_ddl(runner)
    run_live_pipeline(runner, args.mode)
    check_profile_data(runner)
    check_superset(runner)

    return runner.summary()


if __name__ == "__main__":
    raise SystemExit(main())
