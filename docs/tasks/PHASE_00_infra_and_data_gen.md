# PHASE 00 — Platform Foundation, Docker Stack & Multi-Day Data Generator

## 1. Tujuan Fase
Membangun fondasi infrastruktur lokal 100% Docker Compose (`pg-oltp`, `pg-dw`, `hop-web`, `hop-cli`, `superset`), proyek awal Apache Hop (`novaretail`), generator data deterministik multi-hari (`data_generator.py`), serta framework `checkpoint.py` dan `verifier_lib.py` yang akan dipakai oleh seluruh Phase 01–12.

## 2. Prasyarat & Referensi Wajib
- Baca penuh `docs/ARCHITECTURE.md` dan `docs/DEVELOPMENT_PLAN.md`.
- Docker Desktop aktif di host Windows; Python 3.10+ tersedia.

## 3. Deliverables (File Target)
1. `infra/docker-compose.yml` dan `infra/.env.example` (plus `.env` lokal dari template).
2. `infra/postgres-oltp/init.sql` — DDL lengkap seluruh tabel OLTP (`categories`, `products`, `stores`, `employees`, `pos_transactions`, `pos_transaction_items`, `ecom_orders`, `ecom_order_items`, `inventory_snapshots`, `purchase_orders`, `purchase_order_items`).
3. `infra/postgres-dw/init.sql` — Membuat 5 schema (`stg`, `dq`, `ods`, `dw`, `meta`) dan hak akses `dw_user`.
4. `infra/superset/Dockerfile`, `infra/superset/superset_config.py`, `infra/superset/bootstrap.sh` — Image Superset dengan `psycopg2-binary`, auto-init DB metadata, membuat user `admin/admin`, dan mendaftarkan koneksi database **`NovaRetail DW (PostgreSQL)`** (`postgresql+psycopg2://dw_user:dw_pass@pg-dw:5432/novaretail_dw`).
5. `hop/project/project-config.json`, `hop/project/env-dev.json`, `hop/project/metadata/rdbms/oltp_db.json`, `hop/project/metadata/rdbms/dw_db.json`, `hop/project/metadata/pipeline-run-configuration/local.json`, serta folder kosong `hop/project/workspace/.gitkeep` dan `hop/project/solution/.gitkeep`.
6. `scripts/requirements.txt` (minimal: `psycopg[binary]`, `requests` atau stdlib-first + `psycopg` agar ringan) dan `scripts/data_generator.py`.
7. `scripts/verifier_lib.py` — Shared library:
   - `run_sql_dw(sql)` / `fetch_one_dw(sql)` / `fetch_all_dw(sql)` (memakai `docker compose exec -T pg-dw psql` atau `psycopg` ke `localhost:5434` agar zero-friction).
   - `run_hop_file(relative_project_path, params: dict) -> CompletedProcess` (menjalankan `docker compose run --rm hop-cli hop-run.sh ...`).
   - `CheckRunner` untuk mencetak `[PASS]`/`[FAIL]` terstruktur dan return exit code `0` / `1`.
8. `scripts/checkpoint.py` — Kerangka checkpoint manager (`--prepare m01` siap dipakai: reset OLTP + DW, generate & load `day1`).
9. `scripts/run_all_tests.py` — Harness awal untuk menjalankan verifier seluruh modul yang sudah tersedia.
10. `README.md` (root repo) — Panduan Quick Start peserta (cara `docker compose up -d`, URL setiap service, cara menggunakan `checkpoint.py` & `verify.py`, dan daftar 12 modul).

