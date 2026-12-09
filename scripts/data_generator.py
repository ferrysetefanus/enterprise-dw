#!/usr/bin/env python3
"""NovaRetail deterministic multi-day source data generator.

Batches
-------
day1      90 historical days (2025-01-01 .. 2025-03-31), full initial load
day2      incremental 2025-04-01 + SCD changes, order progress, soft deletes
day3      dirty data, late-arriving dimensions/facts, reversal
day3b     official late master backfill (SKU-LATE-* / CUST-LATE-*)
perf_large  ~1,000,000 POS line items loaded through PostgreSQL COPY

The generator is 100% deterministic (seed = 42). It writes the OLTP database
and the four landing files documented in docs/ARCHITECTURE.md.

Usage:
    python scripts/data_generator.py --batch day1
    python scripts/data_generator.py --batch day2
    python scripts/data_generator.py --batch day3
    python scripts/data_generator.py --batch day3b
    python scripts/data_generator.py --batch perf_large --scale large
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Sequence

SEED = 42
ROOT = Path(__file__).resolve().parent.parent
LANDING_ROOT = ROOT / "data" / "landing"
INFRA_ENV = ROOT / "infra" / ".env"

DAY1_START = date(2025, 1, 1)
DAY1_END = date(2025, 3, 31)
DAY2_DATE = date(2025, 4, 1)
DAY3_DATE = date(2025, 4, 2)
DAY1_CUTOFF = datetime(2025, 3, 31, 23, 59, 0)

REGIONS = ["Java", "Sumatra", "Kalimantan", "Sulawesi"]
CITIES = {
    "Java": ["Jakarta", "Bandung", "Surabaya"],
    "Sumatra": ["Medan", "Palembang", "Padang"],
    "Kalimantan": ["Pontianak", "Balikpapan", "Banjarmasin"],
    "Sulawesi": ["Makassar", "Manado", "Palu"],
}
REGION_CITIES = [(region, city) for region in REGIONS for city in CITIES[region]]

FIRST_NAMES = [
    "Adi", "Budi", "Citra", "Dewi", "Eko", "Fajar", "Gita", "Hadi", "Indah",
    "Joko", "Kartika", "Lestari", "Made", "Nadia", "Oka", "Putri", "Rahmat",
    "Sari", "Taufik", "Umi", "Vina", "Wahyu", "Yanti", "Zaki", "Ayu", "Bagus",
]
LAST_NAMES = [
    "Santoso", "Wijaya", "Pratama", "Nugroho", "Saputra", "Hidayat", "Kusuma",
    "Maulana", "Permata", "Siregar", "Simanjuntak", "Halim", "Gunawan",
    "Rahmawati", "Firmansyah", "Utami", "Susanto", "Prabowo", "Lestari",
]

BRANDS = [
    "Nova", "Aurora", "Vertex", "Aero", "HomeChef", "Lumina", "Peak", "Orbit",
    "Sonic", "Urban", "Zenith", "Trail", "Nimbus", "Pulse", "Terra",
]

CHANNELS = ["POS", "WEB", "MOBILE", "MARKETPLACE"]
PAYMENT_METHODS = ["CASH", "CREDIT_CARD", "DEBIT_CARD", "E_WALLET", "QRIS"]
DELIVERY_TYPES = ["PICKUP", "STANDARD", "EXPRESS", "SAME_DAY"]
LOYALTY_TIERS = ["BRONZE", "SILVER", "GOLD", "PLATINUM"]
INCOME_TIERS = ["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]
RFM_SEGMENTS = ["CHAMPION", "LOYAL", "POTENTIAL", "AT_RISK", "HIBERNATING"]
SEGMENT_GROUPS = [
    "VIP", "TECH_LOVER", "FASHIONISTA", "HOME_CHEF", "SPORTS_ENTHUSIAST",
    "BARGAIN_HUNTER", "FAMILY",
]
VENDOR_COUNTRIES = [
    "Indonesia", "China", "Germany", "Japan", "USA", "Singapore", "Vietnam",
    "India", "South Korea", "Netherlands",
]
VENDOR_CURRENCIES = ["IDR", "USD", "EUR"]

# Exactly five products receive T2/T3/T6 changes on day2.
SCD_CHANGED_PRODUCT_IDS = [1, 21, 41, 61, 81]
SCD_NEW_CATEGORY_CODES = [
    "CAT-ELEC-COMP-LAP-GAM",
    "CAT-ELEC-COMP-ACC",
    "CAT-HOME-KITCHEN-APPL-LARGE",
    "CAT-SPORT-FIT-EQUIP-STRENGTH",
    "CAT-FASH-WOMEN-BAGS",
]
SCD_NEW_PRICE_TIERS = ["PREMIUM", "HIGH", "PREMIUM", "HIGH", "MEDIUM"]

# Exactly three products receive an SCD Type 1 typo correction on day2.
TYPO_PRODUCT_IDS = [2, 22, 42]
TYPO_CORRECTIONS = {
    2: ("Aurora Wireles Mouse", "Aurora Wireless Mouse"),
    22: ("Vertex Mechanicl Keyboard", "Vertex Mechanical Keyboard"),
    42: ("Nova Stainless Cookwear Set", "Nova Stainless Cookware Set"),
}

CITY_MOVER_IDS = list(range(1, 11))       # 10 customers move city on day2
TIER_UPGRADE_IDS = list(range(11, 36))    # 25 customers upgrade demographics
ZERO_SALES_PROMOTIONS = {"PROMO-014", "PROMO-015"}
REVERSAL_SOURCE_TRANSACTION_ID = 123

# Category tree: roots -> level 2 -> level 3 -> level 4 (max depth 4).
CATEGORY_TREE: list[tuple[str, str, str | None]] = [
    ("CAT-ELEC", "Electronics", None),
    ("CAT-ELEC-AUDIO", "Audio", "CAT-ELEC"),
    ("CAT-ELEC-AUDIO-HP", "Headphones", "CAT-ELEC-AUDIO"),
    ("CAT-ELEC-AUDIO-SPK", "Speakers", "CAT-ELEC-AUDIO"),
    ("CAT-ELEC-COMP", "Computers", "CAT-ELEC"),
    ("CAT-ELEC-COMP-LAP", "Laptops", "CAT-ELEC-COMP"),
    ("CAT-ELEC-COMP-LAP-GAM", "Gaming Laptops", "CAT-ELEC-COMP-LAP"),
    ("CAT-ELEC-COMP-LAP-BIZ", "Business Laptops", "CAT-ELEC-COMP-LAP"),
    ("CAT-ELEC-COMP-ACC", "Computer Accessories", "CAT-ELEC-COMP"),
    ("CAT-FASH", "Fashion", None),
    ("CAT-FASH-MEN", "Men Fashion", "CAT-FASH"),
    ("CAT-FASH-MEN-SHIRTS", "Men Shirts", "CAT-FASH-MEN"),
    ("CAT-FASH-MEN-PANTS", "Men Pants", "CAT-FASH-MEN"),
    ("CAT-FASH-WOMEN", "Women Fashion", "CAT-FASH"),
    ("CAT-FASH-WOMEN-DRESS", "Women Dresses", "CAT-FASH-WOMEN"),
    ("CAT-FASH-WOMEN-BAGS", "Women Bags", "CAT-FASH-WOMEN"),
    ("CAT-HOME", "Home & Living", None),
    ("CAT-HOME-KITCHEN", "Kitchen", "CAT-HOME"),
    ("CAT-HOME-KITCHEN-COOK", "Cookware", "CAT-HOME-KITCHEN"),
    ("CAT-HOME-KITCHEN-APPL", "Kitchen Appliances", "CAT-HOME-KITCHEN"),
    ("CAT-HOME-KITCHEN-APPL-SMALL", "Small Appliances", "CAT-HOME-KITCHEN-APPL"),
    ("CAT-HOME-KITCHEN-APPL-LARGE", "Large Appliances", "CAT-HOME-KITCHEN-APPL"),
    ("CAT-HOME-FURN", "Furniture", "CAT-HOME"),
    ("CAT-HOME-FURN-CHAIRS", "Chairs", "CAT-HOME-FURN"),
    ("CAT-HOME-FURN-TABLES", "Tables", "CAT-HOME-FURN"),
    ("CAT-SPORT", "Sports", None),
    ("CAT-SPORT-FIT", "Fitness", "CAT-SPORT"),
    ("CAT-SPORT-FIT-EQUIP", "Fitness Equipment", "CAT-SPORT-FIT"),
    ("CAT-SPORT-FIT-EQUIP-CARDIO", "Cardio Equipment", "CAT-SPORT-FIT-EQUIP"),
    ("CAT-SPORT-FIT-EQUIP-STRENGTH", "Strength Equipment", "CAT-SPORT-FIT-EQUIP"),
    ("CAT-SPORT-FIT-WEAR", "Fitness Apparel", "CAT-SPORT-FIT"),
    ("CAT-SPORT-OUT", "Outdoor", "CAT-SPORT"),
    ("CAT-SPORT-OUT-CAMP", "Camping Gear", "CAT-SPORT-OUT"),
    ("CAT-SPORT-OUT-BIKE", "Cycling", "CAT-SPORT-OUT"),
]

STORE_SPECS = [
    ("STR-001", "NovaRetail Jakarta Central", "POS", "Jakarta", "Java", "2021-03-15"),
    ("STR-002", "NovaRetail Bandung", "POS", "Bandung", "Java", "2021-08-01"),
    ("STR-003", "NovaRetail Medan", "POS", "Medan", "Sumatra", "2022-01-10"),
    ("STR-004", "NovaRetail Pontianak", "POS", "Pontianak", "Kalimantan", "2022-02-20"),
    ("STR-005", "NovaRetail Makassar", "POS", "Makassar", "Sulawesi", "2022-06-05"),
    ("STR-006", "NovaRetail Surabaya", "POS", "Surabaya", "Java", "2022-09-12"),
    ("STR-007", "NovaRetail Jakarta Warehouse", "Warehouse", "Jakarta", "Java", "2020-01-01"),
    ("STR-008", "NovaRetail Medan Warehouse", "Warehouse", "Medan", "Sumatra", "2020-05-01"),
    ("STR-009", "NovaRetail Makassar Warehouse", "Warehouse", "Makassar", "Sulawesi", "2021-01-15"),
    ("STR-010", "NovaRetail Balikpapan OnlineHub", "OnlineHub", "Balikpapan", "Kalimantan", "2022-11-01"),
    ("STR-011", "NovaRetail Palembang OnlineHub", "OnlineHub", "Palembang", "Sumatra", "2023-02-01"),
    ("STR-012", "NovaRetail Bandung OnlineHub", "OnlineHub", "Bandung", "Java", "2023-05-01"),
]
ROLE_SPECS = {
    "POS": ["Store Manager", "Cashier", "Cashier", "Cashier", "Fulfillment Staff"],
    "Warehouse": ["Warehouse Manager", "Buyer", "Buyer", "Fulfillment Staff", "Fulfillment Staff"],
    "OnlineHub": ["Hub Manager", "Fulfillment Staff", "Fulfillment Staff", "Customer Service", "Fulfillment Staff"],
}


def load_infra_env(path: Path = INFRA_ENV) -> None:
    """Load simple KEY=VALUE pairs from infra/.env without extra dependencies."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def connect_oltp():
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - user guidance
        raise RuntimeError(
            "psycopg is required. Run: python -m pip install -r scripts/requirements.txt"
        ) from exc

    return psycopg.connect(
        host=os.environ.get("OLTP_DB_HOST", "localhost"),
        port=int(os.environ.get("OLTP_PORT_HOST", "5433")),
        dbname=os.environ.get("OLTP_DB", "novaretail_oltp"),
        user=os.environ.get("OLTP_USER", "oltp_user"),
        password=os.environ.get("OLTP_PASSWORD", "oltp_pass"),
        connect_timeout=10,
    )


