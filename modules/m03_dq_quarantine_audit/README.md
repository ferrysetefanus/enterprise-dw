# Modul 03 - Data Quality Screens, Quarantine & Audit Dimension

Modul ini membangun **Kimball Cleaning & Conforming Architecture (Subsystems
4–8)**: data mentah dari `stg.*` (Modul 02) disaring dengan **3-Tier Data
Quality Screens**, baris yang gagal **dikarantina** ke schema `dq`, setiap
pelanggaran dicatat sebagai **error event**, dan hanya baris bersih yang
terdeduplikasi masuk ke `ods.*` dengan jejak `audit_sk` dari `dw.dim_audit`.

> **Prasyarat**: Modul 02 lulus 100% (`python scripts/checkpoint.py --prepare m03`).

## 1. Peta Referensi Buku Kimball

| Referensi | Bab / Topik | Dipakai untuk |
|---|---|---|
| `[ETL-TK]` | Ch. 4 - Error Event Table, Audit Dimension, Column/Structure/Business Rule Screens, Matching/Deduplication & Surviving | Desain inti modul ini |
| `[DW-TK]` | Ch. 19 - Subsystems 4–8: Cleaning, Error Event Schema, Audit Dimension, Deduplicating, Conforming | Posisi modul dalam arsitektur ETL |

## 2. Posisi Modul 03 dalam Arsitektur 5-Schema

```mermaid
flowchart LR
    STG[stg.*\nraw per batch] --> DQ1[3-Tier DQ Screens\nCOLUMN / STRUCTURE / BUSINESS]
    DQ1 -->|FATAL| QUAR[dq.quarantine_*\npayload mentah + error_reason]
    DQ1 -->|WARNING| ODS[ods.*\nclean + normalized]
    DQ1 -->|semua pelanggaran| EV[dq.fact_dq_error_event]
    DQ1 -->|baris bersih| ODS
    AUD[dw.dim_audit\naudit_sk, dq_pass_rate] -.-> QUAR
    AUD -.-> EV
    AUD -.-> ODS
    ODS -->|Modul 04+| DW[dw.* star schema]
    EV --> VIEW[dq.v_bi_dq_summary] --> SS[Superset Mini-Lab #1]
```

Aturan mainnya sederhana: **tidak ada baris kotor yang boleh bocor ke
`ods.*`**, dan **tidak ada kegagalan tanpa jejak** — setiap baris yang ditolak
atau dinormalisasi punya satu baris `dq.fact_dq_error_event`.

## 3. 3-Tier Data Quality Screens

| Tier | Arti | Contoh di modul ini | Severity | Nasib baris |
|---|---|---|---|---|
| **COLUMN** | Validitas nilai di satu kolom | `COL_SKU_NOT_NULL` (`sku_code IS NULL`), `COL_EMAIL_FORMAT` (email tidak berpola `...@....`) | FATAL / WARNING | FATAL → quarantine; WARNING → tetap ke ODS setelah dinormalisasi |
| **STRUCTURE** | Integritas referensial antar tabel | `STR_STORE_EXISTS` (`store_id` harus ada di daftar toko `stg.stores`) | FATAL | Quarantine |
| **BUSINESS** | Aturan domain & keunikan bisnis | `BIZ_PRICE_POSITIVE` (`unit_price > 0`), `BIZ_CUST_DEDUP` (`customer_code` unik per batch) | FATAL / WARNING | FATAL → quarantine; WARNING (dedup) → baris kalah masuk quarantine, golden record lanjut |

Katalog aturan disimpan di `dq.dim_dq_rule` (surrogate key `dq_rule_sk`) dan
di-seed dengan 5 aturan di atas. Urutan pemeriksaan POS bersifat **berjenjang**
(pertama yang gagal menentukan `error_reason`):

1. `sku_code IS NULL` → `COL_SKU_NOT_NULL`
2. `unit_price <= 0` → `BIZ_PRICE_POSITIVE`
3. `store_id` yatim → `STR_STORE_EXISTS`

Pada dataset generator ketiga kelas dirty Day 3 saling lepas (5 baris per
kelas), sehingga hasil akhirnya deterministik: 15 baris `transaction_id`
8101–8115 masuk `dq.quarantine_pos_sales`.

## 4. Error Event Schema (`dq.fact_dq_error_event`)

Fakta pelanggaran yang append-only: satu baris per pelanggaran per aturan.

| Kolom | Arti |
|---|---|
| `error_event_id` | Surrogate key (identity) |
| `date_key` / `time_key` | Smart key dari timestamp sumber (`YYYYMMDD` / `HHMM`), `-1` bila tidak ada |
| `audit_sk` | FK ke `dw.dim_audit` — pelanggaran milik batch/audit mana |
| `dq_rule_sk` | FK ke `dq.dim_dq_rule` — aturan yang dilanggar |
| `source_table` | Tabel sumber (`pos_transaction_items`, `pos_transactions`, `crm_customers`) |
| `natural_key_ref` | Kunci bisnis baris sumber, misal `POS-0008101:1` atau `customer_code` |
| `error_detail` | Penjelasan manusiawi (nilai penyebab + konteks) |
| `detected_at` | Waktu deteksi |

Payload mentah baris yang ditolak disimpan terpisah di
`dq.quarantine_pos_sales` / `dq.quarantine_customers` (+ `error_reason` =
`rule_code`), supaya error event tetap ramping dan quarantine bisa
direplay/diperbaiki tanpa menyentuh sumber.

