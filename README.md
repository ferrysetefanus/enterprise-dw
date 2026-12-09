# NovaRetail Enterprise Open-Source Data Warehouse Course

Hands-on, learning-by-doing course untuk menguasai **Enterprise Data Warehouse** secara menyeluruh menggunakan stack **100% Open Source**:

- **ETL & Orchestration**: Apache Hop (Web UI & Headless CLI)
- **OLTP & Data Warehouse**: PostgreSQL 16 (5-Schema Architecture: `stg`, `dq`, `ods`, `dw`, `meta`)
- **Enterprise BI & Analytics**: Apache Superset (Semantic Layer, Row-Level Security, Executive & DQ Dashboards)
- **Runtime**: Full Docker Compose (nol instalasi Java/PostgreSQL/Superset di host)

Seluruh kurikulum dipetakan langsung ke metodologi Kimball (*The Data Warehouse Toolkit, 3rd Edition* & *The Data Warehouse ETL Toolkit* — mencakup **Enterprise Bus Matrix**, **Conformed Dimensions**, **SCD Types 0–6**, seluruh pola **Fact Tables**, **Bridge/Hierarchy Tables**, **Late-Arriving Data**, **PostgreSQL Performance Engineering**, dan **34 Subsystems ETL**).

---

## Dokumentasi Utama (Single Source of Truth)

| Dokumen | Isi |
|---|---|
| [docs/CURRICULUM.md](docs/CURRICULUM.md) | Silabus lengkap 12 Modul, Kimball Bus Matrix, dan pemetaan 34 Subsystems ETL |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Topologi Docker Compose, kontrak skema OLTP & DW, simulator data multi-hari, standar Hop & framework verifikasi |
| [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md) | Graf dependensi fase (DAG), SOP eksekusi AI agent, template modul, dan daftar lengkap Phase 00–12 |
| [AGENTS.md](AGENTS.md) | Panduan ringkas bagi AI coding agent yang mengerjakan issue di repositori ini |

---

## Roadmap & Tracking di GitHub Issues

Progres pembangunan seluruh 13 fase (Phase 00 – Phase 12) dilacak melalui GitHub Issues:

