#!/usr/bin/env python3
"""Regression harness for all available module verifiers.

* If ``modules/mXX_*/verify.py`` files exist, each is executed with
  ``--mode solution`` and the aggregate exit code is returned.
* On the Phase 00 baseline (no module verifiers yet) the harness runs a
  platform smoke test: containers, HTTP endpoints, OLTP row counts and
  landing files.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import verifier_lib as vlib  # noqa: E402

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
    ("day2", "crm_customers_day2.csv"),
    ("day3", "crm_customers_day3.csv"),
    ("day3b", "crm_customers_day3b.csv"),
]


def smoke_test() -> int:
    runner = vlib.CheckRunner("Phase 00 platform smoke test")

    services = vlib.run_compose(["ps", "--services", "--filter", "status=running"])
    running = set((services.stdout or "").split())
    for service in ("pg-oltp", "pg-dw", "hop-web", "superset"):
        runner.check(f"Service {service} is running", service in running)

    runner.check(
        "Hop Web responds on http://localhost:8080/ui",
        vlib.wait_for_http("http://localhost:8080/ui", timeout=120),
    )
    runner.check(
        "Superset responds on http://localhost:8088/health",
        vlib.wait_for_http("http://localhost:8088/health", timeout=180),
    )

    for table in OLTP_TABLES:
        try:
            count = vlib.fetch_scalar_oltp(f"SELECT COUNT(*) FROM {table}")
            runner.check(f"OLTP {table} populated", count and count > 0, f"rows={count}")
        except Exception as exc:  # noqa: BLE001
            runner.check(f"OLTP {table} populated", False, str(exc))

    for batch, filename in LANDING_FILES:
        path = vlib.LANDING_DIR / batch / filename
        runner.check(
            f"Landing {batch}/{filename} exists",
            path.exists() and path.stat().st_size > 0,
        )
    return runner.summary()


def module_verifiers() -> list[Path]:
    return sorted((ROOT / "modules").glob("m*/verify.py"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run all NovaRetail module verifiers")
    parser.add_argument(
        "--smoke-only",
        action="store_true",
        help="Only run the Phase 00 platform smoke test.",
    )
    args = parser.parse_args(argv)

    verifiers = module_verifiers()
    if args.smoke_only or not verifiers:
        if not verifiers:
            print("[run_all_tests] no module verifiers found; running Phase 00 smoke test.")
        return smoke_test()

    failures = 0
    for verify in verifiers:
        print("=" * 78)
        print(f"RUNNING {verify.relative_to(ROOT)}")
        print("=" * 78)
        completed = subprocess.run(
            [sys.executable, str(verify), "--mode", "solution"],
            cwd=str(ROOT),
        )
        if completed.returncode != 0:
            failures += 1

    print("=" * 78)
    print(f"RESULT: {len(verifiers) - failures}/{len(verifiers)} module verifiers passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
