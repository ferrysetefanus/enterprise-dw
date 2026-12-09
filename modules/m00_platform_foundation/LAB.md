# Lab 00 - Platform Foundation

Lab ini menyiapkan seluruh platform yang dipakai Modul 01-12: Docker Compose,
project Apache Hop `novaretail`, generator data deterministik, checkpoint
manager, dan shared verifier. Tidak ada transformasi Kimball di modul ini.

> **Prasyarat**: Docker Desktop aktif, Python 3.10+, dan port host `5433`,
> `5434`, `8080`, `8088` tidak dipakai proses lain. Jika bentrok, ubah
> `OLTP_PORT_HOST` / `DW_PORT_HOST` di `infra/.env` (file ini tidak di-commit).

## Persiapan

```powershell
Copy-Item infra/.env.example infra/.env
python -m pip install -r scripts/requirements.txt
docker compose -f infra/docker-compose.yml up -d --build
```

Tunggu hingga seluruh service `healthy`:

```powershell
docker compose -f infra/docker-compose.yml ps
```

Ekspektasi:

| Service | Status | Port host |
|---|---|---|
| `novaretail-pg-oltp` | `healthy` | `5433` (default) |
| `novaretail-pg-dw` | `healthy` | `5434` |
| `novaretail-hop-web` | `healthy` | `8080` |
| `novaretail-superset` | `healthy` | `8088` |

## Part 1 - Generator Data Multi-Hari

Jalankan batch secara berurutan. Setiap batch deterministic (`seed = 42`).

```powershell
python scripts/data_generator.py --batch day1 --scale default
python scripts/data_generator.py --batch day2 --scale default
python scripts/data_generator.py --batch day3 --scale default
python scripts/data_generator.py --batch day3b --scale default
```

Inspeksi hasil di PostgreSQL OLTP:

```powershell
docker compose -f infra/docker-compose.yml exec -T pg-oltp `
  psql -U oltp_user -d novaretail_oltp -c "SELECT COUNT(*) FROM pos_transaction_items;"
```

Nilai akhir setelah `day3b`:

| Tabel | Row count |
|---|---|
| `products` | `153` |
| `pos_transactions` | `7184` |
| `pos_transaction_items` | `21501` |
| `ecom_orders` | `1534` |
| `ecom_order_items` | `4068` |
| `inventory_snapshots` | `11040` |
| `purchase_orders` | `600` |
| `purchase_order_items` | `1200` |

File landing yang harus ada:

```text
data/landing/day1/crm_customers_day1.csv
data/landing/day1/promotions_day1.csv
data/landing/day1/vendor_catalog_day1.json
data/landing/day1/fx_rates_day1.json
data/landing/day2/...
data/landing/day3/...
data/landing/day3b/...
```

## Part 2 - Verifikasi Project Apache Hop

Project `novaretail` tersedia di `hop/project/`. Periksa metadata berikut:

- `project-config.json` -> `metadataBaseFolder` = `${PROJECT_HOME}/metadata`
- `env-dev.json` -> `OLTP_HOST=pg-oltp`, `DW_HOST=pg-dw`, `LANDING_DIR=/files/data/landing`
- `metadata/rdbms/oltp_db.json` -> koneksi PostgreSQL OLTP
- `metadata/rdbms/dw_db.json` -> koneksi PostgreSQL DW
- `metadata/pipeline-run-configuration/local.json` -> engine `Local`

Buka `http://localhost:8080/ui`, lalu cek:

1. Project `novaretail` dan environment `dev` terdaftar.
2. Metadata `oltp_db` dan `dw_db` muncul di folder `metadata/rdbms`.
3. Tombol **Test connection** pada kedua koneksi berhasil.

Uji runner headless:

```powershell
docker compose -f infra/docker-compose.yml run --rm hop-cli hop-run.sh -h
```

Perintah ini mencetak banner `Usage: <main class>`. Apache Hop 2.10.0
mengembalikan exit code `1` untuk `-h`, sehingga verifier memvalidasi banner
usage, bukan exit code.

## Part 3 - Checkpoint Day 1

Kembalikan platform ke baseline Modul 01:

```powershell
python scripts/checkpoint.py --prepare m01
```

Checkpoint melakukan:

1. Drop dan create ulang schema `stg`, `dq`, `ods`, `dw`, `meta`.
2. Truncate seluruh tabel OLTP dan folder `data/landing/`.
3. Generate ulang batch `day1`.
4. Memastikan seluruh row count Day 1 dan file landing sesuai kontrak.

Ekspektasi akhir: `Checkpoint --prepare m01: 21/21 checks passed`.

## Part 4 - Verifikasi Otomatis

```powershell
python modules/m00_platform_foundation/verify.py --mode solution
```

Verifier menjalankan ulang seluruh acceptance criteria Phase 00 secara live:
health service, HTTP Hop Web & Superset, generator `day1`-`day3b`, Hop CLI,
dan checkpoint. Target akhir: `104/104 checks passed` dan exit code `0`.

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `Bind for 0.0.0.0:5433 failed` | Port host dipakai container lain | Ubah `OLTP_PORT_HOST` di `infra/.env`, lalu `docker compose up -d` |
| `hop-web` tetap `health: starting` | Healthcheck salah path | Gunakan `/ui` (bukan `/ui/`), lalu recreate container |
| `psycopg is required` | Dependensi Python belum terpasang | `python -m pip install -r scripts/requirements.txt` |
| Row count OLTP berlebih | Batch dijalankan di atas data lama | `python scripts/checkpoint.py --prepare m01` |
| Superset tidak mendaftarkan DW | Volume `superset-home` lama | `docker compose down -v` lalu `up -d --build` |

## Verifikasi Mandiri

- `python modules/m00_platform_foundation/verify.py --mode solution` -> `104/104`
- `python scripts/checkpoint.py --prepare m01` -> `21/21`