## 4. Spesifikasi Teknis Penting
- **Deterministik (`seed = 42`)**: `data_generator.py` harus menghasilkan data 100% identik setiap kali dijalankan untuk mode `--batch day1|day2|day3|day3b|perf_large` dan `--scale default|large`.
- **Skenario wajib di `data_generator.py`** (lihat detail eksak di `docs/ARCHITECTURE.md` Bagian 4):
  - `day1`: 90 hari (`2025-01-01`..`2025-03-31`), 12 stores (4 regions: `Java`, `Sumatra`, `Kalimantan`, `Sulawesi`), 150 products (ragged category tree kedalaman 2–4 level), 500 customers (dengan multivalued `segment_groups`), 20 vendors, 15 promotions (minimal 2 promo punya produk yang sengaja **0 penjualan** untuk uji Factless Promo Coverage di Modul 07!), ~25k POS/E-Com line items, ~10k inventory rows, ~1.5k ecom orders (sebagian berhenti di `ORDERED`/`PAID`/`PACKED`), ~600 PO multi-currency (`IDR`, `USD`, `EUR`) dengan `header_freight_amount > 0`.
  - `day2`: `2025-04-01` — tepat 5 produk berubah kategori/price_tier (SCD 2/3/6), 3 produk koreksi typo nama (SCD 1), 10 pelanggan pindah kota (SCD 2), 25 pelanggan naik tier demografi (Mini-Dim T4/T5), 200 order Day 1 lanjut status ke `SHIPPED`/`DELIVERED`, 2 transaksi POS diset `is_deleted = true`.
  - `day3`: `2025-04-02` — 15 baris POS dirty (`sku_code IS NULL`, `unit_price <= 0`, `store_id = 9999`), 10 baris CRM duplikat/email invalid, 3 transaksi POS dengan `SKU-LATE-001..003`, 2 transaksi dengan `CUST-LATE-001..002`, 5 transaksi Late-Arriving bertanggal `2025-03-15` untuk produk yang berubah kategori di Day 2, serta 1 transaksi koreksi/reversal.
  - `day3b`: master resmi untuk `SKU-LATE-001..003` & `CUST-LATE-001..002`.
  - `perf_large`: mode cepat menggunakan PostgreSQL `COPY` untuk memuat ~1.000.000 baris sales ke staging/OLTP dalam < 30 detik.
- **Healthcheck Docker**: `pg-oltp`, `pg-dw`, `hop-web`, dan `superset` wajib punya healthcheck sehingga startup stabil.
- **Hop Project Config**: `${PROJECT_HOME}` terpetakan ke `/files/project`; `env-dev.json` menyimpan variabel `${LANDING_DIR}=/files/data/landing`, `${OLTP_HOST}=pg-oltp`, `${DW_HOST}=pg-dw`, dll.

## 5. Acceptance Criteria (Definition of Done)
Semua perintah berikut WAJIB berhasil dengan exit code `0`, kecuali item 5 yang
memakai exit code `1` bawaan Apache Hop untuk `-h` dan divalidasi melalui banner
usage-nya.
1. `docker compose -f infra/docker-compose.yml up -d --build` -> seluruh service `pg-oltp`, `pg-dw`, `hop-web`, `superset` berstatus `healthy`/`running`.
2. `http://localhost:8080/ui` (Hop Web) merespons HTTP 200; `http://localhost:8088/health` (Superset) merespons HTTP 200.
3. `python scripts/data_generator.py --batch day1 --scale default` berjalan sukses dan mengisi `pg-oltp` serta `data/landing/day1/` (verifikasi jumlah baris non-zero untuk seluruh 11 tabel OLTP dan 4 file landing).
4. `python scripts/data_generator.py --batch day2 --scale default`, `--batch day3`, `--batch day3b` semua berjalan sukses tanpa error dan file landing masing-masing tercipta.
5. `docker compose -f infra/docker-compose.yml run --rm hop-cli hop-run.sh -h` mencetak banner usage (`Usage: <main class>` dan `Displays this help message`). Exit code `1` diterima karena merupakan perilaku bawaan Apache Hop 2.10.0 untuk `-h`; verifier memvalidasi banner usage, bukan exit code.
6. `python scripts/checkpoint.py --prepare m01` mengembalikan environment bersih ke state Day 1 dengan exit code `0`.