def rng_for(tag: int, batch: int = 1) -> random.Random:
    """Stable RNG per data domain and batch (seed 42)."""
    return random.Random(SEED + tag * 1009 + batch * 100_003)


def iso(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value.isoformat()


def age_band(birth_year: int, reference: date = DAY1_END) -> str:
    age = reference.year - birth_year
    if age < 25:
        return "18-24"
    if age < 35:
        return "25-34"
    if age < 45:
        return "35-44"
    if age < 55:
        return "45-54"
    if age < 65:
        return "55-64"
    return "65+"


# ---------------------------------------------------------------------------
# Master data builders
# ---------------------------------------------------------------------------
def build_categories() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ids: dict[str, int] = {}
    for index, (code, name, parent) in enumerate(CATEGORY_TREE, start=1):
        ids[code] = index
        rows.append(
            {
                "category_id": index,
                "category_code": code,
                "category_name": name,
                "parent_category_id": ids[parent] if parent else None,
                "updated_at": DAY1_CUTOFF,
            }
        )
    return rows


def leaf_category_codes() -> list[str]:
    parents = {parent for _, _, parent in CATEGORY_TREE if parent}
    return [code for code, _, _ in CATEGORY_TREE if code not in parents]


def build_stores() -> list[dict[str, Any]]:
    manager_rng = rng_for(1)
    rows = []
    for index, (code, name, store_type, city, region, open_date) in enumerate(
        STORE_SPECS, start=1
    ):
        first = manager_rng.choice(FIRST_NAMES)
        last = manager_rng.choice(LAST_NAMES)
        rows.append(
            {
                "store_id": index,
                "store_code": code,
                "store_name": name,
                "store_type": store_type,
                "city": city,
                "region": region,
                "manager_name": f"{first} {last}",
                "open_date": date.fromisoformat(open_date),
                "updated_at": DAY1_CUTOFF,
            }
        )
    return rows


def build_employees(stores: list[dict[str, Any]]) -> list[dict[str, Any]]:
    emp_rng = rng_for(2)
    rows: list[dict[str, Any]] = []
    employee_id = 1
    for store in stores:
        for role in ROLE_SPECS[store["store_type"]]:
            first = emp_rng.choice(FIRST_NAMES)
            last = emp_rng.choice(LAST_NAMES)
            hire_year = emp_rng.randint(2019, 2024)
            rows.append(
                {
                    "employee_id": employee_id,
                    "employee_code": f"EMP-{employee_id:04d}",
                    "full_name": f"{first} {last}",
                    "role_title": role,
                    "store_id": store["store_id"],
                    "hire_date": date(hire_year, emp_rng.randint(1, 12), emp_rng.randint(1, 28)),
                    "is_active": True,
                    "updated_at": DAY1_CUTOFF,
                }
            )
            employee_id += 1
    return rows


def build_products(categories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prod_rng = rng_for(3)
    leaves = leaf_category_codes()
    category_ids = {row["category_code"]: row["category_id"] for row in categories}
    products: list[dict[str, Any]] = []

    for index in range(1, 151):
        category_code = leaves[(index - 1) % len(leaves)]
        leaf_name = next(
            name for code, name, _ in CATEGORY_TREE if code == category_code
        )
        brand = prod_rng.choice(BRANDS)
        model = 100 + index
        name = f"{brand} {leaf_name} {model}"
        if index in TYPO_CORRECTIONS:
            name = TYPO_CORRECTIONS[index][0]
        unit_cost = round(prod_rng.uniform(20_000, 2_000_000), 2)
        markup = prod_rng.uniform(1.35, 1.65)
        unit_price = round(unit_cost * markup, 2)
        if unit_price < 150_000:
            tier = "LOW"
        elif unit_price < 500_000:
            tier = "MEDIUM"
        elif unit_price < 1_500_000:
            tier = "HIGH"
        else:
            tier = "PREMIUM"
        launch_year = prod_rng.choice([2023, 2024])
        products.append(
            {
                "product_id": index,
                "sku_code": f"SKU-{index:04d}",
                "product_name": name,
                "brand": brand,
                "category_id": category_ids[category_code],
                "category_code": category_code,
                "unit_cost": unit_cost,
                "unit_price": unit_price,
                "price_tier": tier,
                "launch_date": date(launch_year, prod_rng.randint(1, 12), prod_rng.randint(1, 28)),
                "is_active": True,
                "updated_at": DAY1_CUTOFF,
            }
        )
    return products


def build_customers() -> list[dict[str, Any]]:
    cust_rng = rng_for(4)
    customers: list[dict[str, Any]] = []
    for index in range(1, 501):
        first = FIRST_NAMES[(index * 7) % len(FIRST_NAMES)]
        last = LAST_NAMES[(index * 11) % len(LAST_NAMES)]
        region, city = REGION_CITIES[(index - 1) % len(REGION_CITIES)]
        birth_year = cust_rng.randint(1955, 2005)
        groups = cust_rng.sample(
            SEGMENT_GROUPS, k=cust_rng.choice([1, 1, 2, 2, 3])
        )
        customers.append(
            {
                "customer_code": f"CUST-{index:04d}",
                "full_name": f"{first} {last}",
                "email": f"{first.lower()}.{last.lower()}{index:03d}@example.com",
                "city": city,
                "region": region,
                "birth_year": birth_year,
                "age_band": age_band(birth_year),
                "income_tier": cust_rng.choice(INCOME_TIERS),
                "loyalty_tier": cust_rng.choice(LOYALTY_TIERS),
                "rfm_segment": cust_rng.choice(RFM_SEGMENTS),
                "segment_groups": "|".join(groups),
                "registration_date": date(2023, 1, 1) + timedelta(days=cust_rng.randint(0, 720)),
                "updated_at": DAY1_CUTOFF,
            }
        )
    return customers


def customers_for_day(day: int) -> list[dict[str, Any]]:
    customers = build_customers()
    # Keep the 25 day2 upgrade candidates below the top tier so the
    # mini-dimension change is guaranteed to be observable.
    for customer_number in TIER_UPGRADE_IDS:
        customer = customers[customer_number - 1]
        if customer["loyalty_tier"] == "PLATINUM":
            customer["loyalty_tier"] = "GOLD"
        if customer["income_tier"] == "VERY_HIGH":
            customer["income_tier"] = "HIGH"
    if day < 2:
        return customers

    for customer_number in CITY_MOVER_IDS:
        customer = customers[customer_number - 1]
        candidates = [pair for pair in REGION_CITIES if pair[1] != customer["city"]]
        region, city = candidates[(customer_number * 3) % len(candidates)]
        customer["region"] = region
        customer["city"] = city
        customer["updated_at"] = datetime(2025, 4, 1, 9, 0, 0)

    for customer_number in TIER_UPGRADE_IDS:
        customer = customers[customer_number - 1]
        tier_index = LOYALTY_TIERS.index(customer["loyalty_tier"])
        customer["loyalty_tier"] = LOYALTY_TIERS[min(tier_index + 1, len(LOYALTY_TIERS) - 1)]
        income_index = INCOME_TIERS.index(customer["income_tier"])
        customer["income_tier"] = INCOME_TIERS[min(income_index + 1, len(INCOME_TIERS) - 1)]
        customer["updated_at"] = datetime(2025, 4, 1, 9, 15, 0)
    return customers


def build_promotions() -> list[dict[str, Any]]:
    promo_rng = rng_for(5)
    skus = [f"SKU-{index:04d}" for index in range(1, 151)]
    stores = [spec[0] for spec in STORE_SPECS]
    promos = []
    for index in range(1, 16):
        start = date(2025, 1, 1) + timedelta(days=(index - 1) * 5)
        end = start + timedelta(days=30)
        eligible = skus[((index - 1) * 10) % 140: ((index - 1) * 10) % 140 + 25]
        if not eligible:
            eligible = skus[:25]
        promos.append(
            {
                "promotion_code": f"PROMO-{index:03d}",
                "promotion_name": f"NovaRetail Campaign {index:02d}",
                "promo_type": promo_rng.choice(["PERCENTAGE", "FIXED_AMOUNT", "BUNDLE", "BOGO"]),
                "discount_pct": promo_rng.choice([5, 10, 15, 20, 25]),
                "start_date": start,
                "end_date": end,
                "eligible_skus": "|".join(eligible),
                "eligible_stores": "|".join(
                    stores[0 : 4 + (index % 9)]
                ),
                "updated_at": DAY1_CUTOFF,
            }
        )
    return promos


def build_vendors() -> list[dict[str, Any]]:
    vendor_rng = rng_for(6)
    vendors = []
    for index in range(1, 21):
        countries = VENDOR_COUNTRIES
        vendors.append(
            {
                "vendor_code": f"VND-{index:03d}",
                "vendor_name": f"{vendor_rng.choice(BRANDS)} Trading {index:02d}",
                "country": countries[(index - 1) % len(countries)],
                "payment_terms_days": vendor_rng.choice([30, 45, 60, 90]),
                "preferred_currency": VENDOR_CURRENCIES[(index - 1) % len(VENDOR_CURRENCIES)],
                "rating_tier": vendor_rng.choice(["A", "B", "C"]),
                "updated_at": DAY1_CUTOFF,
            }
        )
    return vendors


def build_fx_rates(start: date, end: date) -> list[dict[str, Any]]:
    rows = []
    day_count = (end - start).days
    for offset in range(day_count + 1):
        rate_date = start + timedelta(days=offset)
        rows.extend(
            [
                {
                    "rate_date": rate_date,
                    "from_currency": "IDR",
                    "to_currency": "USD",
                    "exchange_rate": round(0.0000625 + (offset % 17) * 0.0000001, 10),
                },
                {
                    "rate_date": rate_date,
                    "from_currency": "EUR",
                    "to_currency": "USD",
                    "exchange_rate": round(1.075 + (offset % 13) * 0.002, 6),
                },
                {
                    "rate_date": rate_date,
                    "from_currency": "USD",
                    "to_currency": "USD",
                    "exchange_rate": 1.0,
                },
            ]
        )
    return rows


def build_late_products(categories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    category_ids = {row["category_code"]: row["category_id"] for row in categories}
    return [
        {
            "product_id": 151,
            "sku_code": "SKU-LATE-001",
            "product_name": "Late Arrival Smart Watch",
            "brand": "Nova",
            "category_id": category_ids["CAT-ELEC-COMP-ACC"],
            "category_code": "CAT-ELEC-COMP-ACC",
            "unit_cost": 750_000.0,
            "unit_price": 1_250_000.0,
            "price_tier": "PREMIUM",
            "launch_date": DAY3_DATE,
            "is_active": True,
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        },
        {
            "product_id": 152,
            "sku_code": "SKU-LATE-002",
            "product_name": "Late Arrival Running Shoes",
            "brand": "Aero",
            "category_id": category_ids["CAT-SPORT-FIT-WEAR"],
            "category_code": "CAT-SPORT-FIT-WEAR",
            "unit_cost": 420_000.0,
            "unit_price": 799_000.0,
            "price_tier": "HIGH",
            "launch_date": DAY3_DATE,
            "is_active": True,
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        },
        {
            "product_id": 153,
            "sku_code": "SKU-LATE-003",
            "product_name": "Late Arrival Coffee Maker",
            "brand": "HomeChef",
            "category_id": category_ids["CAT-HOME-KITCHEN-APPL-SMALL"],
            "category_code": "CAT-HOME-KITCHEN-APPL-SMALL",
            "unit_cost": 350_000.0,
            "unit_price": 599_000.0,
            "price_tier": "MEDIUM",
            "launch_date": DAY3_DATE,
            "is_active": True,
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        },
    ]


def build_late_customers() -> list[dict[str, Any]]:
    return [
        {
            "customer_code": "CUST-LATE-001",
            "full_name": "Late Arrival One",
            "email": "late.arrival.one@example.com",
            "city": "Jakarta",
            "region": "Java",
            "birth_year": 1990,
            "age_band": "35-44",
            "income_tier": "HIGH",
            "loyalty_tier": "GOLD",
            "rfm_segment": "POTENTIAL",
            "segment_groups": "VIP|TECH_LOVER",
            "registration_date": date(2024, 6, 1),
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        },
        {
            "customer_code": "CUST-LATE-002",
            "full_name": "Late Arrival Two",
            "email": "late.arrival.two@example.com",
            "city": "Bandung",
            "region": "Java",
            "birth_year": 1985,
            "age_band": "35-44",
            "income_tier": "VERY_HIGH",
            "loyalty_tier": "PLATINUM",
            "rfm_segment": "CHAMPION",
            "segment_groups": "VIP|FAMILY",
            "registration_date": date(2024, 8, 15),
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        },
    ]


# ---------------------------------------------------------------------------
# Transaction builders
# ---------------------------------------------------------------------------
def choose_promotion(
    promotions: Sequence[dict[str, Any]], sku_code: str, tx_date: date, rng: random.Random
) -> dict[str, Any] | None:
    candidates = [
        promo
        for promo in promotions
        if promo["promotion_code"] not in ZERO_SALES_PROMOTIONS
        and promo["start_date"] <= tx_date <= promo["end_date"]
        and sku_code in promo["eligible_skus"].split("|")
    ]
    return rng.choice(candidates) if candidates else None


def make_pos_transaction(
    *,
    transaction_id: int,
    transaction_number: str,
    transaction_ts: datetime,
    store: dict[str, Any],
    employee_id: int | None,
    customer_code: str,
    channel: str,
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
    rng: random.Random,
    receipt_type: str = "SALE",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    header = {
        "transaction_id": transaction_id,
        "transaction_number": transaction_number,
        "transaction_ts": transaction_ts,
        "store_id": store["store_id"],
        "customer_code": customer_code,
        "employee_id": employee_id,
        "channel_code": channel,
        "payment_method": rng.choice(PAYMENT_METHODS),
        "delivery_type": rng.choice(DELIVERY_TYPES),
        "is_gift_wrapped": rng.random() < 0.08,
        "receipt_type": receipt_type,
        "is_deleted": False,
        "updated_at": transaction_ts + timedelta(hours=1),
    }
    items = []
    for line_number in (1, 2, 3):
        product = products[(transaction_id * 13 + line_number * 17) % len(products)]
        quantity = rng.randint(1, 5)
        unit_price = float(product["unit_price"])
        promo = choose_promotion(promotions, product["sku_code"], transaction_ts.date(), rng)
        discount = round(quantity * unit_price * (promo["discount_pct"] / 100), 2) if promo else 0.0
        items.append(
            {
                "transaction_id": transaction_id,
                "line_number": line_number,
                "sku_code": product["sku_code"],
                "promotion_code": promo["promotion_code"] if promo else None,
                "quantity": quantity,
                "unit_price": unit_price,
                "discount_amount": discount,
                "updated_at": header["updated_at"],
            }
        )
    return header, items


def build_day1_pos(
    stores: Sequence[dict[str, Any]],
    employees: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = rng_for(7)
    selling_stores = [store for store in stores if store["store_type"] in ("POS", "OnlineHub")]
    cashiers_by_store: dict[int, list[int]] = {}
    for employee in employees:
        if employee["role_title"] in ("Cashier", "Fulfillment Staff", "Customer Service"):
            cashiers_by_store.setdefault(employee["store_id"], []).append(employee["employee_id"])

    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    for sequence in range(1, 7001):
        day_offset = (sequence - 1) % 90
        tx_date = DAY1_START + timedelta(days=day_offset)
        tx_ts = datetime.combine(tx_date, datetime.min.time()) + timedelta(
            hours=8, minutes=(sequence * 37) % 720
        )
        store = selling_stores[(sequence * 7 + day_offset) % len(selling_stores)]
        employee_ids = cashiers_by_store.get(store["store_id"], [])
        employee_id = employee_ids[(sequence * 3) % len(employee_ids)] if employee_ids else None
        if store["store_type"] == "POS":
            channel = "POS"
        else:
            channel = CHANNELS[(sequence % 3) + 1]
        customer_code = f"CUST-{((sequence * 11) % 500) + 1:04d}"
        header, line_items = make_pos_transaction(
            transaction_id=sequence,
            transaction_number=f"POS-{sequence:07d}",
            transaction_ts=tx_ts,
            store=store,
            employee_id=employee_id,
            customer_code=customer_code,
            channel=channel,
            products=products,
            promotions=promotions,
            rng=rng,
        )
        headers.append(header)
        items.extend(line_items)
    return headers, items


def build_delta_pos(
    *,
    batch: str,
    stores: Sequence[dict[str, Any]],
    employees: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = rng_for(8, batch=2 if batch == "day2" else 3)
    selling_stores = [store for store in stores if store["store_type"] in ("POS", "OnlineHub")]
    cashiers_by_store: dict[int, list[int]] = {}
    for employee in employees:
        if employee["role_title"] in ("Cashier", "Fulfillment Staff", "Customer Service"):
            cashiers_by_store.setdefault(employee["store_id"], []).append(employee["employee_id"])

    if batch == "day2":
        start_id, count, business_date = 7001, 78, DAY2_DATE
    else:
        start_id, count, business_date = 8001, 80, DAY3_DATE

    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    for offset in range(count):
        sequence = start_id + offset
        tx_ts = datetime.combine(business_date, datetime.min.time()) + timedelta(
            hours=8, minutes=(sequence * 29) % 720
        )
        store = selling_stores[(sequence * 5) % len(selling_stores)]
        employee_ids = cashiers_by_store.get(store["store_id"], [])
        employee_id = employee_ids[(sequence * 3) % len(employee_ids)] if employee_ids else None
        channel = "POS" if store["store_type"] == "POS" else CHANNELS[(sequence % 3) + 1]
        customer_code = f"CUST-{((sequence * 13) % 500) + 1:04d}"
        header, line_items = make_pos_transaction(
            transaction_id=sequence,
            transaction_number=f"POS-{sequence:07d}",
            transaction_ts=tx_ts,
            store=store,
            employee_id=employee_id,
            customer_code=customer_code,
            channel=channel,
            products=products,
            promotions=promotions,
            rng=rng,
        )
        headers.append(header)
        items.extend(line_items)
    return headers, items


def build_day3_dirty_pos(
    stores: Sequence[dict[str, Any]], products: Sequence[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    valid_store = next(store for store in stores if store["store_type"] == "POS")
    for offset in range(15):
        transaction_id = 8101 + offset
        kind = offset // 5  # 0 null sku, 1 bad price, 2 orphan store
        tx_ts = datetime(2025, 4, 2, 10, offset, 0)
        store_id = 9999 if kind == 2 else valid_store["store_id"]
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"POS-{transaction_id:07d}",
            "transaction_ts": tx_ts,
            "store_id": store_id,
            "customer_code": f"CUST-{(offset + 1) * 17:04d}",
            "employee_id": None if kind == 2 else None,
            "channel_code": "POS",
            "payment_method": "CASH",
            "delivery_type": "PICKUP",
            "is_gift_wrapped": False,
            "receipt_type": "SALE",
            "is_deleted": False,
            "updated_at": tx_ts + timedelta(minutes=30),
        }
        product = products[offset % len(products)]
        sku = None if kind == 0 else product["sku_code"]
        unit_price = -5.0 if kind == 1 else float(product["unit_price"])
        items.append(
            {
                "transaction_id": transaction_id,
                "line_number": 1,
                "sku_code": sku,
                "promotion_code": None,
                "quantity": 1,
                "unit_price": unit_price,
                "discount_amount": 0.0,
                "updated_at": header["updated_at"],
            }
        )
        headers.append(header)
    return headers, items


def build_day3_late_pos(
    stores: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    late_products: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    valid_store = next(store for store in stores if store["store_type"] == "POS")

    # 3 late SKU transactions
    for offset in range(3):
        transaction_id = 8201 + offset
        tx_ts = datetime(2025, 4, 2, 11, offset * 5, 0)
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"POS-{transaction_id:07d}",
            "transaction_ts": tx_ts,
            "store_id": valid_store["store_id"],
            "customer_code": f"CUST-{((offset + 1) * 73):04d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "E_WALLET",
            "delivery_type": "PICKUP",
            "is_gift_wrapped": False,
            "receipt_type": "SALE",
            "is_deleted": False,
            "updated_at": tx_ts + timedelta(minutes=20),
        }
        product = late_products[offset]
        items.append(
            {
                "transaction_id": transaction_id,
                "line_number": 1,
                "sku_code": product["sku_code"],
                "promotion_code": None,
                "quantity": 2,
                "unit_price": product["unit_price"],
                "discount_amount": 0.0,
                "updated_at": header["updated_at"],
            }
        )
        headers.append(header)

    # 2 late customer transactions (known SKU, unknown customer master)
    for offset in range(2):
        transaction_id = 8211 + offset
        tx_ts = datetime(2025, 4, 2, 11, 30 + offset, 0)
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"POS-{transaction_id:07d}",
            "transaction_ts": tx_ts,
            "store_id": valid_store["store_id"],
            "customer_code": f"CUST-LATE-{offset + 1:03d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "CREDIT_CARD",
            "delivery_type": "STANDARD",
            "is_gift_wrapped": False,
            "receipt_type": "SALE",
            "is_deleted": False,
            "updated_at": tx_ts + timedelta(minutes=20),
        }
        product = products[offset]
        items.append(
            {
                "transaction_id": transaction_id,
                "line_number": 1,
                "sku_code": product["sku_code"],
                "promotion_code": None,
                "quantity": 1,
                "unit_price": product["unit_price"],
                "discount_amount": 0.0,
                "updated_at": header["updated_at"],
            }
        )
        headers.append(header)

    # 5 late-arriving facts dated 2025-03-15 for the SCD-changed products
    for offset in range(5):
        transaction_id = 8221 + offset
        tx_ts = datetime(2025, 3, 15, 9, 10 + offset, 0)
        changed_product = products[SCD_CHANGED_PRODUCT_IDS[offset] - 1]
        header = {
            "transaction_id": transaction_id,
            "transaction_number": f"POS-{transaction_id:07d}",
            "transaction_ts": tx_ts,
            "store_id": valid_store["store_id"],
            "customer_code": f"CUST-{((offset + 5) * 41):04d}",
            "employee_id": None,
            "channel_code": "POS",
            "payment_method": "DEBIT_CARD",
            "delivery_type": "PICKUP",
            "is_gift_wrapped": False,
            "receipt_type": "SALE",
            "is_deleted": False,
            # Arrived in the day3 batch, but business date is historical.
            "updated_at": datetime(2025, 4, 2, 12, 0, 0),
        }
        items.append(
            {
                "transaction_id": transaction_id,
                "line_number": 1,
                "sku_code": changed_product["sku_code"],
                "promotion_code": None,
                "quantity": 2,
                "unit_price": changed_product["unit_price"],
                "discount_amount": 0.0,
                "updated_at": header["updated_at"],
            }
        )
        headers.append(header)
    return headers, items


def build_day1_ecom(
    customers: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = rng_for(9)
    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    item_id = 1
    for order_id in range(1, 1501):
        day_offset = (order_id - 1) % 90
        order_date = DAY1_START + timedelta(days=day_offset)
        order_ts = datetime.combine(order_date, datetime.min.time()) + timedelta(
            hours=7, minutes=(order_id * 19) % 780
        )
        status_slot = order_id % 20
        if status_slot <= 10:
            status = "DELIVERED"
        elif status_slot <= 12:
            status = "RETURNED"
        elif status_slot <= 14:
            status = "SHIPPED"
        elif status_slot <= 16:
            status = "PACKED"
        elif status_slot <= 18:
            status = "PAID"
        else:
            status = "ORDERED"

        paid_ts = order_ts + timedelta(hours=1) if status != "ORDERED" else None
        packed_ts = paid_ts + timedelta(days=1) if paid_ts and status not in ("PAID",) else None
        shipped_ts = packed_ts + timedelta(days=1) if packed_ts and status in ("SHIPPED", "DELIVERED", "RETURNED") else None
        delivered_ts = shipped_ts + timedelta(days=2) if shipped_ts and status in ("DELIVERED", "RETURNED") else None
        returned_ts = delivered_ts + timedelta(days=2) if delivered_ts and status == "RETURNED" else None

        # Keep day1 milestones inside the historic load window. Orders near the
        # end of March simply remain earlier in the fulfilment lifecycle.
        milestones = [ts for ts in (paid_ts, packed_ts, shipped_ts, delivered_ts, returned_ts) if ts]
        if any(ts > DAY1_CUTOFF for ts in milestones):
            status = "ORDERED"
            paid_ts = packed_ts = shipped_ts = delivered_ts = returned_ts = None

        last_ts = max(
            [ts for ts in (paid_ts, packed_ts, shipped_ts, delivered_ts, returned_ts) if ts],
            default=order_ts,
        )
        customer = customers[(order_id * 17) % len(customers)]
        promo = choose_promotion(
            promotions,
            products[(order_id * 23) % len(products)]["sku_code"],
            order_date,
            rng,
        )
        headers.append(
            {
                "order_id": order_id,
                "order_number": f"ECOM-{order_id:07d}",
                "customer_code": customer["customer_code"],
                "channel_code": CHANNELS[(order_id % 3) + 1],
                "promotion_code": promo["promotion_code"] if promo else None,
                "order_ts": order_ts,
                "paid_ts": paid_ts,
                "packed_ts": packed_ts,
                "shipped_ts": shipped_ts,
                "delivered_ts": delivered_ts,
                "returned_ts": returned_ts,
                "order_status": status,
                "updated_at": last_ts + timedelta(minutes=30),
            }
        )

        line_count = 3 if order_id <= 1000 else 2
        for line_number in range(1, line_count + 1):
            product = products[(order_id * 29 + line_number * 7) % len(products)]
            quantity = rng.randint(1, 3)
            unit_price = float(product["unit_price"])
            promo_line = choose_promotion(promotions, product["sku_code"], order_date, rng)
            discount = (
                round(quantity * unit_price * (promo_line["discount_pct"] / 100), 2)
                if promo_line
                else 0.0
            )
            items.append(
                {
                    "order_item_id": item_id,
                    "order_id": order_id,
                    "line_number": line_number,
                    "sku_code": product["sku_code"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount_amount": discount,
                    "updated_at": last_ts + timedelta(minutes=30),
                }
            )
            item_id += 1
    return headers, items


def build_delta_ecom(
    *,
    batch: str,
    customers: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    promotions: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = rng_for(10, batch=2 if batch == "day2" else 3)
    if batch == "day2":
        start_id, count, business_date = 1501, 17, DAY2_DATE
        start_item_id = 4001
    else:
        start_id, count, business_date = 1518, 17, DAY3_DATE
        start_item_id = 4035

    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    item_id = start_item_id
    for offset in range(count):
        order_id = start_id + offset
        order_ts = datetime.combine(business_date, datetime.min.time()) + timedelta(
            hours=8, minutes=(order_id * 23) % 600
        )
        status = "PAID" if offset % 2 == 0 else "PACKED"
        paid_ts = order_ts + timedelta(minutes=25)
        packed_ts = paid_ts + timedelta(hours=2) if status == "PACKED" else None
        customer = customers[(order_id * 19) % len(customers)]
        headers.append(
            {
                "order_id": order_id,
                "order_number": f"ECOM-{order_id:07d}",
                "customer_code": customer["customer_code"],
                "channel_code": CHANNELS[(order_id % 3) + 1],
                "promotion_code": None,
                "order_ts": order_ts,
                "paid_ts": paid_ts,
                "packed_ts": packed_ts,
                "shipped_ts": None,
                "delivered_ts": None,
                "returned_ts": None,
                "order_status": status,
                "updated_at": (packed_ts or paid_ts) + timedelta(minutes=10),
            }
        )
        for line_number in (1, 2):
            product = products[(order_id * 31 + line_number * 11) % len(products)]
            quantity = rng.randint(1, 2)
            unit_price = float(product["unit_price"])
            items.append(
                {
                    "order_item_id": item_id,
                    "order_id": order_id,
                    "line_number": line_number,
                    "sku_code": product["sku_code"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount_amount": 0.0,
                    "updated_at": headers[-1]["updated_at"],
                }
            )
            item_id += 1
    return headers, items


def build_reversal(
    original: dict[str, Any] | None,
    products: Sequence[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    transaction_id = 8231
    tx_ts = datetime(2025, 4, 2, 14, 0, 0)
    original_quantity = int(original["quantity"]) if original else 2
    original_price = float(original["unit_price"]) if original else float(products[0]["unit_price"])
    corrected_price = round(original_price * 1.1, 2)
    store_id = int(original["store_id"]) if original else 1
    customer_code = str(original["customer_code"]) if original else "CUST-0001"
    sku_code = str(original["sku_code"]) if original else products[0]["sku_code"]
    header = {
        "transaction_id": transaction_id,
        "transaction_number": f"POS-{transaction_id:07d}",
        "transaction_ts": tx_ts,
        "store_id": store_id,
        "customer_code": customer_code,
        "employee_id": None,
        "channel_code": "POS",
        "payment_method": "CREDIT_CARD",
        "delivery_type": "PICKUP",
        "is_gift_wrapped": False,
        "receipt_type": "RETURN",
        "is_deleted": False,
        "updated_at": tx_ts + timedelta(minutes=30),
    }
    items = [
        {
            "transaction_id": transaction_id,
            "line_number": 1,
            "sku_code": sku_code,
            "promotion_code": None,
            "quantity": -original_quantity,
            "unit_price": original_price,
            "discount_amount": 0.0,
            "updated_at": header["updated_at"],
        },
        {
            "transaction_id": transaction_id,
            "line_number": 2,
            "sku_code": sku_code,
            "promotion_code": None,
            "quantity": original_quantity,
            "unit_price": corrected_price,
            "discount_amount": 0.0,
            "updated_at": header["updated_at"],
        },
    ]
    return header, items


def build_inventory(
    stores: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    days: Sequence[date],
    batch_tag: int = 1,
) -> list[dict[str, Any]]:
    rng = rng_for(11, batch=batch_tag)
    rows = []
    for business_date in days:
        for store in stores:
            selected = rng.sample(list(products), k=10)
            for product in selected:
                qty_on_hand = rng.randint(0, 450)
                qty_reserved = rng.randint(0, max(0, qty_on_hand // 3))
                rows.append(
                    {
                        "snapshot_date": business_date,
                        "store_id": store["store_id"],
                        "product_id": product["product_id"],
                        "qty_on_hand": qty_on_hand,
                        "qty_reserved": qty_reserved,
                        "unit_cost": product["unit_cost"],
                        "reorder_point": rng.randint(20, 120),
                        "updated_at": datetime.combine(
                            business_date, datetime.min.time()
                        ) + timedelta(hours=23),
                    }
                )
    return rows


def build_purchase_orders(
    stores: Sequence[dict[str, Any]],
    employees: Sequence[dict[str, Any]],
    products: Sequence[dict[str, Any]],
    vendors: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = rng_for(12)
    warehouses = [store for store in stores if store["store_type"] == "Warehouse"]
    buyers_by_store: dict[int, list[int]] = {}
    for employee in employees:
        if employee["role_title"] == "Buyer":
            buyers_by_store.setdefault(employee["store_id"], []).append(employee["employee_id"])

    headers: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    po_item_id = 1
    for po_id in range(1, 601):
        po_date = DAY1_START + timedelta(days=(po_id - 1) % 90)
        expected = po_date + timedelta(days=rng.randint(7, 30))
        warehouse = warehouses[(po_id - 1) % len(warehouses)]
        buyer_ids = buyers_by_store.get(warehouse["store_id"], [])
        currency = VENDOR_CURRENCIES[(po_id - 1) % len(VENDOR_CURRENCIES)]
        status = ["RECEIVED", "RECEIVED", "PARTIAL", "OPEN", "CANCELLED"][(po_id - 1) % 5]
        headers.append(
            {
                "po_id": po_id,
                "po_number": f"PO-{po_id:06d}",
                "vendor_code": vendors[(po_id - 1) % len(vendors)]["vendor_code"],
                "warehouse_store_id": warehouse["store_id"],
                "buyer_employee_id": buyer_ids[po_id % len(buyer_ids)] if buyer_ids else None,
                "po_date": po_date,
                "expected_delivery_date": expected,
                "currency_code": currency,
                "header_freight_amount": round(rng.uniform(250_000, 4_500_000), 2),
                "po_status": status,
                "updated_at": DAY1_CUTOFF,
            }
        )
        for line_number in (1, 2):
            product = products[(po_id * 17 + line_number * 13) % len(products)]
            ordered_qty = rng.randint(10, 120)
            if status == "RECEIVED":
                received_qty = ordered_qty
            elif status == "PARTIAL":
                received_qty = ordered_qty // 2
            else:
                received_qty = 0
            if currency == "IDR":
                unit_cost_local = product["unit_cost"]
            elif currency == "USD":
                unit_cost_local = round(product["unit_cost"] / 16_000, 2)
            else:
                unit_cost_local = round(product["unit_cost"] / 17_500, 2)
            items.append(
                {
                    "po_item_id": po_item_id,
                    "po_id": po_id,
                    "line_number": line_number,
                    "sku_code": product["sku_code"],
                    "ordered_qty": ordered_qty,
                    "received_qty": received_qty,
                    "unit_cost_local": unit_cost_local,
                    "updated_at": DAY1_CUTOFF,
                }
            )
            po_item_id += 1
    return headers, items


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def truncate_oltp(cur) -> None:
    cur.execute(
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


def insert_rows(cur, table: str, columns: Sequence[str], rows: Iterable[dict[str, Any]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    placeholders = ", ".join(["%s"] * len(columns))
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    cur.executemany(sql, [tuple(row[column] for column in columns) for row in rows])
    return len(rows)


def upsert_rows(
    cur,
    table: str,
    columns: Sequence[str],
    conflict_columns: Sequence[str],
    rows: Iterable[dict[str, Any]],
    update_columns: Sequence[str] | None = None,
) -> int:
    rows = list(rows)
    if not rows:
        return 0
    placeholders = ", ".join(["%s"] * len(columns))
    conflict = ", ".join(conflict_columns)
    updates = update_columns or [column for column in columns if column not in conflict_columns]
    assignments = ", ".join(f"{column} = EXCLUDED.{column}" for column in updates)
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict}) DO UPDATE SET {assignments}"
    )
    cur.executemany(sql, [tuple(row[column] for column in columns) for row in rows])
    return len(rows)


def reset_sequences(cur) -> None:
    for table, column in [
        ("categories", "category_id"),
        ("products", "product_id"),
        ("stores", "store_id"),
        ("employees", "employee_id"),
        ("pos_transactions", "transaction_id"),
        ("pos_transaction_items", "transaction_item_id"),
        ("ecom_orders", "order_id"),
        ("ecom_order_items", "order_item_id"),
        ("purchase_orders", "po_id"),
        ("purchase_order_items", "po_item_id"),
    ]:
        cur.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), "
            f"COALESCE((SELECT MAX({column}) FROM {table}), 1), true)"
        )


POS_COLUMNS = [
    "transaction_id", "transaction_number", "transaction_ts", "store_id",
    "customer_code", "employee_id", "channel_code", "payment_method",
    "delivery_type", "is_gift_wrapped", "receipt_type", "is_deleted", "updated_at",
]
POS_ITEM_COLUMNS = [
    "transaction_id", "line_number", "sku_code", "promotion_code", "quantity",
    "unit_price", "discount_amount", "updated_at",
]
ECOM_COLUMNS = [
    "order_id", "order_number", "customer_code", "channel_code", "promotion_code",
    "order_ts", "paid_ts", "packed_ts", "shipped_ts", "delivered_ts",
    "returned_ts", "order_status", "updated_at",
]
ECOM_ITEM_COLUMNS = [
    "order_item_id", "order_id", "line_number", "sku_code", "quantity",
    "unit_price", "discount_amount", "updated_at",
]


def load_master(cur, categories, stores, employees, products) -> None:
    insert_rows(
        cur, "categories",
        ["category_id", "category_code", "category_name", "parent_category_id", "updated_at"],
        categories,
    )
    insert_rows(
        cur, "stores",
        ["store_id", "store_code", "store_name", "store_type", "city", "region",
         "manager_name", "open_date", "updated_at"],
        stores,
    )
    insert_rows(
        cur, "employees",
        ["employee_id", "employee_code", "full_name", "role_title", "store_id",
         "hire_date", "is_active", "updated_at"],
        employees,
    )
    insert_rows(
        cur, "products",
        ["product_id", "sku_code", "product_name", "brand", "category_id",
         "unit_cost", "unit_price", "price_tier", "launch_date", "is_active", "updated_at"],
        products,
    )


def write_csv(path: Path, rows: Sequence[dict[str, Any]], columns: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow({column: iso(row[column]) if isinstance(row.get(column), (date, datetime)) else row.get(column) for column in columns})


def write_json(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialised = [
        {
            key: iso(value) if isinstance(value, (date, datetime)) else value
            for key, value in row.items()
        }
        for row in rows
    ]
    path.write_text(json.dumps(serialised, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_landing(batch: str, *, customers, promotions, vendors, fx_rates) -> list[Path]:
    target = LANDING_ROOT / batch
    target.mkdir(parents=True, exist_ok=True)
    for stale in target.glob("*"):
        if stale.is_file():
            stale.unlink()

    customer_columns = [
        "customer_code", "full_name", "email", "city", "region", "birth_year",
        "age_band", "income_tier", "loyalty_tier", "rfm_segment",
        "segment_groups", "registration_date", "updated_at",
    ]
    promo_columns = [
        "promotion_code", "promotion_name", "promo_type", "discount_pct",
        "start_date", "end_date", "eligible_skus", "eligible_stores", "updated_at",
    ]

    files = []
    customer_path = target / f"crm_customers_{batch}.csv"
    write_csv(customer_path, customers, customer_columns)
    files.append(customer_path)

    promo_path = target / f"promotions_{batch}.csv"
    write_csv(promo_path, promotions, promo_columns)
    files.append(promo_path)

    vendor_path = target / f"vendor_catalog_{batch}.json"
    write_json(vendor_path, vendors)
    files.append(vendor_path)

    fx_path = target / f"fx_rates_{batch}.json"
    write_json(fx_path, fx_rates)
    files.append(fx_path)
    return files


def customers_for_landing(day: int) -> list[dict[str, Any]]:
    customers = customers_for_day(day)
    if day >= 3:
        duplicates = []
        for index in range(10):
            duplicate = dict(customers[index])
            duplicate["email"] = f"invalid-email-{index + 1}@"
            duplicate["updated_at"] = datetime(2025, 4, 2, 8, 30, 0)
            duplicates.append(duplicate)
        customers = customers + duplicates
    return customers


# ---------------------------------------------------------------------------
# Batch loaders
# ---------------------------------------------------------------------------
def run_day1(conn) -> dict[str, int]:
    categories = build_categories()
    stores = build_stores()
    employees = build_employees(stores)
    products = build_products(categories)
    customers = customers_for_day(1)
    promotions = build_promotions()
    vendors = build_vendors()
    fx_rates = build_fx_rates(DAY1_START, DAY1_END)
    pos_headers, pos_items = build_day1_pos(stores, employees, products, promotions)
    ecom_headers, ecom_items = build_day1_ecom(customers, products, promotions)
    inventory = build_inventory(stores, products, [DAY1_START + timedelta(days=i) for i in range(90)], batch_tag=1)
    po_headers, po_items = build_purchase_orders(stores, employees, products, vendors)

    with conn.cursor() as cur:
        truncate_oltp(cur)
        load_master(cur, categories, stores, employees, products)
        insert_rows(cur, "pos_transactions", POS_COLUMNS, pos_headers)
        insert_rows(cur, "pos_transaction_items", POS_ITEM_COLUMNS, pos_items)
        insert_rows(cur, "ecom_orders", ECOM_COLUMNS, ecom_headers)
        insert_rows(cur, "ecom_order_items", ECOM_ITEM_COLUMNS, ecom_items)
        insert_rows(
            cur, "inventory_snapshots",
            ["snapshot_date", "store_id", "product_id", "qty_on_hand", "qty_reserved",
             "unit_cost", "reorder_point", "updated_at"],
            inventory,
        )
        insert_rows(
            cur, "purchase_orders",
            ["po_id", "po_number", "vendor_code", "warehouse_store_id",
             "buyer_employee_id", "po_date", "expected_delivery_date", "currency_code",
             "header_freight_amount", "po_status", "updated_at"],
            po_headers,
        )
        insert_rows(
            cur, "purchase_order_items",
            ["po_item_id", "po_id", "line_number", "sku_code", "ordered_qty",
             "received_qty", "unit_cost_local", "updated_at"],
            po_items,
        )
        reset_sequences(cur)
    conn.commit()
    write_landing(
        "day1", customers=customers, promotions=promotions, vendors=vendors,
        fx_rates=fx_rates,
    )
    return {
        "categories": len(categories),
        "stores": len(stores),
        "employees": len(employees),
        "products": len(products),
        "customers": len(customers),
        "vendors": len(vendors),
        "promotions": len(promotions),
        "pos_transactions": len(pos_headers),
        "pos_items": len(pos_items),
        "ecom_orders": len(ecom_headers),
        "ecom_items": len(ecom_items),
        "inventory": len(inventory),
        "purchase_orders": len(po_headers),
        "purchase_order_items": len(po_items),
        "fx_rates": len(fx_rates),
    }


def update_scd_products(cur) -> None:
    categories = build_categories()
    products = build_products(categories)
    changed_at = datetime(2025, 4, 1, 8, 0, 0)
    for index, product_id in enumerate(SCD_CHANGED_PRODUCT_IDS):
        product = products[product_id - 1]
        category_code = SCD_NEW_CATEGORY_CODES[index]
        category_id = next(
            row["category_id"] for row in categories if row["category_code"] == category_code
        )
        cur.execute(
            """
            UPDATE products
               SET category_id = %s,
                   price_tier = %s,
                   unit_price = ROUND(unit_price * 1.10, 2),
                   updated_at = %s
             WHERE product_id = %s
            """,
            (category_id, SCD_NEW_PRICE_TIERS[index], changed_at, product_id),
        )
    for product_id, (_, corrected_name) in TYPO_CORRECTIONS.items():
        cur.execute(
            "UPDATE products SET product_name = %s, updated_at = %s WHERE product_id = %s",
            (corrected_name, changed_at, product_id),
        )


def run_day2(conn) -> dict[str, int]:
    categories = build_categories()
    stores = build_stores()
    employees = build_employees(stores)
    products = build_products(categories)
    customers = customers_for_day(2)
    promotions = build_promotions()
    vendors = build_vendors()
    fx_rates = build_fx_rates(DAY2_DATE, DAY2_DATE)
    pos_headers, pos_items = build_delta_pos(
        batch="day2", stores=stores, employees=employees,
        products=products, promotions=promotions,
    )
    ecom_headers, ecom_items = build_delta_ecom(
        batch="day2", customers=customers, products=products, promotions=promotions,
    )
    inventory = build_inventory(stores, products, [DAY2_DATE], batch_tag=2)

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM products")
        if cur.fetchone()[0] == 0:
            raise RuntimeError("day2 requires day1 to be loaded first")
        update_scd_products(cur)
        # Two day1 POS transactions are soft-deleted in the day2 delta.
        cur.execute(
            "UPDATE pos_transactions SET is_deleted = TRUE, updated_at = %s "
            "WHERE transaction_id IN (123, 456)",
            (datetime(2025, 4, 1, 7, 30, 0),),
        )
        upsert_rows(cur, "pos_transactions", POS_COLUMNS, ["transaction_id"], pos_headers)
        upsert_rows(
            cur, "pos_transaction_items", POS_ITEM_COLUMNS,
            ["transaction_id", "line_number"], pos_items,
        )

        # 200 day1 ecommerce orders move forward in the accumulating lifecycle.
        cur.execute(
            """
            SELECT order_id FROM ecom_orders
             WHERE order_status IN ('ORDERED', 'PAID', 'PACKED')
             ORDER BY order_id
             LIMIT 200
            """
        )
        order_ids = [row[0] for row in cur.fetchall()]
        for index, order_id in enumerate(order_ids):
            shipped_ts = datetime(2025, 4, 1, 10, 0, 0) + timedelta(minutes=index)
            delivered_ts = shipped_ts + timedelta(hours=3) if index >= 120 else None
            status = "DELIVERED" if delivered_ts else "SHIPPED"
            cur.execute(
                """
                UPDATE ecom_orders
                   SET paid_ts = COALESCE(paid_ts, order_ts + INTERVAL '1 hour'),
                       packed_ts = COALESCE(packed_ts, order_ts + INTERVAL '1 day'),
                       shipped_ts = %s,
                       delivered_ts = COALESCE(%s, delivered_ts),
                       order_status = %s,
                       updated_at = %s
                 WHERE order_id = %s
                """,
                (shipped_ts, delivered_ts, status, datetime(2025, 4, 1, 18, 0, 0), order_id),
            )
        upsert_rows(cur, "ecom_orders", ECOM_COLUMNS, ["order_id"], ecom_headers)
        upsert_rows(
            cur, "ecom_order_items", ECOM_ITEM_COLUMNS,
            ["order_id", "line_number"], ecom_items,
        )
        upsert_rows(
            cur, "inventory_snapshots",
            ["snapshot_date", "store_id", "product_id", "qty_on_hand", "qty_reserved",
             "unit_cost", "reorder_point", "updated_at"],
            ["snapshot_date", "store_id", "product_id"], inventory,
        )
        reset_sequences(cur)
    conn.commit()
    write_landing(
        "day2", customers=customers, promotions=promotions, vendors=vendors,
        fx_rates=fx_rates,
    )
    return {
        "scd_changed_products": len(SCD_CHANGED_PRODUCT_IDS),
        "scd_type1_corrections": len(TYPO_PRODUCT_IDS),
        "customers_moved_city": len(CITY_MOVER_IDS),
        "customers_upgraded_tier": len(TIER_UPGRADE_IDS),
        "orders_progressed": len(order_ids),
        "soft_deleted_pos": 2,
        "new_pos_transactions": len(pos_headers),
        "new_pos_items": len(pos_items),
        "new_ecom_orders": len(ecom_headers),
        "new_ecom_items": len(ecom_items),
        "inventory": len(inventory),
    }


def run_day3(conn) -> dict[str, int]:
    categories = build_categories()
    stores = build_stores()
    employees = build_employees(stores)
    products = build_products(categories)
    late_products = build_late_products(categories)
    customers = customers_for_landing(3)
    promotions = build_promotions()
    vendors = build_vendors()
    fx_rates = build_fx_rates(DAY3_DATE, DAY3_DATE)

    pos_headers, pos_items = build_delta_pos(
        batch="day3", stores=stores, employees=employees,
        products=products, promotions=promotions,
    )
    dirty_headers, dirty_items = build_day3_dirty_pos(stores, products)
    late_headers, late_items = build_day3_late_pos(stores, products, late_products)

    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT i.quantity, i.unit_price, i.sku_code, t.store_id, t.customer_code
              FROM pos_transaction_items i
              JOIN pos_transactions t ON t.transaction_id = i.transaction_id
             WHERE i.transaction_id = %s
             ORDER BY i.line_number
             LIMIT 1
            """,
            (REVERSAL_SOURCE_TRANSACTION_ID,),
        )
        original_row = cur.fetchone()
    finally:
        cur.close()

    original = None
    if original_row:
        original = {
            "quantity": original_row[0],
            "unit_price": original_row[1],
            "sku_code": original_row[2],
            "store_id": original_row[3],
            "customer_code": original_row[4],
        }
    reversal_header, reversal_items = build_reversal(original, products)

    ecom_headers, ecom_items = build_delta_ecom(
        batch="day3", customers=customers_for_day(3), products=products,
        promotions=promotions,
    )
    inventory = build_inventory(stores, products, [DAY3_DATE], batch_tag=3)

    all_headers = pos_headers + dirty_headers + late_headers + [reversal_header]
    all_items = pos_items + dirty_items + late_items + reversal_items

    with conn.cursor() as cur2:
        upsert_rows(cur2, "pos_transactions", POS_COLUMNS, ["transaction_id"], all_headers)
        upsert_rows(
            cur2, "pos_transaction_items", POS_ITEM_COLUMNS,
            ["transaction_id", "line_number"], all_items,
        )
        upsert_rows(cur2, "ecom_orders", ECOM_COLUMNS, ["order_id"], ecom_headers)
        upsert_rows(
            cur2, "ecom_order_items", ECOM_ITEM_COLUMNS,
            ["order_id", "line_number"], ecom_items,
        )
        upsert_rows(
            cur2, "inventory_snapshots",
            ["snapshot_date", "store_id", "product_id", "qty_on_hand", "qty_reserved",
             "unit_cost", "reorder_point", "updated_at"],
            ["snapshot_date", "store_id", "product_id"], inventory,
        )
        reset_sequences(cur2)
    conn.commit()
    write_landing(
        "day3", customers=customers, promotions=promotions, vendors=vendors,
        fx_rates=fx_rates,
    )
    return {
        "dirty_pos_rows": 15,
        "duplicate_crm_rows": 10,
        "late_sku_transactions": 3,
        "late_customer_transactions": 2,
        "late_arriving_facts": 5,
        "reversal_transactions": 1,
        "new_pos_transactions": len(pos_headers),
        "new_ecom_orders": len(ecom_headers),
        "inventory": len(inventory),
    }


def run_day3b(conn) -> dict[str, int]:
    categories = build_categories()
    stores = build_stores()
    late_products = build_late_products(categories)
    late_customers = build_late_customers()
    promotions = build_promotions()
    vendors = build_vendors()
    fx_rates = build_fx_rates(DAY3_DATE, DAY3_DATE)

    with conn.cursor() as cur:
        upsert_rows(
            cur, "products",
            ["product_id", "sku_code", "product_name", "brand", "category_id",
             "unit_cost", "unit_price", "price_tier", "launch_date", "is_active", "updated_at"],
            ["product_id"], late_products,
        )
        reset_sequences(cur)
    conn.commit()

    files = write_landing(
        "day3b", customers=late_customers, promotions=promotions,
        vendors=vendors, fx_rates=fx_rates,
    )
    product_master = LANDING_ROOT / "day3b" / "products_day3b.csv"
    write_csv(
        product_master,
        late_products,
        ["sku_code", "product_name", "brand", "category_code", "unit_cost",
         "unit_price", "price_tier", "launch_date", "updated_at"],
    )
    files.append(product_master)
    return {
        "late_products": len(late_products),
        "late_customers": len(late_customers),
        "landing_files": len(files),
    }


def run_perf_large(conn) -> dict[str, int]:
    """Load 1,000,000 POS lines using COPY (benchmark mode)."""
    categories = build_categories()
    stores = build_stores()
    employees = build_employees(stores)
    products = build_products(categories)
    promotions = build_promotions()

    header_count = 250_000
    lines_per_header = 4
    item_count = header_count * lines_per_header
    start = time.perf_counter()

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM products")
        if cur.fetchone()[0] == 0:
            raise RuntimeError("perf_large requires the day1 master to be loaded first")
        cur.execute("TRUNCATE TABLE pos_transaction_items, pos_transactions RESTART IDENTITY CASCADE")
        cur.execute("SET session_replication_role = replica")
        with cur.copy(
            "COPY pos_transactions (transaction_id, transaction_number, transaction_ts, "
            "store_id, customer_code, employee_id, channel_code, payment_method, "
            "delivery_type, is_gift_wrapped, receipt_type, is_deleted, updated_at) FROM STDIN"
        ) as copy:
            for index in range(1, header_count + 1):
                tx_date = DAY1_START + timedelta(days=(index - 1) % 365)
                tx_ts = datetime.combine(tx_date, datetime.min.time()) + timedelta(
                    hours=8, minutes=(index * 31) % 720
                )
                copy.write_row(
                    (
                        index,
                        f"PERF-{index:08d}",
                        tx_ts,
                        1 + (index % 9),
                        f"CUST-{(index % 500) + 1:04d}",
                        None,
                        "POS" if index % 9 <= 5 else "WEB",
                        "CASH",
                        "PICKUP",
                        False,
                        "SALE",
                        False,
                        tx_ts,
                    )
                )
        with cur.copy(
            "COPY pos_transaction_items (transaction_id, line_number, sku_code, "
            "promotion_code, quantity, unit_price, discount_amount, updated_at) FROM STDIN"
        ) as copy:
            for transaction_id in range(1, header_count + 1):
                for line_number in range(1, lines_per_header + 1):
                    product = products[(transaction_id * 13 + line_number * 17) % len(products)]
                    copy.write_row(
                        (
                            transaction_id,
                            line_number,
                            product["sku_code"],
                            None,
                            1 + ((transaction_id + line_number) % 5),
                            product["unit_price"],
                            0.0,
                            datetime(2025, 12, 31, 23, 59, 0),
                        )
                    )
        cur.execute("SET session_replication_role = DEFAULT")
        cur.execute(
            "SELECT setval(pg_get_serial_sequence('pos_transactions', 'transaction_id'), "
            "COALESCE((SELECT MAX(transaction_id) FROM pos_transactions), 1), true)"
        )
        cur.execute(
            "SELECT setval(pg_get_serial_sequence('pos_transaction_items', 'transaction_item_id'), "
            "COALESCE((SELECT MAX(transaction_item_id) FROM pos_transaction_items), 1), true)"
        )
    conn.commit()
    elapsed = time.perf_counter() - start
    return {
        "pos_transactions": header_count,
        "pos_items": item_count,
        "elapsed_seconds": round(elapsed, 2),
    }


def run(batch: str) -> dict[str, int]:
    load_infra_env()
    if batch == "perf_large":
        conn = connect_oltp()
        try:
            return run_perf_large(conn)
        finally:
            conn.close()

    conn = connect_oltp()
    try:
        if batch == "day1":
            return run_day1(conn)
        if batch == "day2":
            return run_day2(conn)
        if batch == "day3":
            return run_day3(conn)
        if batch == "day3b":
            return run_day3b(conn)
        raise ValueError(f"Unknown batch {batch}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NovaRetail deterministic data generator")
    parser.add_argument(
        "--batch",
        required=True,
        choices=["day1", "day2", "day3", "day3b", "perf_large"],
        help="Synthetic batch to generate/load",
    )
    parser.add_argument(
        "--scale",
        choices=["default", "large"],
        default="default",
        help="Scale profile (perf_large always targets ~1M rows)",
    )
    args = parser.parse_args(argv)

    try:
        summary = run(args.batch)
    except Exception as exc:  # surface a clean CLI error
        print(f"[FAIL] {args.batch}: {exc}", file=sys.stderr)
        return 1

    print(f"[OK] Batch {args.batch} (scale={args.scale}) generated")
    for key, value in summary.items():
        print(f"     {key}: {value}")
    if args.batch == "day1":
        print(f"     landing_dir: {LANDING_ROOT / 'day1'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
