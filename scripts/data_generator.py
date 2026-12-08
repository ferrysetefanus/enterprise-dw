#!/usr/bin/env python3
"""Deterministic multi-day data simulator for the NovaRetail Enterprise DW.

The generator is the single source of truth for the course datasets. Every
batch is produced from a fixed seed (42) so that row counts, natural keys and
amounts are identical on every machine.

Batches
-------
day1     : 2025-01-01 .. 2025-03-31 initial historical load
day2     : 2025-04-01 incremental load + SCD changes + order transitions
day3     : 2025-04-02 dirty data + late-arriving dimensions/facts + reversal
day3b    : 2025-04-02 master backfill for SKU-LATE-* and CUST-LATE-*
perf_large: ~1,000,000 synthetic sales rows in stg.stg_perf_retail_sales

Usage
-----
    python scripts/data_generator.py --batch day1 --scale default
    python scripts/data_generator.py --batch day2
    python scripts/data_generator.py --batch day3
    python scripts/data_generator.py --batch day3b
    python scripts/data_generator.py --batch perf_large --scale large
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
import zlib
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import verifier_lib as vlib  # noqa: E402

SEED = 42
DAY1_START = date(2025, 1, 1)
DAY1_END = date(2025, 3, 31)
DAY2_DATE = date(2025, 4, 1)
DAY3_DATE = date(2025, 4, 2)
LATE_FACT_DATE = date(2025, 3, 15)
LANDING_DIR = vlib.LANDING_DIR

REGIONS = ["Java", "Sumatra", "Kalimantan", "Sulawesi"]
CITIES = {
    "Java": ["Jakarta", "Bandung", "Surabaya", "Semarang"],
    "Sumatra": ["Medan", "Palembang", "Padang", "Pekanbaru"],
    "Kalimantan": ["Balikpapan", "Pontianak", "Banjarmasin", "Samarinda"],
    "Sulawesi": ["Makassar", "Manado", "Palu", "Kendari"],
}

ZERO_SALE_SKUS = {"SKU-0149", "SKU-0150"}
ZERO_SALE_PROMOS = {"PRM-014", "PRM-015"}
LATE_SKUS = ["SKU-LATE-001", "SKU-LATE-002", "SKU-LATE-003"]
LATE_CUSTOMERS = ["CUST-LATE-001", "CUST-LATE-002"]

STORE_SPECS = [
    ("STR-001", "NovaRetail Jakarta Central", "POS", "Jakarta", "Java"),
    ("STR-002", "NovaRetail Bandung Merdeka", "POS", "Bandung", "Java"),
    ("STR-003", "NovaRetail Surabaya Warehouse", "Warehouse", "Surabaya", "Java"),
    ("STR-004", "NovaRetail Medan Centre", "POS", "Medan", "Sumatra"),
    ("STR-005", "NovaRetail Palembang Square", "POS", "Palembang", "Sumatra"),
    ("STR-006", "NovaRetail Padang Online Hub", "OnlineHub", "Padang", "Sumatra"),
    ("STR-007", "NovaRetail Balikpapan Plaza", "POS", "Balikpapan", "Kalimantan"),
    ("STR-008", "NovaRetail Pontianak Riverside", "POS", "Pontianak", "Kalimantan"),
    ("STR-009", "NovaRetail Banjarmasin Warehouse", "Warehouse", "Banjarmasin", "Kalimantan"),
    ("STR-010", "NovaRetail Makassar Losari", "POS", "Makassar", "Sulawesi"),
    ("STR-011", "NovaRetail Manado Boulevard", "POS", "Manado", "Sulawesi"),
    ("STR-012", "NovaRetail Palu Online Hub", "OnlineHub", "Palu", "Sulawesi"),
]

CATEGORY_ROOTS = [
    ("CAT-ELEC", "Electronics"),
    ("CAT-APRL", "Apparel"),
    ("CAT-HOME", "Home & Living"),
    ("CAT-GROC", "Grocery"),
    ("CAT-SPRT", "Sports"),
    ("CAT-BEAU", "Beauty"),
]

ADJECTIVES = [
    "Eco", "Smart", "Pro", "Ultra", "Classic", "Prime", "Max", "Flex", "Nova", "Elite",
    "Everyday", "Compact", "Premium", "Urban", "Active",
]
NOUNS = [
    "Blender", "Sneaker", "Backpack", "Headset", "Lamp", "Jacket", "Bottle", "Chair",
    "Watch", "Camera", "Speaker", "T-Shirt", "Cookware", "Yoga Mat", "Face Serum",
]
BRANDS = [
    "NovaTech", "Aurora", "Everline", "Kanso", "Velo", "Terra", "Lumio", "Pulse",
    "Northstar", "Harbor",
]

FIRST_NAMES = [
    "Adi", "Budi", "Citra", "Dewi", "Eko", "Fitri", "Gita", "Hadi", "Indah", "Joko",
    "Kartika", "Lukman", "Maya", "Nanda", "Oki", "Putri", "Rizky", "Sari", "Tono",
    "Umi", "Vina", "Wahyu", "Yanti", "Zaki", "Ayu", "Bagus", "Dimas", "Eka", "Fajar",
    "Gina", "Hendra", "Intan", "Jihan", "Krisna", "Lina", "Mega", "Nina", "Oscar",
    "Prita", "Raka", "Sinta", "Tegar", "Ujang", "Vera", "Wulan", "Yoga", "Zahra",
    "Arif", "Bella", "Cahyo",
]
LAST_NAMES = [
    "Santoso", "Wijaya", "Pratama", "Saputra", "Nugroho", "Hidayat", "Lestari",
    "Kusuma", "Ramadhan", "Setiawan", "Halim", "Siregar", "Nasution", "Simbolon",
    "Sitorus", "Pangestu", "Maulana", "Firmansyah", "Anggraini", "Purnama",
    "Utami", "Wibowo", "Susanto", "Gunawan", "Hartono", "Iskandar", "Junaidi",
    "Kurniawan", "Lubis", "Mulyadi",
]

PAYMENT_METHODS = ["Cash", "Credit Card", "Debit Card", "E-Wallet", "QRIS"]
DELIVERY_TYPES = ["In-Store", "Home Delivery", "Click & Collect"]
RECEIPT_TYPES = ["Printed", "Digital", "None"]
CHANNELS = [("POS", "Point of Sale", "Store"), ("ECOM", "E-Commerce", "Digital")]

CUSTOMER_COLUMNS = [
    "customer_code", "full_name", "email", "city", "region", "birth_year",
    "age_band", "income_tier", "loyalty_tier", "rfm_segment", "segment_groups",
    "registration_date", "updated_at",
]
PROMOTION_COLUMNS = [
    "promotion_code", "promotion_name", "promo_type", "discount_pct",
    "start_date", "end_date", "eligible_skus", "eligible_stores",
]


# ---------------------------------------------------------------------------
# Deterministic helpers
# ---------------------------------------------------------------------------
def rng(*parts: Any) -> random.Random:
    """Return a stable RNG seeded from the batch-independent parts."""
    key = "|".join(str(part) for part in parts).encode("utf-8")
    return random.Random(SEED ^ zlib.crc32(key))


def money(value: float | int | Decimal) -> Decimal:
    return Decimal(str(round(float(value), 2)))


def ts(day: date, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second)


def daterange(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def pick(r: random.Random, values: Sequence[Any]) -> Any:
    return values[r.randrange(len(values))]


def age_band_for(birth_year: int) -> str:
    age = 2025 - birth_year
    if age < 25:
        return "18-24"
    if age < 35:
        return "25-34"
    if age < 45:
        return "35-44"
    if age < 55:
        return "45-54"
    return "55+"


# ---------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------
def build_categories() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    category_id = 1
    updated = ts(DAY1_END, 23, 59, 59)
    for root_index, (root_code, root_name) in enumerate(CATEGORY_ROOTS):
        root_id = category_id
        rows.append({
            "category_id": category_id,
            "category_code": root_code,
            "category_name": root_name,
            "parent_category_id": None,
            "updated_at": updated,
        })
        category_id += 1
        for child_index in range(4):
            child_id = category_id
            child_name = f"{root_name} Sub {child_index + 1}"
            rows.append({
                "category_id": category_id,
                "category_code": f"{root_code}-{child_index + 1:02d}",
                "category_name": child_name,
                "parent_category_id": root_id,
                "updated_at": updated,
            })
            category_id += 1
            for grand_index in range(3):
                grand_id = category_id
                grand_name = f"{child_name} Group {grand_index + 1}"
                rows.append({
                    "category_id": category_id,
                    "category_code": f"{root_code}-{child_index + 1:02d}-{grand_index + 1:02d}",
                    "category_name": grand_name,
                    "parent_category_id": child_id,
                    "updated_at": updated,
                })
                category_id += 1
                if (root_index + child_index + grand_index) % 3 == 0:
                    rows.append({
                        "category_id": category_id,
                        "category_code": (
                            f"{root_code}-{child_index + 1:02d}-"
                            f"{grand_index + 1:02d}-01"
                        ),
                        "category_name": f"{grand_name} Micro 1",
                        "parent_category_id": grand_id,
                        "updated_at": updated,
                    })
                    category_id += 1
    return rows


def category_leaves(categories: Sequence[dict[str, Any]]) -> list[int]:
    parents = {c["parent_category_id"] for c in categories if c["parent_category_id"]}
    return [c["category_id"] for c in categories if c["category_id"] not in parents]


def build_stores() -> list[dict[str, Any]]:
    rows = []
    for index, (code, name, store_type, city, region) in enumerate(STORE_SPECS, start=1):
        r = rng("store", index)
        rows.append({
            "store_id": index,
            "store_code": code,
            "store_name": name,
            "store_type": store_type,
            "city": city,
            "region": region,
            "manager_name": f"{pick(r, FIRST_NAMES)} {pick(r, LAST_NAMES)}",
            "open_date": DAY1_START - timedelta(days=400 + index * 23),
            "updated_at": ts(DAY1_END, 23, 59, 59),
        })
    return rows


def build_employees(stores: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    roles = ["Store Manager", "Cashier", "Cashier", "Fulfillment Staff", "Buyer"]
    rows = []
    employee_id = 1
    for store in stores:
        for role in roles:
            r = rng("employee", employee_id)
            rows.append({
                "employee_id": employee_id,
                "employee_code": f"EMP-{employee_id:04d}",
                "full_name": f"{pick(r, FIRST_NAMES)} {pick(r, LAST_NAMES)}",
                "role_title": role,
                "store_id": store["store_id"],
                "hire_date": DAY1_START - timedelta(days=r.randint(90, 1200)),
                "is_active": True,
                "updated_at": ts(DAY1_END, 23, 59, 59),
            })
            employee_id += 1
    return rows


def build_products(categories: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    leaves = category_leaves(categories)
    rows = []
    for index in range(1, 151):
        r = rng("product", index)
        adjective = pick(r, ADJECTIVES)
        noun = pick(r, NOUNS)
        brand = pick(r, BRANDS)
        product_name = f"{brand} {adjective} {noun}"
        if 6 <= index <= 8:
            # Intentional typo corrected by the Day 2 SCD Type 1 feed.
            product_name = f"{brand} {adjective} Gadget Tehnology"
        cost = 15000 + (index * 7919 % 485000)
        margin = 1.25 + ((index * 13) % 55) / 100
        price = round(cost * margin / 100.0) * 100
        price_tier = "Budget" if price < 100000 else "Premium" if price < 300000 else "Luxury"
        rows.append({
            "product_id": index,
            "sku_code": f"SKU-{index:04d}",
            "product_name": product_name,
            "brand": brand,
            "category_id": leaves[(index - 1) % len(leaves)],
            "unit_cost": money(cost),
            "unit_price": money(price),
            "price_tier": price_tier,
            "launch_date": date(2022, 1, 1) + timedelta(days=(index * 37) % 1095),
            "is_active": True,
            "updated_at": ts(DAY1_END, 23, 59, 59),
        })
    return rows


def build_customers() -> list[dict[str, Any]]:
    rows = []
    for index in range(1, 501):
        r = rng("customer", index)
        region = REGIONS[(index - 1) % len(REGIONS)]
        city = pick(r, CITIES[region])
        first = pick(r, FIRST_NAMES)
        last = pick(r, LAST_NAMES)
        birth_year = 1955 + (index * 7) % 51
        income_tier = pick(r, ["Low", "Medium", "High"])
        loyalty_tier = pick(r, ["Bronze", "Silver", "Gold", "Platinum"])
        rfm_segment = pick(r, ["Champions", "Loyal", "Potential", "At Risk", "Hibernating"])
        groups = r.sample(
            ["VIP", "TECH_LOVER", "FAMILY", "FITNESS", "TRAVELER", "GREEN"],
            k=r.randint(1, 3),
        )
        rows.append({
            "customer_code": f"CUST-{index:04d}",
            "full_name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{index:03d}@example.com",
            "city": city,
            "region": region,
            "birth_year": birth_year,
            "age_band": age_band_for(birth_year),
            "income_tier": income_tier,
            "loyalty_tier": loyalty_tier,
            "rfm_segment": rfm_segment,
            "segment_groups": groups,
            "registration_date": date(2020, 1, 1) + timedelta(days=(index * 11) % 1500),
            "updated_at": ts(DAY1_END, 23, 59, 59),
        })
    return rows


def build_vendors() -> list[dict[str, Any]]:
    countries = ["Indonesia", "China", "Singapore", "Germany", "USA", "Japan", "Vietnam", "Malaysia"]
    rows = []
    for index in range(1, 21):
        r = rng("vendor", index)
        rows.append({
            "vendor_code": f"VND-{index:03d}",
            "vendor_name": f"{pick(r, ['Global', 'Prime', 'Nusantara', 'Pacific', 'Summit'])} "
                           f"{pick(r, ['Supply', 'Trading', 'Industries', 'Logistics', 'Sourcing'])} {index}",
            "country": pick(r, countries),
            "payment_terms_days": pick(r, [30, 45, 60, 90]),
            "preferred_currency": pick(r, ["IDR", "USD", "EUR"]),
            "rating_tier": pick(r, ["A", "B", "C"]),
            "updated_at": ts(DAY1_END, 23, 59, 59),
        })
    return rows


def build_promotions(products: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    sale_skus = [p["sku_code"] for p in products if p["sku_code"] not in ZERO_SALE_SKUS]
    all_stores = [s["store_code"] for s in build_stores()]
    rows = []
    for index in range(1, 16):
        r = rng("promotion", index)
        start = DAY1_START + timedelta(days=(index * 7) % 60)
        end = start + timedelta(days=30 + (index * 3) % 30)
        if index == 14:
            eligible_skus = ["SKU-0149"]
        elif index == 15:
            eligible_skus = ["SKU-0150"]
        else:
            eligible_skus = sorted(r.sample(sale_skus, k=r.randint(5, 12)))
        eligible_stores = sorted(all_stores if index % 3 else r.sample(all_stores, k=8))
        rows.append({
            "promotion_code": f"PRM-{index:03d}",
            "promotion_name": f"{pick(r, ['Flash', 'Seasonal', 'Member', 'Clearance', 'Bundle'])} "
                              f"{pick(r, ['Sale', 'Deal', 'Campaign', 'Week', 'Boost'])} {index}",
            "promo_type": pick(r, ["Percentage", "Fixed", "BOGO"]),
            "discount_pct": money(pick(r, [5, 10, 15, 20, 25, 30])),
            "start_date": start,
            "end_date": end,
            "eligible_skus": eligible_skus,
            "eligible_stores": eligible_stores,
        })
    return rows


def build_fx_rates(end_date: date) -> list[dict[str, Any]]:
    rows = []
    for day in daterange(DAY1_START, end_date):
        r = rng("fx", day)
        usd_idr = 15500 + r.uniform(-350, 350)
        eur_idr = 16800 + r.uniform(-400, 400)
        rows.append({
            "rate_date": day,
            "from_currency": "IDR",
            "to_currency": "USD",
            "exchange_rate": Decimal(str(round(1.0 / usd_idr, 8))),
        })
        rows.append({
            "rate_date": day,
            "from_currency": "EUR",
            "to_currency": "USD",
            "exchange_rate": Decimal(str(round(eur_idr / usd_idr, 8))),
        })
        rows.append({
            "rate_date": day,
            "from_currency": "USD",
            "to_currency": "USD",
            "exchange_rate": Decimal("1.00000000"),
        })
    return rows


# ---------------------------------------------------------------------------
# Transaction data
# ---------------------------------------------------------------------------
def promo_for_line(
    r: random.Random,
    product: dict[str, Any],
    promotions: Sequence[dict[str, Any]],
    day: date,
) -> dict[str, Any] | None:
    if r.random() >= 0.25:
        return None
    eligible = [
        p for p in promotions
        if p["promotion_code"] not in ZERO_SALE_PROMOS
        and p["start_date"] <= day <= p["end_date"]
        and product["sku_code"] in p["eligible_skus"]
    ]
    return pick(r, eligible) if eligible else None


def build_pos_day(
    day: date,
    stores: Sequence[dict[str, Any]],
    employees: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
    start_transaction_id: int,
    start_item_id: int,
    start_sequence: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sale_products = [p for p in products if p["sku_code"] not in ZERO_SALE_SKUS]
    employees_by_store: dict[int, list[dict[str, Any]]] = {}
    for employee in employees:
        employees_by_store.setdefault(employee["store_id"], []).append(employee)

    pos_stores = [s for s in stores if s["store_type"] == "POS"]
    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    transaction_id = start_transaction_id
    item_id = start_item_id
    sequence = start_sequence

    for store in pos_stores:
        for occurrence in range(8):
            r = rng("pos", day, store["store_id"], occurrence)
            hour = r.randint(8, 21)
            minute = r.randint(0, 59)
            second = r.randint(0, 59)
            transaction_ts = ts(day, hour, minute, second)
            customer_code = None
            if r.random() < 0.35:
                customer_code = f"CUST-{r.randint(1, 500):04d}"
            store_employees = employees_by_store.get(store["store_id"], [])
            employee_id = pick(r, store_employees)["employee_id"] if store_employees else None
            headers.append({
                "transaction_id": transaction_id,
                "transaction_number": f"POS-{day:%Y%m%d}-{sequence:06d}",
                "transaction_ts": transaction_ts,
                "store_id": store["store_id"],
                "customer_code": customer_code,
                "employee_id": employee_id,
                "channel_code": "POS",
                "payment_method": pick(r, PAYMENT_METHODS),
                "delivery_type": pick(r, DELIVERY_TYPES),
                "is_gift_wrapped": r.random() < 0.10,
                "receipt_type": pick(r, RECEIPT_TYPES),
                "is_deleted": False,
                "updated_at": transaction_ts,
            })
            line_count = r.randint(1, 6)
            for line_number in range(1, line_count + 1):
                r2 = rng("pos-item", day, store["store_id"], occurrence, line_number)
                product = pick(r2, sale_products)
                quantity = r2.randint(1, 5)
                unit_price = product["unit_price"]
                promo = promo_for_line(r2, product, promotions, day)
                discount = Decimal("0.00")
                if promo is not None:
                    discount = money(unit_price * quantity * promo["discount_pct"] / 100)
                items.append({
                    "transaction_item_id": item_id,
                    "transaction_id": transaction_id,
                    "line_number": line_number,
                    "sku_code": product["sku_code"],
                    "promotion_code": promo["promotion_code"] if promo else None,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount_amount": discount,
                    "updated_at": transaction_ts,
                })
                item_id += 1
            transaction_id += 1
            sequence += 1
    return headers, items


def build_ecom_day(
    day: date,
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
    start_order_id: int,
    start_item_id: int,
    start_sequence: int,
    order_count: int = 17,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sale_products = [p for p in products if p["sku_code"] not in ZERO_SALE_SKUS]
    orders: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    order_id = start_order_id
    item_id = start_item_id
    sequence = start_sequence

    for occurrence in range(order_count):
        r = rng("ecom", day, occurrence)
        hour = r.randint(0, 23)
        order_ts = ts(day, hour, r.randint(0, 59), r.randint(0, 59))
        roll = r.random()
        if roll < 0.05:
            status = "ORDERED"
        elif roll < 0.13:
            status = "PAID"
        elif roll < 0.23:
            status = "PACKED"
        elif roll < 0.38:
            status = "SHIPPED"
        elif roll < 0.95:
            status = "DELIVERED"
        else:
            status = "RETURNED"

        paid_ts = packed_ts = shipped_ts = delivered_ts = returned_ts = None
        if status in {"PAID", "PACKED", "SHIPPED", "DELIVERED", "RETURNED"}:
            paid_ts = order_ts + timedelta(hours=r.randint(1, 30))
        if status in {"PACKED", "SHIPPED", "DELIVERED", "RETURNED"}:
            packed_ts = paid_ts + timedelta(hours=r.randint(2, 36))
        if status in {"SHIPPED", "DELIVERED", "RETURNED"}:
            shipped_ts = packed_ts + timedelta(hours=r.randint(4, 48))
        if status in {"DELIVERED", "RETURNED"}:
            delivered_ts = shipped_ts + timedelta(hours=r.randint(12, 72))
        if status == "RETURNED":
            returned_ts = delivered_ts + timedelta(days=r.randint(1, 5))

        latest = returned_ts or delivered_ts or shipped_ts or packed_ts or paid_ts or order_ts
        customer_code = f"CUST-{r.randint(1, 500):04d}"
        promo = None
        if r.random() < 0.20:
            promo = pick(r, [p for p in promotions if p["promotion_code"] not in ZERO_SALE_PROMOS])
        orders.append({
            "order_id": order_id,
            "order_number": f"ECOM-{day:%Y%m%d}-{sequence:05d}",
            "customer_code": customer_code,
            "channel_code": "ECOM",
            "promotion_code": promo["promotion_code"] if promo else None,
            "order_ts": order_ts,
            "paid_ts": paid_ts,
            "packed_ts": packed_ts,
            "shipped_ts": shipped_ts,
            "delivered_ts": delivered_ts,
            "returned_ts": returned_ts,
            "order_status": status,
            "updated_at": latest,
        })
        line_count = r.randint(1, 5)
        for line_number in range(1, line_count + 1):
            r2 = rng("ecom-item", day, occurrence, line_number)
            product = pick(r2, sale_products)
            quantity = r2.randint(1, 4)
            unit_price = product["unit_price"]
            promo_line = promo_for_line(r2, product, promotions, day)
            discount = Decimal("0.00")
            if promo_line is not None:
                discount = money(unit_price * quantity * promo_line["discount_pct"] / 100)
            items.append({
                "order_item_id": item_id,
                "order_id": order_id,
                "line_number": line_number,
                "sku_code": product["sku_code"],
                "quantity": quantity,
                "unit_price": unit_price,
                "discount_amount": discount,
                "updated_at": latest,
            })
            item_id += 1
        order_id += 1
        sequence += 1
    return orders, items


def build_inventory(
    stores: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    snapshot_dates: Sequence[date],
) -> list[dict[str, Any]]:
    rows = []
    for day in snapshot_dates:
        for store in stores:
            for product in products:
                r = rng("inventory", day, store["store_id"], product["product_id"])
                qty_on_hand = r.randint(0, 300)
                rows.append({
                    "snapshot_date": day,
                    "store_id": store["store_id"],
                    "product_id": product["product_id"],
                    "qty_on_hand": qty_on_hand,
                    "qty_reserved": r.randint(0, min(30, qty_on_hand)),
                    "unit_cost": product["unit_cost"],
                    "reorder_point": r.randint(20, 60),
                    "updated_at": ts(day, 23, 59, 59),
                })
    return rows


def build_purchase_orders(
    stores: Sequence[dict[str, Any]],
    employees: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    vendors: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    warehouse_stores = [s for s in stores if s["store_type"] == "Warehouse"]
    buyers = [e for e in employees if e["role_title"] == "Buyer"]
    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    item_id = 1
    for index in range(1, 601):
        r = rng("po", index)
        po_date = DAY1_START + timedelta(days=r.randint(0, 89))
        currency = r.choices(["IDR", "USD", "EUR"], weights=[60, 25, 15], k=1)[0]
        if currency == "IDR":
            freight = r.uniform(500000, 5000000)
        elif currency == "USD":
            freight = r.uniform(50, 500)
        else:
            freight = r.uniform(40, 450)
        status = r.choices(
            ["DRAFT", "APPROVED", "SENT", "PARTIALLY_RECEIVED", "RECEIVED"],
            weights=[5, 15, 20, 20, 40],
            k=1,
        )[0]
        headers.append({
            "po_id": index,
            "po_number": f"PO-{po_date:%Y%m%d}-{index:05d}",
            "vendor_code": pick(r, vendors)["vendor_code"],
            "warehouse_store_id": pick(r, warehouse_stores)["store_id"],
            "buyer_employee_id": pick(r, buyers)["employee_id"],
            "po_date": po_date,
            "expected_delivery_date": po_date + timedelta(days=r.randint(7, 30)),
            "currency_code": currency,
            "header_freight_amount": money(freight),
            "po_status": status,
            "updated_at": ts(po_date, 17, 0, 0),
        })
        line_count = r.randint(1, 5)
        for line_number in range(1, line_count + 1):
            r2 = rng("po-item", index, line_number)
            product = pick(r2, products)
            ordered_qty = r2.randint(10, 500)
            if status == "RECEIVED":
                received_qty = ordered_qty
            elif status == "PARTIALLY_RECEIVED":
                received_qty = r2.randint(0, ordered_qty)
            else:
                received_qty = 0
            if currency == "IDR":
                unit_cost = product["unit_cost"]
            elif currency == "USD":
                unit_cost = money(float(product["unit_cost"]) / 15500)
            else:
                unit_cost = money(float(product["unit_cost"]) / 17000)
            items.append({
                "po_item_id": item_id,
                "po_id": index,
                "line_number": line_number,
                "sku_code": product["sku_code"],
                "ordered_qty": ordered_qty,
                "received_qty": received_qty,
                "unit_cost_local": unit_cost,
                "updated_at": ts(po_date, 17, 0, 0),
            })
            item_id += 1
    return headers, items


# ---------------------------------------------------------------------------
# Base dataset builder
# ---------------------------------------------------------------------------
def build_base_data() -> dict[str, Any]:
    categories = build_categories()
    stores = build_stores()
    employees = build_employees(stores)
    products = build_products(categories)
    customers = build_customers()
    vendors = build_vendors()
    promotions = build_promotions(products)
    fx_rates = build_fx_rates(DAY1_END)

    pos_headers: list[dict[str, Any]] = []
    pos_items: list[dict[str, Any]] = []
    ecom_orders: list[dict[str, Any]] = []
    ecom_items: list[dict[str, Any]] = []

    transaction_id = 1
    item_id = 1
    sequence = 1
    for day in daterange(DAY1_START, DAY1_END):
        headers, items = build_pos_day(
            day, stores, employees, products, promotions,
            transaction_id, item_id, sequence,
        )
        pos_headers.extend(headers)
        pos_items.extend(items)
        transaction_id += len(headers)
        item_id += len(items)
        sequence += len(headers)

    order_id = 1
    item_id = 1
    sequence = 1
    for day in daterange(DAY1_START, DAY1_END):
        orders, items = build_ecom_day(
            day, products, promotions, order_id, item_id, sequence,
        )
        ecom_orders.extend(orders)
        ecom_items.extend(items)
        order_id += len(orders)
        item_id += len(items)
        sequence += len(orders)

    inventory = build_inventory(
        stores,
        products,
        [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 15),
         date(2025, 3, 25), date(2025, 3, 30), date(2025, 3, 31)],
    )
    po_headers, po_items = build_purchase_orders(stores, employees, products, vendors)

    return {
        "categories": categories,
        "stores": stores,
        "employees": employees,
        "products": products,
        "customers": customers,
        "vendors": vendors,
        "promotions": promotions,
        "fx_rates": fx_rates,
        "pos_headers": pos_headers,
        "pos_items": pos_items,
        "ecom_orders": ecom_orders,
        "ecom_items": ecom_items,
        "inventory": inventory,
        "po_headers": po_headers,
        "po_items": po_items,
    }


# ---------------------------------------------------------------------------
# Batch mutations
# ---------------------------------------------------------------------------
def apply_day2_changes(data: dict[str, Any]) -> dict[str, Any]:
    leaves = category_leaves(data["categories"])
    product_by_sku = {p["sku_code"]: p for p in data["products"]}
    day2_ts = ts(DAY2_DATE, 9, 0, 0)

    # 5 products move category / price tier (SCD 2, 3 and 6 candidates).
    for index in range(1, 6):
        product = product_by_sku[f"SKU-{index:04d}"]
        current_index = leaves.index(product["category_id"])
        product["category_id"] = leaves[(current_index + 7) % len(leaves)]
        product["price_tier"] = ["Budget", "Premium", "Luxury"][index % 3]
        product["updated_at"] = day2_ts

    # 3 products receive a Type 1 typo correction.
    for index in range(6, 9):
        product = product_by_sku[f"SKU-{index:04d}"]
        product["product_name"] = product["product_name"].replace("Tehnology", "Technology")
        product["updated_at"] = day2_ts

    # 10 customers move city (SCD 2), 25 customers move demographic tier.
    for index in range(1, 11):
        customer = data["customers"][index - 1]
        region = REGIONS[index % len(REGIONS)]
        customer["city"] = CITIES[region][index % len(CITIES[region])]
        customer["region"] = region
        customer["updated_at"] = day2_ts
    for index in range(11, 36):
        customer = data["customers"][index - 1]
        customer["loyalty_tier"] = ["Silver", "Gold", "Platinum"][index % 3]
        customer["income_tier"] = ["Medium", "High"][index % 2]
        customer["rfm_segment"] = ["Loyal", "Champions", "Potential"][index % 3]
        customer["updated_at"] = day2_ts

    # 200 e-commerce orders move forward in the fulfillment lifecycle.
    transitions = []
    for order in data["ecom_orders"]:
        if order["order_status"] in {"ORDERED", "PAID", "PACKED"}:
            transitions.append(order)
        if len(transitions) >= 200:
            break
    for index, order in enumerate(transitions):
        new_status = "SHIPPED" if index % 2 == 0 else "DELIVERED"
        shipped_ts = order["order_ts"] + timedelta(days=2)
        delivered_ts = shipped_ts + timedelta(days=2) if new_status == "DELIVERED" else None
        order["order_status"] = new_status
        order["shipped_ts"] = shipped_ts
        order["delivered_ts"] = delivered_ts
        order["updated_at"] = day2_ts

    deleted_pos = [h["transaction_number"] for h in data["pos_headers"][-2:]]
    for header in data["pos_headers"][-2:]:
        header["is_deleted"] = True
        header["updated_at"] = day2_ts

    return {
        "day2_ts": day2_ts,
        "order_transitions": transitions,
        "deleted_pos": deleted_pos,
    }


def build_day2_sales(data: dict[str, Any]) -> dict[str, Any]:
    start_txn_id = max(h["transaction_id"] for h in data["pos_headers"]) + 1
    start_item_id = max(i["transaction_item_id"] for i in data["pos_items"]) + 1
    start_seq = len(data["pos_headers"]) + 1
    pos_headers, pos_items = build_pos_day(
        DAY2_DATE, data["stores"], data["employees"], data["products"],
        data["promotions"], start_txn_id, start_item_id, start_seq,
    )

    start_order_id = max(o["order_id"] for o in data["ecom_orders"]) + 1
    start_item_id = max(i["order_item_id"] for i in data["ecom_items"]) + 1
    start_seq = len(data["ecom_orders"]) + 1
    ecom_orders, ecom_items = build_ecom_day(
        DAY2_DATE, data["products"], data["promotions"],
        start_order_id, start_item_id, start_seq, order_count=20,
    )
    return {
        "pos_headers": pos_headers,
        "pos_items": pos_items,
        "ecom_orders": ecom_orders,
        "ecom_items": ecom_items,
    }


def build_day3_data(
    data: dict[str, Any],
    start_transaction_id: int | None = None,
    start_transaction_item_id: int | None = None,
    start_order_id: int | None = None,
    start_order_item_id: int | None = None,
) -> dict[str, Any]:
    if start_transaction_id is None:
        start_transaction_id = max(h["transaction_id"] for h in data["pos_headers"]) + 1
    if start_transaction_item_id is None:
        start_transaction_item_id = max(i["transaction_item_id"] for i in data["pos_items"]) + 1
    if start_order_id is None:
        start_order_id = max(o["order_id"] for o in data["ecom_orders"]) + 1
    if start_order_item_id is None:
        start_order_item_id = max(i["order_item_id"] for i in data["ecom_items"]) + 1

    start_seq = len(data["pos_headers"]) + 1
    pos_headers, pos_items = build_pos_day(
        DAY3_DATE, data["stores"], data["employees"], data["products"],
        data["promotions"], start_transaction_id, start_transaction_item_id, start_seq,
    )

    start_seq = len(data["ecom_orders"]) + 1
    ecom_orders, ecom_items = build_ecom_day(
        DAY3_DATE, data["products"], data["promotions"],
        start_order_id, start_order_item_id, start_seq, order_count=20,
    )

    # --- Dirty POS rows (15 transactions, one line each) -------------------
    dirty_headers: list[dict[str, Any]] = []
    dirty_items: list[dict[str, Any]] = []
    pos_stores = [s for s in data["stores"] if s["store_type"] == "POS"]
    product_by_sku = {p["sku_code"]: p for p in data["products"]}
    transaction_id = start_transaction_id + len(pos_headers)
    item_id = start_transaction_item_id + len(pos_items)
    dirty_ts = ts(DAY3_DATE, 12, 0, 0)
    for index in range(15):
        r = rng("dirty", index)
        if index < 5:
            store_id = 9999
        else:
            store_id = pick(r, pos_stores)["store_id"]
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"DIRTY-{DAY3_DATE:%Y%m%d}-{index + 1:03d}",
            "transaction_ts": dirty_ts + timedelta(minutes=index),
            "store_id": store_id,
            "customer_code": f"CUST-{r.randint(1, 500):04d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "Cash",
            "delivery_type": "In-Store",
            "is_gift_wrapped": False,
            "receipt_type": "Printed",
            "is_deleted": False,
            "updated_at": dirty_ts,
        }
        product = pick(r, data["products"])
        sku = product["sku_code"]
        unit_price = product["unit_price"]
        if 5 <= index < 10:
            sku = None
        elif index >= 10:
            unit_price = Decimal("0.00") if index % 2 == 0 else Decimal("-100.00")
        dirty_headers.append(header)
        dirty_items.append({
            "transaction_item_id": item_id,
            "transaction_id": transaction_id,
            "line_number": 1,
            "sku_code": sku,
            "promotion_code": None,
            "quantity": r.randint(1, 3),
            "unit_price": unit_price,
            "discount_amount": Decimal("0.00"),
            "updated_at": dirty_ts,
        })
        transaction_id += 1
        item_id += 1

    # --- Late-arriving dimensions (new SKU / customer codes) --------------
    late_headers: list[dict[str, Any]] = []
    late_items: list[dict[str, Any]] = []
    late_ts = ts(DAY3_DATE, 14, 0, 0)
    for index, sku in enumerate(LATE_SKUS):
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"LATE-SKU-{DAY3_DATE:%Y%m%d}-{index + 1:03d}",
            "transaction_ts": late_ts + timedelta(minutes=index),
            "store_id": pos_stores[index % len(pos_stores)]["store_id"],
            "customer_code": f"CUST-{100 + index:04d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "Cash",
            "delivery_type": "In-Store",
            "is_gift_wrapped": False,
            "receipt_type": "Printed",
            "is_deleted": False,
            "updated_at": late_ts,
        }
        late_headers.append(header)
        late_items.append({
            "transaction_item_id": item_id,
            "transaction_id": transaction_id,
            "line_number": 1,
            "sku_code": sku,
            "promotion_code": None,
            "quantity": 2,
            "unit_price": Decimal("199000.00"),
            "discount_amount": Decimal("0.00"),
            "updated_at": late_ts,
        })
        transaction_id += 1
        item_id += 1

    for index, customer_code in enumerate(LATE_CUSTOMERS):
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"LATE-CUST-{DAY3_DATE:%Y%m%d}-{index + 1:03d}",
            "transaction_ts": late_ts + timedelta(minutes=10 + index),
            "store_id": pos_stores[index % len(pos_stores)]["store_id"],
            "customer_code": customer_code,
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "Cash",
            "delivery_type": "In-Store",
            "is_gift_wrapped": False,
            "receipt_type": "Printed",
            "is_deleted": False,
            "updated_at": late_ts,
        }
        product = data["products"][index]
        late_headers.append(header)
        late_items.append({
            "transaction_item_id": item_id,
            "transaction_id": transaction_id,
            "line_number": 1,
            "sku_code": product["sku_code"],
            "promotion_code": None,
            "quantity": 1,
            "unit_price": product["unit_price"],
            "discount_amount": Decimal("0.00"),
            "updated_at": late_ts,
        })
        transaction_id += 1
        item_id += 1

    # --- Late-arriving facts dated 2025-03-15 (before Day 2 SCD change) ---
    late_fact_headers: list[dict[str, Any]] = []
    late_fact_items: list[dict[str, Any]] = []
    late_fact_ts = ts(LATE_FACT_DATE, 10, 0, 0)
    for index in range(5):
        product = product_by_sku[f"SKU-{index + 1:04d}"]
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"LATE-FACT-{DAY3_DATE:%Y%m%d}-{index + 1:03d}",
            "transaction_ts": late_fact_ts + timedelta(minutes=index),
            "store_id": pos_stores[index % len(pos_stores)]["store_id"],
            "customer_code": f"CUST-{200 + index:04d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "Cash",
            "delivery_type": "In-Store",
            "is_gift_wrapped": False,
            "receipt_type": "Printed",
            "is_deleted": False,
            "updated_at": ts(DAY3_DATE, 15, 0, 0),
        }
        late_fact_headers.append(header)
        late_fact_items.append({
            "transaction_item_id": item_id,
            "transaction_id": transaction_id,
            "line_number": 1,
            "sku_code": product["sku_code"],
            "promotion_code": None,
            "quantity": 3,
            "unit_price": product["unit_price"],
            "discount_amount": Decimal("0.00"),
            "updated_at": ts(DAY3_DATE, 15, 0, 0),
        })
        transaction_id += 1
        item_id += 1

    # --- Reversal / negating fact row -------------------------------------
    reversal_header = {
        "transaction_id": transaction_id,
        "transaction_number": f"REV-{DAY3_DATE:%Y%m%d}-001",
        "transaction_ts": ts(DAY3_DATE, 16, 0, 0),
        "store_id": pos_stores[0]["store_id"],
        "customer_code": "CUST-0001",
        "employee_id": None,
        "channel_code": "POS",
        "payment_method": "Cash",
        "delivery_type": "In-Store",
        "is_gift_wrapped": False,
        "receipt_type": "Printed",
        "is_deleted": False,
        "updated_at": ts(DAY3_DATE, 16, 0, 0),
    }
    reversal_item = {
        "transaction_item_id": item_id,
        "transaction_id": transaction_id,
        "line_number": 1,
        "sku_code": "SKU-0001",
        "promotion_code": None,
        "quantity": -2,
        "unit_price": product_by_sku["SKU-0001"]["unit_price"],
        "discount_amount": Decimal("0.00"),
        "updated_at": ts(DAY3_DATE, 16, 0, 0),
    }

    # --- 10 dirty CRM rows appended to the Day 3 file ---------------------
    dirty_customers = []
    for index in range(10):
        base = data["customers"][index % 5]
        dirty = dict(base)
        if index < 5:
            dirty["city"] = "Unknown City"
            dirty["email"] = f"duplicate{index + 1}@example.com"
        else:
            dirty["email"] = f"not-an-email-{index + 1}"
        dirty["updated_at"] = ts(DAY3_DATE, 8, 0, 0)
        dirty_customers.append(dirty)

    return {
        "pos_headers": pos_headers + dirty_headers + late_headers + late_fact_headers + [reversal_header],
        "pos_items": pos_items + dirty_items + late_items + late_fact_items + [reversal_item],
        "ecom_orders": ecom_orders,
        "ecom_items": ecom_items,
        "dirty_customers": dirty_customers,
    }


def build_late_masters(data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    leaves = category_leaves(data["categories"])
    next_product_id = max(p["product_id"] for p in data["products"]) + 1
    late_products = []
    for index, sku in enumerate(LATE_SKUS):
        late_products.append({
            "product_id": next_product_id + index,
            "sku_code": sku,
            "product_name": f"NovaRetail Late Arriving Product {index + 1}",
            "brand": "NovaTech",
            "category_id": leaves[(index + 3) % len(leaves)],
            "unit_cost": money(125000 + index * 10000),
            "unit_price": money(199000 + index * 15000),
            "price_tier": "Premium",
            "launch_date": date(2025, 3, 1),
            "is_active": True,
            "updated_at": ts(DAY3_DATE, 18, 0, 0),
        })

    late_customers = []
    for index, customer_code in enumerate(LATE_CUSTOMERS):
        region = REGIONS[index % len(REGIONS)]
        late_customers.append({
            "customer_code": customer_code,
            "full_name": f"Late Arriving Customer {index + 1}",
            "email": f"{customer_code.lower()}@example.com",
            "city": CITIES[region][0],
            "region": region,
            "birth_year": 1985 + index,
            "age_band": age_band_for(1985 + index),
            "income_tier": "Medium",
            "loyalty_tier": "Silver",
            "rfm_segment": "Potential",
            "segment_groups": ["VIP"],
            "registration_date": date(2025, 3, 1),
            "updated_at": ts(DAY3_DATE, 18, 0, 0),
        })
    return late_products, late_customers


# ---------------------------------------------------------------------------
# Landing file writers
# ---------------------------------------------------------------------------
def customer_record(customer: dict[str, Any]) -> dict[str, Any]:
    record = dict(customer)
    groups = record.get("segment_groups", [])
    if isinstance(groups, (list, tuple)):
        record["segment_groups"] = "|".join(groups)
    record["registration_date"] = record["registration_date"].isoformat()
    record["updated_at"] = record["updated_at"].strftime("%Y-%m-%d %H:%M:%S")
    return {column: record[column] for column in CUSTOMER_COLUMNS}


def promotion_record(promotion: dict[str, Any]) -> dict[str, Any]:
    return {
        "promotion_code": promotion["promotion_code"],
        "promotion_name": promotion["promotion_name"],
        "promo_type": promotion["promo_type"],
        "discount_pct": str(promotion["discount_pct"]),
        "start_date": promotion["start_date"].isoformat(),
        "end_date": promotion["end_date"].isoformat(),
        "eligible_skus": "|".join(promotion["eligible_skus"]),
        "eligible_stores": "|".join(promotion["eligible_stores"]),
    }


def vendor_record(vendor: dict[str, Any]) -> dict[str, Any]:
    record = dict(vendor)
    record["updated_at"] = record["updated_at"].strftime("%Y-%m-%d %H:%M:%S")
    return record


def fx_record(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "rate_date": row["rate_date"].isoformat(),
        "from_currency": row["from_currency"],
        "to_currency": row["to_currency"],
        "exchange_rate": str(row["exchange_rate"]),
    }


def write_landing(
    batch: str,
    customers: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
    vendors: Sequence[dict[str, Any]],
    fx_rates: Sequence[dict[str, Any]],
    extra_customers: Sequence[dict[str, Any]] = (),
) -> Path:
    batch_dir = LANDING_DIR / batch
    batch_dir.mkdir(parents=True, exist_ok=True)

    customer_path = batch_dir / f"crm_customers_{batch}.csv"
    with customer_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CUSTOMER_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for customer in customers:
            writer.writerow(customer_record(customer))
        for customer in extra_customers:
            writer.writerow(customer_record(customer))

    promotion_path = batch_dir / f"promotions_{batch}.csv"
    with promotion_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PROMOTION_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for promotion in promotions:
            writer.writerow(promotion_record(promotion))

    vendor_path = batch_dir / f"vendor_catalog_{batch}.json"
    vendor_path.write_text(
        json.dumps([vendor_record(v) for v in vendors], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    fx_path = batch_dir / f"fx_rates_{batch}.json"
    fx_path.write_text(
        json.dumps([fx_record(r) for r in fx_rates], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return batch_dir


# ---------------------------------------------------------------------------
# PostgreSQL loaders
# ---------------------------------------------------------------------------
def copy_rows(cur, table: str, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
    if not rows:
        return
    statement = f"COPY {table} ({', '.join(columns)}) FROM STDIN"
    with cur.copy(statement) as copy:
        for row in rows:
            copy.write_row(row)


def sync_sequence(cur, table: str, pk: str) -> None:
    cur.execute(
        f"""
        SELECT setval(
            pg_get_serial_sequence('{table}', '{pk}'),
            COALESCE((SELECT MAX({pk}) FROM {table}), 1),
            (SELECT MAX({pk}) FROM {table}) IS NOT NULL
        )
        """
    )


def next_id(cur, table: str, pk: str) -> int:
    cur.execute(f"SELECT COALESCE(MAX({pk}), 0) + 1 FROM {table}")
    return int(cur.fetchone()[0])


def truncate_oltp(cur) -> None:
    cur.execute(
        """
        TRUNCATE TABLE
            purchase_order_items,
            purchase_orders,
            inventory_snapshots,
            ecom_order_items,
            ecom_orders,
            pos_transaction_items,
            pos_transactions,
            employees,
            products,
            stores,
            categories
        RESTART IDENTITY CASCADE
        """
    )


def upsert_masters(cur, data: dict[str, Any]) -> None:
    cur.executemany(
        """
        INSERT INTO categories (category_id, category_code, category_name, parent_category_id, updated_at)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (category_id) DO UPDATE SET
            category_code = EXCLUDED.category_code,
            category_name = EXCLUDED.category_name,
            parent_category_id = EXCLUDED.parent_category_id,
            updated_at = EXCLUDED.updated_at
        """,
        [
            (c["category_id"], c["category_code"], c["category_name"],
             c["parent_category_id"], c["updated_at"])
            for c in data["categories"]
        ],
    )
    cur.executemany(
        """
        INSERT INTO stores (store_id, store_code, store_name, store_type, city, region, manager_name, open_date, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (store_id) DO UPDATE SET
            store_code = EXCLUDED.store_code,
            store_name = EXCLUDED.store_name,
            store_type = EXCLUDED.store_type,
            city = EXCLUDED.city,
            region = EXCLUDED.region,
            manager_name = EXCLUDED.manager_name,
            open_date = EXCLUDED.open_date,
            updated_at = EXCLUDED.updated_at
        """,
        [
            (s["store_id"], s["store_code"], s["store_name"], s["store_type"],
             s["city"], s["region"], s["manager_name"], s["open_date"], s["updated_at"])
            for s in data["stores"]
        ],
    )
    cur.executemany(
        """
        INSERT INTO employees (employee_id, employee_code, full_name, role_title, store_id, hire_date, is_active, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (employee_id) DO UPDATE SET
            employee_code = EXCLUDED.employee_code,
            full_name = EXCLUDED.full_name,
            role_title = EXCLUDED.role_title,
            store_id = EXCLUDED.store_id,
            hire_date = EXCLUDED.hire_date,
            is_active = EXCLUDED.is_active,
            updated_at = EXCLUDED.updated_at
        """,
        [
            (e["employee_id"], e["employee_code"], e["full_name"], e["role_title"],
             e["store_id"], e["hire_date"], e["is_active"], e["updated_at"])
            for e in data["employees"]
        ],
    )
    cur.executemany(
        """
        INSERT INTO products (product_id, sku_code, product_name, brand, category_id, unit_cost, unit_price, price_tier, launch_date, is_active, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (sku_code) DO UPDATE SET
            product_name = EXCLUDED.product_name,
            brand = EXCLUDED.brand,
            category_id = EXCLUDED.category_id,
            unit_cost = EXCLUDED.unit_cost,
            unit_price = EXCLUDED.unit_price,
            price_tier = EXCLUDED.price_tier,
            launch_date = EXCLUDED.launch_date,
            is_active = EXCLUDED.is_active,
            updated_at = EXCLUDED.updated_at
        """,
        [
            (p["product_id"], p["sku_code"], p["product_name"], p["brand"],
             p["category_id"], p["unit_cost"], p["unit_price"], p["price_tier"],
             p["launch_date"], p["is_active"], p["updated_at"])
            for p in data["products"]
        ],
    )


def delete_pos_batch(cur, day: date, prefixes: Sequence[str] = ()) -> None:
    clauses = ["transaction_ts::date = %s"]
    params: list[Any] = [day]
    for prefix in prefixes:
        clauses.append("transaction_number LIKE %s")
        params.append(prefix + "%")
    where = " OR ".join(clauses)
    cur.execute(
        f"DELETE FROM pos_transaction_items WHERE transaction_id IN "
        f"(SELECT transaction_id FROM pos_transactions WHERE {where})",
        params,
    )
    cur.execute(f"DELETE FROM pos_transactions WHERE {where}", params)


def delete_ecom_batch(cur, day: date) -> None:
    cur.execute(
        "DELETE FROM ecom_order_items WHERE order_id IN "
        "(SELECT order_id FROM ecom_orders WHERE order_ts::date = %s)",
        (day,),
    )
    cur.execute("DELETE FROM ecom_orders WHERE order_ts::date = %s", (day,))


def insert_pos(cur, headers: Sequence[dict[str, Any]], items: Sequence[dict[str, Any]]) -> None:
    copy_rows(
        cur,
        "pos_transactions",
        ["transaction_id", "transaction_number", "transaction_ts", "store_id",
         "customer_code", "employee_id", "channel_code", "payment_method",
         "delivery_type", "is_gift_wrapped", "receipt_type", "is_deleted", "updated_at"],
        [
            (h["transaction_id"], h["transaction_number"], h["transaction_ts"], h["store_id"],
             h["customer_code"], h["employee_id"], h["channel_code"], h["payment_method"],
             h["delivery_type"], h["is_gift_wrapped"], h["receipt_type"], h["is_deleted"],
             h["updated_at"])
            for h in headers
        ],
    )
    copy_rows(
        cur,
        "pos_transaction_items",
        ["transaction_item_id", "transaction_id", "line_number", "sku_code",
         "promotion_code", "quantity", "unit_price", "discount_amount", "updated_at"],
        [
            (i["transaction_item_id"], i["transaction_id"], i["line_number"], i["sku_code"],
             i["promotion_code"], i["quantity"], i["unit_price"], i["discount_amount"],
             i["updated_at"])
            for i in items
        ],
    )
    sync_sequence(cur, "pos_transactions", "transaction_id")
    sync_sequence(cur, "pos_transaction_items", "transaction_item_id")


def insert_ecom(cur, orders: Sequence[dict[str, Any]], items: Sequence[dict[str, Any]]) -> None:
    copy_rows(
        cur,
        "ecom_orders",
        ["order_id", "order_number", "customer_code", "channel_code", "promotion_code",
         "order_ts", "paid_ts", "packed_ts", "shipped_ts", "delivered_ts", "returned_ts",
         "order_status", "updated_at"],
        [
            (o["order_id"], o["order_number"], o["customer_code"], o["channel_code"],
             o["promotion_code"], o["order_ts"], o["paid_ts"], o["packed_ts"],
             o["shipped_ts"], o["delivered_ts"], o["returned_ts"], o["order_status"],
             o["updated_at"])
            for o in orders
        ],
    )
    copy_rows(
        cur,
        "ecom_order_items",
        ["order_item_id", "order_id", "line_number", "sku_code", "quantity",
         "unit_price", "discount_amount", "updated_at"],
        [
            (i["order_item_id"], i["order_id"], i["line_number"], i["sku_code"],
             i["quantity"], i["unit_price"], i["discount_amount"], i["updated_at"])
            for i in items
        ],
    )
    sync_sequence(cur, "ecom_orders", "order_id")
    sync_sequence(cur, "ecom_order_items", "order_item_id")


def load_day1(data: dict[str, Any]) -> None:
    with vlib.connect_oltp() as conn:
        with conn.cursor() as cur:
            truncate_oltp(cur)
            copy_rows(
                cur, "categories",
                ["category_id", "category_code", "category_name", "parent_category_id", "updated_at"],
                [(c["category_id"], c["category_code"], c["category_name"],
                  c["parent_category_id"], c["updated_at"]) for c in data["categories"]],
            )
            copy_rows(
                cur, "stores",
                ["store_id", "store_code", "store_name", "store_type", "city", "region",
                 "manager_name", "open_date", "updated_at"],
                [(s["store_id"], s["store_code"], s["store_name"], s["store_type"],
                  s["city"], s["region"], s["manager_name"], s["open_date"], s["updated_at"])
                 for s in data["stores"]],
            )
            copy_rows(
                cur, "employees",
                ["employee_id", "employee_code", "full_name", "role_title", "store_id",
                 "hire_date", "is_active", "updated_at"],
                [(e["employee_id"], e["employee_code"], e["full_name"], e["role_title"],
                  e["store_id"], e["hire_date"], e["is_active"], e["updated_at"])
                 for e in data["employees"]],
            )
            copy_rows(
                cur, "products",
                ["product_id", "sku_code", "product_name", "brand", "category_id",
                 "unit_cost", "unit_price", "price_tier", "launch_date", "is_active", "updated_at"],
                [(p["product_id"], p["sku_code"], p["product_name"], p["brand"],
                  p["category_id"], p["unit_cost"], p["unit_price"], p["price_tier"],
                  p["launch_date"], p["is_active"], p["updated_at"])
                 for p in data["products"]],
            )
            insert_pos(cur, data["pos_headers"], data["pos_items"])
            insert_ecom(cur, data["ecom_orders"], data["ecom_items"])
            copy_rows(
                cur, "inventory_snapshots",
                ["snapshot_date", "store_id", "product_id", "qty_on_hand", "qty_reserved",
                 "unit_cost", "reorder_point", "updated_at"],
                [(i["snapshot_date"], i["store_id"], i["product_id"], i["qty_on_hand"],
                  i["qty_reserved"], i["unit_cost"], i["reorder_point"], i["updated_at"])
                 for i in data["inventory"]],
            )
            copy_rows(
                cur, "purchase_orders",
                ["po_id", "po_number", "vendor_code", "warehouse_store_id", "buyer_employee_id",
                 "po_date", "expected_delivery_date", "currency_code",
                 "header_freight_amount", "po_status", "updated_at"],
                [(p["po_id"], p["po_number"], p["vendor_code"], p["warehouse_store_id"],
                  p["buyer_employee_id"], p["po_date"], p["expected_delivery_date"],
                  p["currency_code"], p["header_freight_amount"], p["po_status"],
                  p["updated_at"]) for p in data["po_headers"]],
            )
            copy_rows(
                cur, "purchase_order_items",
                ["po_item_id", "po_id", "line_number", "sku_code", "ordered_qty",
                 "received_qty", "unit_cost_local", "updated_at"],
                [(i["po_item_id"], i["po_id"], i["line_number"], i["sku_code"],
                  i["ordered_qty"], i["received_qty"], i["unit_cost_local"], i["updated_at"])
                 for i in data["po_items"]],
            )
            for table, pk in [
                ("categories", "category_id"),
                ("stores", "store_id"),
                ("employees", "employee_id"),
                ("products", "product_id"),
                ("purchase_orders", "po_id"),
                ("purchase_order_items", "po_item_id"),
            ]:
                sync_sequence(cur, table, pk)


def load_day2(data: dict[str, Any], changes: dict[str, Any], sales: dict[str, Any]) -> None:
    with vlib.connect_oltp() as conn:
        with conn.cursor() as cur:
            upsert_masters(cur, data)
            delete_pos_batch(cur, DAY2_DATE)
            delete_ecom_batch(cur, DAY2_DATE)
            insert_pos(cur, sales["pos_headers"], sales["pos_items"])
            insert_ecom(cur, sales["ecom_orders"], sales["ecom_items"])

            for order in changes["order_transitions"]:
                cur.execute(
                    """
                    UPDATE ecom_orders
                       SET order_status = %s,
                           shipped_ts = %s,
                           delivered_ts = %s,
                           updated_at = %s
                     WHERE order_number = %s
                    """,
                    (order["order_status"], order["shipped_ts"], order["delivered_ts"],
                     order["updated_at"], order["order_number"]),
                )
            for transaction_number in changes["deleted_pos"]:
                cur.execute(
                    "UPDATE pos_transactions SET is_deleted = TRUE, updated_at = %s "
                    "WHERE transaction_number = %s",
                    (changes["day2_ts"], transaction_number),
                )


def load_day3(data: dict[str, Any], sales: dict[str, Any]) -> None:
    with vlib.connect_oltp() as conn:
        with conn.cursor() as cur:
            upsert_masters(cur, data)
            delete_pos_batch(
                cur,
                DAY3_DATE,
                prefixes=("DIRTY-", "LATE-SKU-", "LATE-CUST-", "REV-"),
            )
            cur.execute(
                "DELETE FROM pos_transaction_items WHERE transaction_id IN "
                "(SELECT transaction_id FROM pos_transactions WHERE transaction_number LIKE 'LATE-FACT-%')"
            )
            cur.execute(
                "DELETE FROM pos_transactions WHERE transaction_number LIKE 'LATE-FACT-%'"
            )
            delete_ecom_batch(cur, DAY3_DATE)
            insert_pos(cur, sales["pos_headers"], sales["pos_items"])
            insert_ecom(cur, sales["ecom_orders"], sales["ecom_items"])


def load_day3b(data: dict[str, Any], late_products: Sequence[dict[str, Any]]) -> None:
    with vlib.connect_oltp() as conn:
        with conn.cursor() as cur:
            upsert_masters(cur, data)
            cur.executemany(
                """
                INSERT INTO products (product_id, sku_code, product_name, brand, category_id,
                                      unit_cost, unit_price, price_tier, launch_date, is_active, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (sku_code) DO UPDATE SET
                    product_name = EXCLUDED.product_name,
                    brand = EXCLUDED.brand,
                    category_id = EXCLUDED.category_id,
                    unit_cost = EXCLUDED.unit_cost,
                    unit_price = EXCLUDED.unit_price,
                    price_tier = EXCLUDED.price_tier,
                    launch_date = EXCLUDED.launch_date,
                    is_active = EXCLUDED.is_active,
                    updated_at = EXCLUDED.updated_at
                """,
                [
                    (p["product_id"], p["sku_code"], p["product_name"], p["brand"],
                     p["category_id"], p["unit_cost"], p["unit_price"], p["price_tier"],
                     p["launch_date"], p["is_active"], p["updated_at"])
                    for p in late_products
                ],
            )
            sync_sequence(cur, "products", "product_id")


# ---------------------------------------------------------------------------
# Performance batch
# ---------------------------------------------------------------------------
def load_perf_large(scale: str) -> int:
    row_count = 1_000_000 if scale == "large" else 100_000
    date_keys = [
        int((DAY1_START + timedelta(days=offset)).strftime("%Y%m%d"))
        for offset in range(365)
    ]
    started = time.perf_counter()
    with vlib.connect_dw() as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS stg.stg_perf_retail_sales")
            cur.execute(
                """
                CREATE TABLE stg.stg_perf_retail_sales (
                    sales_fact_id        BIGINT PRIMARY KEY,
                    date_key             INTEGER NOT NULL,
                    time_key             INTEGER NOT NULL,
                    product_sk           INTEGER NOT NULL,
                    store_sk             INTEGER NOT NULL,
                    customer_sk          INTEGER NOT NULL,
                    promotion_sk         INTEGER NOT NULL,
                    channel_sk           INTEGER NOT NULL,
                    quantity             INTEGER NOT NULL,
                    unit_price           NUMERIC(14,2) NOT NULL,
                    gross_sales_amount   NUMERIC(16,2) NOT NULL,
                    discount_amount      NUMERIC(16,2) NOT NULL,
                    net_sales_amount     NUMERIC(16,2) NOT NULL,
                    cost_amount          NUMERIC(16,2) NOT NULL,
                    gross_profit_amount  NUMERIC(16,2) NOT NULL
                )
                """
            )
            with cur.copy(
                """
                COPY stg.stg_perf_retail_sales (
                    sales_fact_id, date_key, time_key, product_sk, store_sk,
                    customer_sk, promotion_sk, channel_sk, quantity, unit_price,
                    gross_sales_amount, discount_amount, net_sales_amount,
                    cost_amount, gross_profit_amount
                ) FROM STDIN
                """
            ) as copy:
                for index in range(1, row_count + 1):
                    quantity = (index % 5) + 1
                    unit_price = 10000 + (index % 50000)
                    gross = quantity * unit_price
                    discount = round(gross * 0.05, 2)
                    net = round(gross - discount, 2)
                    cost = round(net * 0.70, 2)
                    profit = round(net - cost, 2)
                    copy.write_row((
                        index,
                        date_keys[index % len(date_keys)],
                        (index * 37) % 2400,
                        (index % 150) + 1,
                        (index % 12) + 1,
                        (index % 500) + 1,
                        (index % 15) + 1,
                        (index % 2) + 1,
                        quantity,
                        unit_price,
                        gross,
                        discount,
                        net,
                        cost,
                        profit,
                    ))
    elapsed = time.perf_counter() - started
    print(f"[perf_large] loaded {row_count:,} rows into stg.stg_perf_retail_sales in {elapsed:.1f}s")
    if elapsed >= 30:
        print("[perf_large] WARNING: target is < 30 seconds")
    return row_count


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def current_oltp_max_ids() -> dict[str, int]:
    with vlib.connect_oltp() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COALESCE(MAX(transaction_id), 0) + 1 FROM pos_transactions),
                    (SELECT COALESCE(MAX(transaction_item_id), 0) + 1 FROM pos_transaction_items),
                    (SELECT COALESCE(MAX(order_id), 0) + 1 FROM ecom_orders),
                    (SELECT COALESCE(MAX(order_item_id), 0) + 1 FROM ecom_order_items)
                """
            )
            row = cur.fetchone()
            return {
                "transaction_id": int(row[0]),
                "transaction_item_id": int(row[1]),
                "order_id": int(row[2]),
                "order_item_id": int(row[3]),
            }


def run_batch(batch: str, scale: str = "default", reset: bool = True) -> dict[str, Any]:
    if batch == "perf_large":
        rows = load_perf_large(scale)
        return {"batch": batch, "scale": scale, "rows": rows}

    started = time.perf_counter()
    data = build_base_data()

    if batch == "day1":
        # load_day1 always truncates the OLTP tables, making the batch idempotent.
        load_day1(data)
        write_landing(
            "day1", data["customers"], data["promotions"],
            data["vendors"], data["fx_rates"],
        )
        summary = {
            "pos_transactions": len(data["pos_headers"]),
            "pos_items": len(data["pos_items"]),
            "ecom_orders": len(data["ecom_orders"]),
            "ecom_items": len(data["ecom_items"]),
            "inventory": len(data["inventory"]),
            "purchase_orders": len(data["po_headers"]),
            "purchase_order_items": len(data["po_items"]),
        }
    elif batch == "day2":
        changes = apply_day2_changes(data)
        sales = build_day2_sales(data)
        load_day2(data, changes, sales)
        write_landing(
            "day2", data["customers"], data["promotions"],
            data["vendors"], build_fx_rates(DAY2_DATE),
        )
        summary = {
            "pos_transactions": len(sales["pos_headers"]),
            "pos_items": len(sales["pos_items"]),
            "ecom_orders": len(sales["ecom_orders"]),
            "order_transitions": len(changes["order_transitions"]),
            "deleted_pos": len(changes["deleted_pos"]),
        }
    elif batch == "day3":
        apply_day2_changes(data)
        ids = current_oltp_max_ids()
        sales = build_day3_data(
            data,
            start_transaction_id=ids["transaction_id"],
            start_transaction_item_id=ids["transaction_item_id"],
            start_order_id=ids["order_id"],
            start_order_item_id=ids["order_item_id"],
        )
        load_day3(data, sales)
        write_landing(
            "day3", data["customers"], data["promotions"],
            data["vendors"], build_fx_rates(DAY3_DATE),
            extra_customers=sales["dirty_customers"],
        )
        summary = {
            "pos_transactions": len(sales["pos_headers"]),
            "pos_items": len(sales["pos_items"]),
            "ecom_orders": len(sales["ecom_orders"]),
            "dirty_customers": len(sales["dirty_customers"]),
        }
    elif batch == "day3b":
        apply_day2_changes(data)
        late_products, late_customers = build_late_masters(data)
        load_day3b(data, late_products)
        write_landing(
            "day3b", data["customers"], data["promotions"],
            data["vendors"], build_fx_rates(DAY3_DATE),
            extra_customers=late_customers,
        )
        summary = {
            "late_products": len(late_products),
            "late_customers": len(late_customers),
        }
    else:
        raise ValueError(f"Unknown batch: {batch}")

    elapsed = time.perf_counter() - started
    summary["elapsed_seconds"] = round(elapsed, 2)
    summary["batch"] = batch
    print(f"[{batch}] OK in {elapsed:.2f}s: {summary}")
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NovaRetail deterministic multi-day data generator")
    parser.add_argument("--batch", required=True, choices=["day1", "day2", "day3", "day3b", "perf_large"])
    parser.add_argument("--scale", default="default", choices=["default", "large"])
    args = parser.parse_args(argv)
    run_batch(args.batch, args.scale)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