- **Master Epic**: [Issue #14 — NovaRetail Enterprise DW Course Roadmap](https://github.com/ferrysetefanus/enterprise-dw/issues/14)
- **Phase 00 (Infra & Data Generator)**: [Issue #1](https://github.com/ferrysetefanus/enterprise-dw/issues/1) — *Entry point*
- **Modul 01 – Modul 12**: [Issues #2 s.d. #13](https://github.com/ferrysetefanus/enterprise-dw/issues?q=is%3Aissue+label%3Aai-ready)

### Ringkasan Modul
| Phase | Issue | Topik Utama |
|---|---|---|
| Phase 00 | [#1](https://github.com/ferrysetefanus/enterprise-dw/issues/1) | Docker Compose Stack, Hop Project Bootstrap, Multi-Day Data Generator & Checkpoint/Verifier Framework |
| Modul 01 | [#2](https://github.com/ferrysetefanus/enterprise-dw/issues/2) | Arsitektur Kimball 5-Schema, Enterprise Bus Matrix & Source Data Profiling |
| Modul 02 | [#3](https://github.com/ferrysetefanus/enterprise-dw/issues/3) | Staging Area, Multi-Source Extraction (PostgreSQL + CSV + JSON) & Incremental Watermark |
| Modul 03 | [#4](https://github.com/ferrysetefanus/enterprise-dw/issues/4) | 3-Tier Data Quality Screens, Quarantine, Audit Dimension & Mini-Lab Superset #1 |
| Modul 04 | [#5](https://github.com/ferrysetefanus/enterprise-dw/issues/5) | Core Dimensions, Surrogate Keys, `dim_date`/`dim_time`, Role-Playing & Junk Dimensions |
| Modul 05 | [#6](https://github.com/ferrysetefanus/enterprise-dw/issues/6) | Slowly Changing Dimensions (SCD Types 0, 1, 2, 3, 4/Mini-Dim, 5 & 6) + Hash-Diff Pipeline |
| Modul 06 | [#7](https://github.com/ferrysetefanus/enterprise-dw/issues/7) | Ragged Category Hierarchy Bridge, Weighted Customer-Group Bridge & Mini-Lab Superset #2 |
| Modul 07 | [#8](https://github.com/ferrysetefanus/enterprise-dw/issues/8) | Transaction Fact (`fact_retail_sales`), Factless Promotion Coverage & Mini-Lab Superset #3 |
| Modul 08 | [#9](https://github.com/ferrysetefanus/enterprise-dw/issues/9) | Periodic Snapshot, Accumulating Snapshot, Multi-Currency PO Allocation & Mini-Lab Superset #4 |
| Modul 09 | [#10](https://github.com/ferrysetefanus/enterprise-dw/issues/10) | Late-Arriving Dimensions (Inferred + Backfill), Late-Arriving Facts & Fact Corrections |
| Modul 10 | [#11](https://github.com/ferrysetefanus/enterprise-dw/issues/11) | PostgreSQL Performance Engineering: Scale 1M Rows, Partitioning, Indexing, Bulk Load & Aggregates |
| Modul 11 | [#12](https://github.com/ferrysetefanus/enterprise-dw/issues/12) | Master DAG Orchestration, Metadata Logging, Reconciliation Gate, Idempotency & Recovery |
| Modul 12 | [#13](https://github.com/ferrysetefanus/enterprise-dw/issues/13) | Enterprise Apache Superset: Semantic Layer, Drill-Across, Row-Level Security (RLS) & 3 Dashboards |

---

## Prasyarat Lokal
- Docker Desktop (dengan Docker Compose v2)
- Python 3.10+
- Git

---

## Quick Start

```powershell
# 1. Siapkan environment lokal (file .env tidak di-commit)
Copy-Item infra/.env.example infra/.env

# 2. Install dependensi Python untuk generator, checkpoint & verifier
python -m pip install -r scripts/requirements.txt

# 3. Bangun dan jalankan seluruh platform
docker compose -f infra/docker-compose.yml up -d --build
```

Tunggu hingga seluruh service berstatus `healthy`:

```powershell
docker compose -f infra/docker-compose.yml ps
```

| Service | URL / Port | Kredensial |
|---|---|---|
| PostgreSQL OLTP | `localhost:5433` | `oltp_user` / `oltp_pass` (`novaretail_oltp`) |
| PostgreSQL DW | `localhost:5434` | `dw_user` / `dw_pass` (`novaretail_dw`) |
| Apache Hop Web | http://localhost:8080/ui | — |
| Apache Superset | http://localhost:8088 | `admin` / `admin` |
| Apache Hop CLI | `docker compose ... run --rm hop-cli ...` | on-demand |

> Apache Superset otomatis mendaftarkan koneksi database **`NovaRetail DW (PostgreSQL)`** saat container pertama kali start.

---

## Alur Kerja Peserta

### 1. Generate data sumber

```powershell
python scripts/data_generator.py --batch day1 --scale default
python scripts/data_generator.py --batch day2 --scale default
python scripts/data_generator.py --batch day3 --scale default
python scripts/data_generator.py --batch day3b --scale default
```

Batch `perf_large` memuat ~1.000.000 baris sales melalui PostgreSQL `COPY`:

```powershell
python scripts/data_generator.py --batch perf_large --scale large
```

Semua data deterministik (`seed = 42`). File landing ditulis ke `data/landing/<batch>/` dan tidak di-commit.

### 2. Reset ke checkpoint modul

```powershell
python scripts/checkpoint.py --prepare m01
```

Perintah ini mengosongkan lima schema DW (`stg`, `dq`, `ods`, `dw`, `meta`), mengosongkan OLTP, lalu memuat ulang Day 1. Modul berikutnya menambahkan replay step ke `scripts/checkpoint.py`.

### 3. Jalankan pipeline Apache Hop

Project Hop `novaretail` tersedia di `hop/project/` dan otomatis diregistrasi oleh container:

```powershell
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m01/pl_m01_source_profile.hpl -p BATCH_NAME=day1
```

### 4. Verifikasi modul

```powershell
# Verifikasi solusi referensi (dipakai AI agent / CI)
python modules/m01_architecture_profiling/verify.py --mode solution

# Verifikasi pekerjaan peserta di workspace
python modules/m01_architecture_profiling/verify.py --mode workspace

# Semua verifier modul yang sudah tersedia
python scripts/run_all_tests.py
```

### 5. Verifikasi Phase 00 secara live

```powershell
python modules/m00_platform_foundation/verify.py --mode solution
```

Verifier ini menjalankan ulang seluruh Acceptance Criteria Phase 00: health service Docker, HTTP Hop Web & Superset, generator `day1`–`day3b`, Hop CLI, dan `checkpoint.py --prepare m01`.

---

## Struktur Repositori

```text
enterprise-dw/
├── docs/           # Kurikulum, arsitektur, rencana development & task spec
├── infra/          # Docker Compose, init SQL, Superset bootstrap
├── hop/project/    # Project Apache Hop (metadata, workspace, solution)
├── data/landing/   # Output generator per batch (ignored)
├── modules/        # Materi & verifier per modul (m00 .. m12)
└── scripts/        # Generator, checkpoint, verifier library & test runner
```