## 5. Audit Dimension (`dw.dim_audit`)

| Kolom | Arti |
|---|---|
| `audit_sk` | Surrogate key; baris seed `-1` (`Unknown / System Seed`) selalu ada |
| `batch_name` | Batch sintetis (`day1`, `day3`, ...) — dasar idempotensi per batch |
| `pipeline_name` / `source_system` | Workflow yang membuka audit (`wf_dq_and_ods` / `stg`) |
| `extracted_at` | Waktu audit dibuka |
| `rows_extracted` | Baris diperiksa DQ = line POS terstaging + baris CRM terstaging pada batch itu |
| `rows_rejected` | Baris masuk quarantine (WARNING yang dinormalisasi **tidak** dihitung rejected) |
| `dq_pass_rate` | `100 × (rows_extracted − rows_rejected) / rows_extracted`, dibulatkan 2 desimal |
| `status` | `RUNNING` → `SUCCESS` oleh langkah Finish Audit |

Setiap pipeline hilir menyelesaikan `CURRENT_AUDIT_SK` secara deterministik
dengan `(SELECT MAX(audit_sk) FROM dw.dim_audit WHERE batch_name = '${BATCH_NAME}')`
dan men-stamp-nya ke semua baris `ods.*` / `dq.*`. Rerun batch yang sama
(`pl_meta_start_audit`) menghapus baris ODS/DQ/event dan baris audit lama
pada `batch_name` yang sama, lalu membuka audit baru — volumetrik hasilnya
identik (idempoten).

## 6. Deduplication & Golden Record (CRM)

`stg.crm_customers` diurutkan per `customer_code` dengan
`ROW_NUMBER() OVER (PARTITION BY customer_code ORDER BY updated_at DESC)`:

- `rn = 1` → **golden record** (paling baru) lanjut ke `ods.crm_customers`.
- `rn > 1` → baris kalah ke `dq.quarantine_customers` + event `BIZ_CUST_DEDUP`.

Pada Day 3 generator menambahkan 10 duplikat `customer_code` pertama dengan
`updated_at` **lebih baru** (2025-04-02 08:30) dan email rusak
(`invalid-email-N@`). Karena duplikat itulah yang `rn = 1`, email bakunya
memicu `COL_EMAIL_FORMAT` (WARNING): dicatat sebagai event, lalu
dinormalisasi menjadi `invalid@unknown.local` di `ods.crm_customers`.
Hasil akhirnya tetap terverifikasi: 500 baris ODS, 500 `customer_code`
unik, 10 baris quarantine dedup, 10 event email. Baris asli yang valid
terkalah justru masuk quarantine sebagai konsekuensi dedup "newest wins" —
inilah perilaku surviving yang disengaja oleh spesifikasi modul.

## 7. Skenario Bisnis NovaRetail

- **Day 1 (bersih)**: 21.000 line POS + 500 CRM diperiksa → 0 rejected,
  `dq_pass_rate = 100.00`. Semua tabel `ods.*` terisi penuh dari staging Day 1.
- **Day 3 (dirty)**: 267 line POS terstaging (termasuk 15 dirty: 5 SKU NULL,
  5 harga negatif, 5 `store_id = 9999`) + 510 baris CRM (500 + 10 duplikat).
  Hasil: 252 line bersih ke ODS, 15 quarantine POS, 10 quarantine CRM,
  35 error events (15 FATAL + 20 WARNING), `rows_extracted = 777`,
  `rows_rejected = 25`, `dq_pass_rate = 96.78`.

## 8. Anti-Pattern

- **Menghapus baris kotor tanpa quarantine**: data hilang tanpa jejak audit
  dan tanpa peluang replay. Selalu simpan payload + event.
- **Mencampur WARNING sebagai rejected**: metrik pass-rate jadi tidak
  sebanding antar batch. WARNING dinormalisasi dan tetap mengalir ke ODS.
- **Lookup referensi hanya pada batch berjalan**: master delta Day 3 untuk
  `stores`/`products` kosong (tidak berubah), sehingga lookup harus membaca
  seluruh akumulasi `stg.stores`, bukan hanya `_batch_name` aktif.
- **Dedup tanpa urutan deterministik**: `ORDER BY updated_at DESC` wajib
  eksplisit; urutan fisik tabel tidak stabil.
- **Menulis metrik audit sebelum pipeline selesai**: `dw.dim_audit` hanya
  ditutup (`SUCCESS`) oleh Finish Audit di ujung workflow.

## 9. Deliverable

| Artefak | Lokasi |
|---|---|
| Teori | `modules/m03_dq_quarantine_audit/README.md` |
| Lab | `modules/m03_dq_quarantine_audit/LAB.md` |
| DDL DQ, audit & ODS | `modules/m03_dq_quarantine_audit/sql/01_create_dq_audit_ods.sql` |
| Pipeline referensi | `hop/project/solution/m03/*.hpl` |
| Workflow referensi | `hop/project/solution/m03/wf_dq_and_ods.hwf` |
| Aset Superset Mini-Lab #1 | `modules/m03_dq_quarantine_audit/solution/superset_m03_dq_charts.zip` |
| Auto-verifier | `modules/m03_dq_quarantine_audit/verify.py` |
