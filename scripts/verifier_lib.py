"""Shared helpers for the NovaRetail Enterprise DW course.

The library is intentionally small and dependency-light:

* PostgreSQL access through ``psycopg`` (host ports 5433 / 5434).
* Docker Compose / Apache Hop CLI execution through ``subprocess``.
* A tiny ``CheckRunner`` that prints deterministic ``[PASS]`` / ``[FAIL]``
  lines and returns the correct process exit code.

Every ``modules/mXX_*/verify.py`` script is expected to use this library so
that live verification is consistent across Phase 01–12.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
INFRA_DIR = ROOT / "infra"
COMPOSE_FILE = INFRA_DIR / "docker-compose.yml"
HOP_PROJECT = ROOT / "hop" / "project"
LANDING_DIR = ROOT / "data" / "landing"


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
def load_env_file(path: Path | None = None) -> dict[str, str]:
    """Read a simple KEY=VALUE .env file without external dependencies."""
    path = path or (INFRA_DIR / ".env")
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


ENV = load_env_file()


def get_env(name: str, default: str | None = None) -> str | None:
    """Host environment wins over the infra/.env file."""
    return os.environ.get(name, ENV.get(name, default))


def _db_config(prefix: str) -> dict[str, Any]:
    if prefix == "OLTP":
        default_port, default_db, default_user, default_pass = (
            "5433",
            "novaretail_oltp",
            "oltp_user",
            "oltp_pass",
        )
    else:
        default_port, default_db, default_user, default_pass = (
            "5434",
            "novaretail_dw",
            "dw_user",
            "dw_pass",
        )

    # When the scripts themselves run inside the Docker network the hostname
    # is overridden with pg-oltp / pg-dw; on the Windows host localhost is used.
    host = os.environ.get(f"{prefix}_HOST")
    if host in (None, "", "pg-oltp", "pg-dw"):
        host = os.environ.get(f"{prefix}_HOST_LOCAL", "localhost")

    return {
        "host": host,
        "port": int(get_env(f"{prefix}_PORT", default_port)),
        "dbname": get_env(f"{prefix}_DB", default_db),
        "user": get_env(f"{prefix}_USER", default_user),
        "password": get_env(f"{prefix}_PASSWORD", default_pass),
        "connect_timeout": 10,
    }


def connect_oltp():
    import psycopg

    return psycopg.connect(**_db_config("OLTP"))


def connect_dw():
    import psycopg

    return psycopg.connect(**_db_config("DW"))


def _query(prefix: str, sql: str, params: Sequence[Any] | None = None):
    import psycopg

    with psycopg.connect(**_db_config(prefix)) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()


def fetch_all_dw(sql: str, params: Sequence[Any] | None = None):
    return _query("DW", sql, params)


def fetch_one_dw(sql: str, params: Sequence[Any] | None = None):
    rows = fetch_all_dw(sql, params)
    return rows[0] if rows else None


def fetch_scalar_dw(sql: str, params: Sequence[Any] | None = None):
    row = fetch_one_dw(sql, params)
    return row[0] if row else None


def fetch_all_oltp(sql: str, params: Sequence[Any] | None = None):
    return _query("OLTP", sql, params)


def fetch_one_oltp(sql: str, params: Sequence[Any] | None = None):
    rows = fetch_all_oltp(sql, params)
    return rows[0] if rows else None


def fetch_scalar_oltp(sql: str, params: Sequence[Any] | None = None):
    row = fetch_one_oltp(sql, params)
    return row[0] if row else None


def run_sql_dw(sql: str, params: Sequence[Any] | None = None) -> int:
    """Execute a statement in the DW and return the affected row count."""
    import psycopg

    with psycopg.connect(**_db_config("DW")) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.rowcount


def run_sql_oltp(sql: str, params: Sequence[Any] | None = None) -> int:
    import psycopg

    with psycopg.connect(**_db_config("OLTP")) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.rowcount


# ---------------------------------------------------------------------------
# Docker Compose / Hop CLI
# ---------------------------------------------------------------------------
def compose_command(args: Iterable[str]) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE_FILE), *args]


def run_compose(
    args: Iterable[str],
    *,
    check: bool = False,
    timeout: int | None = None,
    capture_output: bool = True,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        compose_command(args),
        cwd=str(ROOT),
        check=check,
        timeout=timeout,
        capture_output=capture_output,
        text=True,
    )


def run_hop_file(
    relative_project_path: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: int = 900,
) -> subprocess.CompletedProcess:
    """Run a pipeline/workflow from ``hop/project`` through the hop-cli service."""
    project_path = "/files/project/" + relative_project_path.replace("\\", "/").lstrip("/")
    args = [
        "run",
        "--rm",
        "-T",
        "hop-cli",
        "hop-run.sh",
        "-j",
        "novaretail",
        "-e",
        "dev",
        "-r",
        "local",
        "-f",
        project_path,
    ]
    if params:
        args.extend(["-p", ",".join(f"{key}={value}" for key, value in params.items())])
    return run_compose(args, timeout=timeout)


def wait_for_http(url: str, timeout: int = 180, interval: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                if 200 <= response.status < 400:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(interval)
    return False


def http_status(url: str, timeout: int = 10) -> int | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


# ---------------------------------------------------------------------------
# Structured checks
# ---------------------------------------------------------------------------
class CheckRunner:
    """Print ``[PASS]`` / ``[FAIL]`` lines and expose a CI-friendly exit code."""

    def __init__(self, title: str):
        self.title = title
        self.passed = 0
        self.failed = 0
        self.failures: list[str] = []
        print("=" * 78)
        print(title)
        print("=" * 78)

    def check(self, name: str, condition: Any, detail: str = "") -> bool:
        ok = bool(condition)
        if ok:
            self.passed += 1
            suffix = f" — {detail}" if detail else ""
            print(f"[PASS] {name}{suffix}")
        else:
            self.failed += 1
            self.failures.append(name)
            suffix = f" — {detail}" if detail else ""
            print(f"[FAIL] {name}{suffix}")
        return ok

    def check_equal(self, name: str, actual: Any, expected: Any) -> bool:
        return self.check(name, actual == expected, f"expected={expected!r} actual={actual!r}")

    def check_ge(self, name: str, actual: Any, minimum: Any) -> bool:
        return self.check(name, actual is not None and actual >= minimum, f"minimum={minimum!r} actual={actual!r}")

    def check_table(self, name: str, schema: str, table: str, minimum_rows: int = 1) -> bool:
        try:
            exists = fetch_scalar_dw(
                "SELECT to_regclass(%s) IS NOT NULL", (f"{schema}.{table}",)
            )
            if not exists:
                return self.check(name, False, f"{schema}.{table} does not exist")
            count = fetch_scalar_dw(f"SELECT COUNT(*) FROM {schema}.{table}")
            return self.check(name, count >= minimum_rows, f"{schema}.{table} rows={count}")
        except Exception as exc:  # noqa: BLE001 - verifier must report, not crash
            return self.check(name, False, str(exc))

    def summary(self) -> int:
        total = self.passed + self.failed
        print("-" * 78)
        print(f"SUMMARY: {self.passed}/{total} checks passed, {self.failed} failed")
        if self.failed:
            print("FAILED CHECKS:")
            for failure in self.failures:
                print(f"  - {failure}")
            print("RESULT: FAIL")
            return 1
        print("RESULT: PASS")
        return 0

    def exit(self) -> None:
        raise SystemExit(self.summary())


def module_dir(name: str) -> Path:
    return ROOT / "modules" / name


def module_verify(name: str, mode: str = "solution") -> int:
    verify = module_dir(name) / "verify.py"
    if not verify.exists():
        print(f"[SKIP] {verify} not found")
        return 1
    result = subprocess.run(
        [sys.executable, str(verify), "--mode", mode],
        cwd=str(ROOT),
    )
    return result.returncode
