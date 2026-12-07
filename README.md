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
