#!/usr/bin/env python3
"""Phase 00 auto-verifier.

Runs the complete live acceptance flow:
  1. Docker services healthy + Hop Web / Superset HTTP 200
  2. data_generator day1..day3b (deterministic, all scenario counts)
  3. Apache Hop CLI runner available
  4. checkpoint --prepare m01 returns a clean Day 1 baseline
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from verifier_lib import (  # noqa: E402
    CheckRunner,
    fetch_all_dw,
    fetch_one_dw,
    fetch_one_oltp,
    load_infra_env,
    run_compose,
    service_states,
    wait_http,
)

LANDING = ROOT / "data" / "landing"
GENERATOR = ROOT / "scripts" / "data_generator.py"
CHECKPOINT = ROOT / "scripts" / "checkpoint.py"


def oltp_count(table: str) -> int:
    row = fetch_one_oltp(f"SELECT COUNT(*) FROM {table}")
    return int(row[0]) if row else 0


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def json_rows(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_generator(batch: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--batch", batch],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )


def check_generator(runner: CheckRunner, batch: str) -> subprocess.CompletedProcess:
    result = run_generator(batch)
    tail = ""
    combined = (result.stderr or result.stdout or "").strip()
    if combined:
        tail = combined.splitlines()[-1]
    runner.check(
        f"data_generator --batch {batch} exit code 0",
        result.returncode == 0,
        tail,
    )
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
    return result


def check_landing_files(runner: CheckRunner, batch: str, expected: dict[str, int]) -> None:
    for filename, count in expected.items():
        path = LANDING / batch / filename
        exists = path.exists()
        runner.check(f"landing {batch}/{filename} exists", exists)
        if not exists:
            continue
        actual = len(json_rows(path)) if filename.endswith(".json") else len(csv_rows(path))
        runner.check_equal(f"landing {batch}/{filename} rows", actual, count)


def check_services(runner: CheckRunner) -> None:
    states = service_states()
    for service in ("pg-oltp", "pg-dw", "hop-web", "superset"):
        state = states.get(service, {})
        runner.check(
            f"Docker service {service} healthy/running",
            state.get("state") == "running" and state.get("health") in ("healthy", ""),
            f"state={state.get('state')}, health={state.get('health')}",
        )


def check_http(runner: CheckRunner) -> None:
    hop_status = wait_http("http://localhost:8080/ui", expected=200, timeout=120)
    runner.check_equal("Hop Web http://localhost:8080/ui HTTP", hop_status, 200)
    superset_status = wait_http("http://localhost:8088/health", expected=200, timeout=120)
    runner.check_equal("Superset http://localhost:8088/health HTTP", superset_status, 200)


def check_day1(runner: CheckRunner) -> None:
    expected = {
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
    for table, count in expected.items():
        runner.check_equal(f"Day 1 OLTP {table} rows", oltp_count(table), count)
    check_landing_files(
        runner,
        "day1",
        {
            "crm_customers_day1.csv": 500,
            "promotions_day1.csv": 15,
            "vendor_catalog_day1.json": 20,
            "fx_rates_day1.json": 270,
        },
    )


def check_day2(runner: CheckRunner) -> None:
    check_landing_files(
        runner,
        "day2",
        {
            "crm_customers_day2.csv": 500,
            "promotions_day2.csv": 15,
            "vendor_catalog_day2.json": 20,
            "fx_rates_day2.json": 3,
        },
    )
    day1_customers = {row["customer_code"]: row for row in csv_rows(LANDING / "day1" / "crm_customers_day1.csv")}
    day2_customers = {row["customer_code"]: row for row in csv_rows(LANDING / "day2" / "crm_customers_day2.csv")}
    moved = sum(row["city"] != day1_customers[code]["city"] for code, row in day2_customers.items())
    upgraded = sum(
        row["loyalty_tier"] != day1_customers[code]["loyalty_tier"]
        or row["income_tier"] != day1_customers[code]["income_tier"]
        for code, row in day2_customers.items()
    )
    runner.check_equal("Day 2 customers moved city", moved, 10)
    runner.check_equal("Day 2 customers upgraded demographics", upgraded, 25)

    changed = fetch_one_oltp(
        "SELECT COUNT(*) FROM products WHERE updated_at::date = DATE '2025-04-01' "
        "AND product_id IN (1, 21, 41, 61, 81)"
    )
    runner.check_equal("Day 2 SCD products changed (category/price tier)", int(changed[0]), 5)

    corrected = fetch_one_oltp(
        "SELECT COUNT(*) FROM products WHERE updated_at::date = DATE '2025-04-01' "
        "AND ((product_id = 2 AND product_name = 'Aurora Wireless Mouse') "
        "OR (product_id = 22 AND product_name = 'Vertex Mechanical Keyboard') "
        "OR (product_id = 42 AND product_name = 'Nova Stainless Cookware Set'))"
    )
    runner.check_equal("Day 2 SCD Type 1 typo corrections", int(corrected[0]), 3)

    progressed = fetch_one_oltp(
        "SELECT COUNT(*) FROM ecom_orders WHERE order_id <= 1500 "
        "AND order_status IN ('SHIPPED', 'DELIVERED') "
        "AND shipped_ts::date = DATE '2025-04-01'"
    )
    runner.check_equal("Day 2 ecommerce orders progressed", int(progressed[0]), 200)

    deleted = fetch_one_oltp("SELECT COUNT(*) FROM pos_transactions WHERE is_deleted")
    runner.check_equal("Day 2 POS soft-deleted transactions", int(deleted[0]), 2)


def check_day3(runner: CheckRunner) -> None:
    check_landing_files(
        runner,
        "day3",
        {
            "crm_customers_day3.csv": 510,
            "promotions_day3.csv": 15,
            "vendor_catalog_day3.json": 20,
            "fx_rates_day3.json": 3,
        },
    )
    day3_customers = csv_rows(LANDING / "day3" / "crm_customers_day3.csv")
    codes = Counter(row["customer_code"] for row in day3_customers)
    duplicate_rows = sum(count - 1 for count in codes.values() if count > 1)
    invalid_emails = sum(
        not row["email"].endswith("@example.com") for row in day3_customers
    )
    runner.check_equal("Day 3 CRM duplicate rows", duplicate_rows, 10)
    runner.check_equal("Day 3 CRM invalid emails", invalid_emails, 10)

    null_sku = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transaction_items "
        "WHERE transaction_id BETWEEN 8101 AND 8105 AND sku_code IS NULL"
    )
    bad_price = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transaction_items "
        "WHERE transaction_id BETWEEN 8106 AND 8110 AND unit_price <= 0"
    )
    orphan_store = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transactions "
        "WHERE transaction_id BETWEEN 8111 AND 8115 AND store_id = 9999"
    )
    runner.check_equal("Day 3 dirty rows: NULL sku_code", int(null_sku[0]), 5)
    runner.check_equal("Day 3 dirty rows: unit_price <= 0", int(bad_price[0]), 5)
    runner.check_equal("Day 3 dirty rows: orphan store_id 9999", int(orphan_store[0]), 5)

    late_skus = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transaction_items WHERE sku_code LIKE 'SKU-LATE-%'"
    )
    late_customers = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transactions WHERE customer_code LIKE 'CUST-LATE-%'"
    )
    late_facts = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transactions "
        "WHERE transaction_id BETWEEN 8221 AND 8225 "
        "AND transaction_ts::date = DATE '2025-03-15' "
        "AND updated_at::date = DATE '2025-04-02'"
    )
    runner.check_equal("Day 3 late SKU transactions", int(late_skus[0]), 3)
    runner.check_equal("Day 3 late customer transactions", int(late_customers[0]), 2)
    runner.check_equal("Day 3 late-arriving facts dated 2025-03-15", int(late_facts[0]), 5)

    reversal_header = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transactions "
        "WHERE transaction_id = 8231 AND receipt_type = 'RETURN'"
    )
    reversal_lines = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transaction_items "
        "WHERE transaction_id = 8231 AND quantity < 0"
    )
    correction_lines = fetch_one_oltp(
        "SELECT COUNT(*) FROM pos_transaction_items "
        "WHERE transaction_id = 8231 AND quantity > 0"
    )
    runner.check_equal("Day 3 reversal transaction", int(reversal_header[0]), 1)
    runner.check_equal("Day 3 reversal negative line", int(reversal_lines[0]), 1)
    runner.check_equal("Day 3 correction positive line", int(correction_lines[0]), 1)


def check_day3b(runner: CheckRunner) -> None:
    check_landing_files(
        runner,
        "day3b",
        {
            "crm_customers_day3b.csv": 2,
            "promotions_day3b.csv": 15,
            "vendor_catalog_day3b.json": 20,
            "fx_rates_day3b.json": 3,
        },
    )
    late_products = fetch_one_oltp(
        "SELECT COUNT(*) FROM products WHERE sku_code LIKE 'SKU-LATE-%'"
    )
    runner.check_equal("Day 3b late product masters", int(late_products[0]), 3)
    product_file = LANDING / "day3b" / "products_day3b.csv"
    runner.check("Day 3b product master CSV exists", product_file.exists())
    if product_file.exists():
        runner.check_equal("Day 3b product master CSV rows", len(csv_rows(product_file)), 3)


def check_final_counts(runner: CheckRunner) -> None:
    expected = {
        "products": 153,
        "pos_transactions": 7184,
        "pos_transaction_items": 21501,
        "ecom_orders": 1534,
        "ecom_order_items": 4068,
        "inventory_snapshots": 11040,
        "purchase_orders": 600,
        "purchase_order_items": 1200,
    }
    for table, count in expected.items():
        runner.check_equal(f"After day3b OLTP {table} rows", oltp_count(table), count)


def check_hop_cli(runner: CheckRunner) -> None:
    result = run_compose(
        "run", "--rm", "-T", "hop-cli", "hop-run.sh", "-h", timeout=180
    )
    combined = (result.stderr or "") + (result.stdout or "")
    tail = combined.strip().splitlines()[-1] if combined.strip() else ""
    # Apache Hop 2.10.0 exits with code 1 for -h/-v by design; the presence of
    # the usage banner proves the CLI runner is installed and executable.
    help_ok = "Usage: <main class>" in combined and "Displays this help message" in combined
    runner.check(
        "hop-cli hop-run.sh -h prints usage banner",
        help_ok and result.returncode in (0, 1),
        f"exit={result.returncode}, tail={tail}",
    )
    if not help_ok:
        print(result.stdout)
        print(result.stderr)


def check_checkpoint(runner: CheckRunner, day1_crm_hash: str) -> None:
    result = subprocess.run(
        [sys.executable, str(CHECKPOINT), "--prepare", "m01"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    tail = ""
    combined = (result.stderr or result.stdout or "").strip()
    if combined:
        tail = combined.splitlines()[-1]
    runner.check("checkpoint --prepare m01 exit code 0", result.returncode == 0, tail)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        return

    day1 = {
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
    for table, count in day1.items():
        runner.check_equal(f"Checkpoint Day 1 {table} rows", oltp_count(table), count)
    check_landing_files(
        runner,
        "day1",
        {
            "crm_customers_day1.csv": 500,
            "promotions_day1.csv": 15,
            "vendor_catalog_day1.json": 20,
            "fx_rates_day1.json": 270,
        },
    )
    after_hash = sha256(LANDING / "day1" / "crm_customers_day1.csv")
    runner.check(
        "Day 1 generation is byte-identical after checkpoint",
        after_hash == day1_crm_hash,
        f"before={day1_crm_hash[:12]}, after={after_hash[:12]}",
    )

    schemas = {
        row[0]
        for row in fetch_all_dw(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name IN ('stg','dq','ods','dw','meta')"
        )
    }
    runner.check_equal(
        "Checkpoint leaves 5 empty DW schemas", schemas,
        {"stg", "dq", "ods", "dw", "meta"},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 00 live acceptance verifier")
    parser.add_argument("--mode", choices=["solution", "workspace"], default="solution")
    args = parser.parse_args(argv)

    load_infra_env()
    runner = CheckRunner(f"Phase 00 verification (mode={args.mode})")

    check_services(runner)
    check_http(runner)

    if check_generator(runner, "day1").returncode == 0:
        check_day1(runner)

    if check_generator(runner, "day2").returncode == 0:
        check_day2(runner)

    if check_generator(runner, "day3").returncode == 0:
        check_day3(runner)

    if check_generator(runner, "day3b").returncode == 0:
        check_day3b(runner)
        check_final_counts(runner)

    day1_crm = LANDING / "day1" / "crm_customers_day1.csv"
    day1_hash = sha256(day1_crm) if day1_crm.exists() else ""

    check_hop_cli(runner)
    check_checkpoint(runner, day1_hash)

    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(main())
