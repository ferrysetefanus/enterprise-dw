"""Shared verifier helpers for all NovaRetail course modules.

The module verifiers use this library to:
  * run SQL against pg-oltp / pg-dw through psycopg (host ports 5433 / 5434),
  * invoke Apache Hop files through the hop-cli Compose service,
  * print a deterministic [PASS] / [FAIL] checklist and return exit code 0/1.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = ROOT / "infra" / "docker-compose.yml"
INFRA_ENV = ROOT / "infra" / ".env"


def load_infra_env(path: Path = INFRA_ENV) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_infra_env()


def _psycopg():
    try:
        import psycopg  # type: ignore
    except ImportError as exc:  # pragma: no cover - user guidance
        raise RuntimeError(
            "psycopg is required. Run: python -m pip install -r scripts/requirements.txt"
        ) from exc
    return psycopg


def _connect(kind: str):
    prefix = "DW" if kind == "dw" else "OLTP"
    return _psycopg().connect(
        host=os.environ.get(f"{prefix}_DB_HOST", "localhost"),
        port=int(os.environ.get(f"{prefix}_PORT_HOST", "5434" if kind == "dw" else "5433")),
        dbname=os.environ.get(f"{prefix}_DB", "novaretail_dw" if kind == "dw" else "novaretail_oltp"),
        user=os.environ.get(f"{prefix}_USER", "dw_user" if kind == "dw" else "oltp_user"),
        password=os.environ.get(
            f"{prefix}_PASSWORD", "dw_pass" if kind == "dw" else "oltp_pass"
        ),
        connect_timeout=10,
    )


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------
def run_sql_dw(sql: str, params: Sequence[Any] | None = None) -> int:
    with _connect("dw") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount


def fetch_one_dw(sql: str, params: Sequence[Any] | None = None) -> tuple | None:
    with _connect("dw") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def fetch_all_dw(sql: str, params: Sequence[Any] | None = None) -> list[tuple]:
    with _connect("dw") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def run_sql_oltp(sql: str, params: Sequence[Any] | None = None) -> int:
    with _connect("oltp") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount


def fetch_one_oltp(sql: str, params: Sequence[Any] | None = None) -> tuple | None:
    with _connect("oltp") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def fetch_all_oltp(sql: str, params: Sequence[Any] | None = None) -> list[tuple]:
    with _connect("oltp") as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def table_count(conn_kind: str, table: str) -> int:
    fetcher = fetch_one_dw if conn_kind == "dw" else fetch_one_oltp
    row = fetcher(f"SELECT COUNT(*) FROM {table}")
    return int(row[0]) if row else 0


# ---------------------------------------------------------------------------
# Docker / HTTP / Hop helpers
# ---------------------------------------------------------------------------
def compose_command(*args: str) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE_FILE), *args]


def run_compose(
    *args: str,
    timeout: int = 600,
    check: bool = False,
    capture: bool = True,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        compose_command(*args),
        cwd=ROOT,
        capture_output=capture,
        text=True,
        timeout=timeout,
        check=check,
    )


def run_hop_file(
    relative_project_path: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: int = 900,
    project: str = "novaretail",
    environment: str = "dev",
    run_config: str = "local",
) -> subprocess.CompletedProcess:
    """Run a .hpl/.hwf from hop/project using the hop-cli Compose service."""
    path = relative_project_path
    if path.startswith("/files/project/"):
        path = path[len("/files/project/"):]
    command = [
        "run",
        "--rm",
        "-T",
        "hop-cli",
        "hop-run.sh",
        "-j",
        project,
        "-e",
        environment,
        "-r",
        run_config,
        "-f",
        f"/files/project/{path.lstrip('/')}",
    ]
    for key, value in (params or {}).items():
        command.extend(["-p", f"{key}={value}"])
    return run_compose(*command, timeout=timeout)


def service_states() -> dict[str, dict[str, str]]:
    """Return {service: {"state": ..., "health": ...}} from Compose."""
    result = run_compose("ps", "-a", "--format", "json", timeout=60)
    if result.returncode != 0:
        return {}
    raw = (result.stdout or "").strip()
    if not raw:
        return {}
    objects: list[dict[str, Any]] = []
    try:
        parsed = json.loads(raw)
        objects = parsed if isinstance(parsed, list) else [parsed]
    except json.JSONDecodeError:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                objects.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    states: dict[str, dict[str, str]] = {}
    for obj in objects:
        service = obj.get("Service") or obj.get("service") or ""
        states[service] = {
            "state": str(obj.get("State") or obj.get("state") or ""),
            "health": str(obj.get("Health") or obj.get("health") or ""),
        }
    return states


def http_status(url: str, timeout: int = 10) -> int | None:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def wait_http(url: str, expected: int = 200, timeout: int = 90) -> int | None:
    deadline = time.time() + timeout
    last_status = None
    while time.time() < deadline:
        last_status = http_status(url)
        if last_status == expected:
            return last_status
        time.sleep(2)
    return last_status


# ---------------------------------------------------------------------------
# Structured checklist
# ---------------------------------------------------------------------------
class CheckRunner:
    def __init__(self, title: str):
        self.title = title
        self.total = 0
        self.failed = 0
        self.results: list[tuple[bool, str]] = []

    def check(self, name: str, condition: bool, detail: str = "") -> bool:
        self.total += 1
        ok = bool(condition)
        if not ok:
            self.failed += 1
        suffix = f" ({detail})" if detail else ""
        print(f"[{'PASS' if ok else 'FAIL'}] {name}{suffix}")
        self.results.append((ok, name))
        return ok

    def check_equal(self, name: str, actual: Any, expected: Any, detail: str = "") -> bool:
        extra = f"expected={expected!r}, actual={actual!r}"
        if detail:
            extra = f"{detail}; {extra}"
        return self.check(name, actual == expected, extra)

    def check_ge(self, name: str, actual: Any, minimum: Any, detail: str = "") -> bool:
        extra = f"expected>={minimum!r}, actual={actual!r}"
        if detail:
            extra = f"{detail}; {extra}"
        return self.check(name, actual >= minimum, extra)

    def info(self, message: str) -> None:
        print(f"[INFO] {message}")

    def finish(self) -> int:
        passed = self.total - self.failed
        print("-" * 78)
        print(f"{self.title}: {passed}/{self.total} checks passed, {self.failed} failed")
        if self.failed:
            print("Result: FAILED")
            return 1
        print("Result: ALL CHECKS PASSED")
        return 0
