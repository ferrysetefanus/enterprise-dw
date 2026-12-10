# Lab 03 - Data Quality Screens, Quarantine & Audit Dimension

Lab ini membangun schema `dq.*`, `dw.dim_audit`, dan `ods.*`, lalu membuat
workflow `wf_dq_and_ods.hwf` dengan empat pipeline DQ/ODS. Semua pipeline
dibuat di `hop/project/workspace/m03/` dengan nama file dan transform yang
sama seperti solusi referensi di `solution/m03/`.

> **Prasyarat**: Modul 02 lulus 100%, stack Docker `healthy`, dan
> `python scripts/checkpoint.py --prepare m03` berhasil (staging Day 1 siap).

## Persiapan

```powershell
python scripts/checkpoint.py --prepare m03
Get-Content modules/m03_dq_quarantine_audit/sql/01_create_dq_audit_ods.sql |
  docker compose -f infra/docker-compose.yml exec -T pg-dw `
  psql -U dw_user -d novaretail_dw
```

Ekspektasi: `dw.dim_audit` berisi 1 baris seed (`audit_sk = -1`),
`dq.dim_dq_rule` berisi 5 aturan, 14 tabel `ods.*` dan view
`dq.v_bi_dq_summary` tersedia (masih kosong).

---

## Part 1 - Inspeksi DDL

Buka `modules/m03_dq_quarantine_audit/sql/01_create_dq_audit_ods.sql`.
Perhatikan:

1. `dw.dim_audit` di-seed baris `-1` (`System Seed`); kolom tambahannya
   `batch_name` dipakai untuk idempotensi per batch.
2. `dq.dim_dq_rule` di-seed 5 aturan: `COL_SKU_NOT_NULL` (COLUMN/FATAL),
   `BIZ_PRICE_POSITIVE` (BUSINESS/FATAL), `STR_STORE_EXISTS`
   (STRUCTURE/FATAL), `COL_EMAIL_FORMAT` (COLUMN/WARNING),
   `BIZ_CUST_DEDUP` (BUSINESS/WARNING).
3. `dq.fact_dq_error_event` adalah fact event append-only; payload baris
   gagal disimpan di `dq.quarantine_pos_sales` dan
   `dq.quarantine_customers` (kolom `error_reason`).
4. `ods.*` menampung 14 tabel bersih: `categories`, `products`, `stores`,
   `employees`, `pos_sales_lines`, `crm_customers`, `promotions`, `vendors`
   (dari `stg.vendor_catalog`), `fx_rates`, `ecom_orders`,
   `ecom_order_items`, `inventory_snapshots`, `purchase_orders`,
   `purchase_order_items` — semuanya dengan `audit_sk` FK ke
   `dw.dim_audit`.
5. `dq.v_bi_dq_summary` adalah `LEFT JOIN` dari `dw.dim_audit ×
   dq.dim_dq_rule` terhadap error events, sehingga batch bersih tetap
   tampil dengan `error_count = 0`.

Cek hasil:

```sql
SELECT rule_code, rule_tier, severity, target_entity
FROM dq.dim_dq_rule ORDER BY rule_code;

SELECT audit_sk, batch_name, status FROM dw.dim_audit;
```

---

## Part 2 - Membangun Pipeline

Setiap pipeline memakai parameter `BATCH_NAME` (default `day1`) dan
connection `dw_db`. Transform adalah native Hop (Table Input, Stream
Lookup, Filter Rows, Select Values, Table Output, Execute SQL Script).

> **Catatan Filter Rows**: transform ini membandingkan **field ke field**.
> Nilai konstanta tidak bisa ditulis langsung sebagai `rightvalue`
> (Hop akan mencarinya sebagai field dan gagal: `Fields '0' used in the
> condition are not found`). Karena itu SQL sumber menambahkan kolom
> pembanding: `0 AS zero_const`, `1 AS one_const`, dan
> `'%@%.%' AS email_pattern`.

### 2.1 `pl_meta_start_audit.hpl` (2 transform)

| Urutan | Nama transform | Tipe | Konfigurasi |
|---|---|---|---|
| 0 | `One Row` | Row Generator | Limit 1 |
| 1 | `Clean Prior Batch` | Execute SQL Script | Connection `dw_db`, **Variable substitution = Y**, `execute_each_row = N` |

SQL `Clean Prior Batch` (dengan `${BATCH_NAME}`) secara berurutan:

1. `DELETE` dari `dq.fact_dq_error_event`, `dq.quarantine_pos_sales`,
   `dq.quarantine_customers`, dan ke-14 tabel `ods.*` yang
   `audit_sk`-nya milik audit dengan `batch_name` aktif.
2. `DELETE FROM dw.dim_audit WHERE batch_name = '${BATCH_NAME}' AND audit_sk > 0`.
3. `INSERT` baris audit baru: `pipeline_name = 'wf_dq_and_ods'`,
   `source_system = 'stg'`, `status = 'RUNNING'`, metrik 0.

Pipeline hilir menyelesaikan `CURRENT_AUDIT_SK` lewat subquery
`(SELECT MAX(audit_sk) FROM dw.dim_audit WHERE batch_name = '${BATCH_NAME}')`.

### 2.2 `pl_dq_clean_pos_sales.hpl` (14 transform)

| Urutan | Nama transform | Tipe | Konfigurasi |
|---|---|---|---|
| 0 | `Read Stores` | Table Input | `SELECT DISTINCT store_id FROM stg.stores` (semua batch — master Day 3 tidak berubah); **Distribute = N (Copy)** |
| 1 | `Read POS Lines` | Table Input | Join `stg.pos_transactions` × `stg.pos_transaction_items` pada `transaction_id`, filter `_batch_name = '${BATCH_NAME}'` di kedua sisi; standardisasi `UPPER(TRIM(...))` untuk `sku_code`/`channel_code`, `TRIM(...)` untuk kode teks lain; tambah `audit_sk` (subquery di 2.1) dan `0 AS zero_const` |
| 2 | `Lookup Store` | Stream Lookup | Lookup stream `Read Stores`; key `store_id = store_id`; value `store_id` rename `store_ref` (Integer, default kosong) |
| 3 | `SKU Valid` | Filter Rows | `sku_code IS NOT NULL` → true: `Price Valid`; false: `Prep Q SKU` |
| 4 | `Price Valid` | Filter Rows | `unit_price > zero_const` → true: `Store Valid`; false: `Prep Q Price` |
| 5 | `Store Valid` | Filter Rows | `store_ref IS NOT NULL` → true: `Prep Clean`; false: `Prep Q Store` |
| 6 | `Prep Q SKU` | Select Values | Pilih 18 kolom line + `audit_sk` + `_batch_name` untuk quarantine |
| 7 | `Write Q SKU` | Table Output | `dw_db`, schema `dq`, table `quarantine_pos_sales`, Truncate N |
| 8 | `Prep Q Price` | Select Values | Kolom yang sama seperti `Prep Q SKU` |
| 9 | `Write Q Price` | Table Output | `dq.quarantine_pos_sales` |
| 10 | `Prep Q Store` | Select Values | Kolom yang sama seperti `Prep Q SKU` |
| 11 | `Write Q Store` | Table Output | `dq.quarantine_pos_sales` |
| 12 | `Prep Clean` | Select Values | Kolom yang sama seperti `Prep Q SKU` (target `ods.pos_sales_lines`) |
| 13 | `Write Clean` | Table Output | `dw_db`, schema `ods`, table `pos_sales_lines`, Truncate N |

`error_reason` pada baris quarantine sengaja dikosongkan pipeline dan
di-stamp oleh Finish Audit (2.4) dengan presedensi yang sama:
`COL_SKU_NOT_NULL` → `BIZ_PRICE_POSITIVE` → `STR_STORE_EXISTS`.

### 2.3 `pl_dq_clean_customers.hpl` (9 transform)

| Urutan | Nama transform | Tipe | Konfigurasi |
|---|---|---|---|
| 0 | `Read CRM` | Table Input | `stg.crm_customers` batch aktif + `TRIM(full_name/email)` + `ROW_NUMBER() OVER (PARTITION BY customer_code ORDER BY updated_at DESC) AS rn` + `audit_sk` subquery + `1 AS one_const` + `'%@%.%' AS email_pattern` |
| 1 | `Keep Golden` | Filter Rows | `rn = one_const` → true: `Email Valid`; false: `Prep Dup` |
| 2 | `Email Valid` | Filter Rows | `email LIKE email_pattern` → true: `Prep Golden`; false: `Prep Warn` |
| 3 | `Prep Golden` | Select Values | 13 kolom CRM + `audit_sk` + `_batch_name` |
| 4 | `Write Golden` | Table Output | `ods.crm_customers` |
| 5 | `Prep Warn` | Select Values | Kolom yang sama seperti `Prep Golden` |
| 6 | `Write Warn` | Table Output | `ods.crm_customers` (email rusak; dinormalisasi Finish Audit) |
| 7 | `Prep Dup` | Select Values | Kolom yang sama seperti `Prep Golden` |
| 8 | `Write Dup` | Table Output | `dq.quarantine_customers` |

Pada Day 3, 10 duplikat CRM (`updated_at` 2025-04-02 08:30, email
`invalid-email-N@`) menjadi `rn = 1` (golden record) sehingga mengalir ke
`Write Warn`; 10 baris asli yang lebih lama masuk `Write Dup`.

### 2.4 `pl_ods_passthrough_masters.hpl` (3 transform)

| Urutan | Nama transform | Tipe | Konfigurasi |
|---|---|---|---|
| 0 | `One Row` | Row Generator | Limit 1 |
| 1 | `Write ODS Masters` | Execute SQL Script | Connection `dw_db`, variable substitution Y; 12 `INSERT INTO ods.<tabel> SELECT ..., audit_sk-subquery, _batch_name FROM stg.<sumber> WHERE _batch_name = '${BATCH_NAME}'` |
| 2 | `Finish Audit` | Execute SQL Script | Connection `dw_db`, variable substitution Y; langkah penutup di bawah |

Pemetaan `Write ODS Masters`: `categories→categories`,
`products→products`, `stores→stores`, `employees→employees`,
`promotions→promotions`, `vendor_catalog→vendors`, `fx_rates→fx_rates`,
`ecom_orders→ecom_orders`, `ecom_order_items→ecom_order_items`,
`inventory_snapshots→inventory_snapshots`,
`purchase_orders→purchase_orders`,
`purchase_order_items→purchase_order_items`.

SQL `Finish Audit` menjalankan 7 langkah berurutan (audit aktif =
subquery 2.1):

1. `UPDATE dq.quarantine_pos_sales` — set `error_reason` dengan `CASE`
   (SKU null → `COL_SKU_NOT_NULL`; harga ≤ 0 → `BIZ_PRICE_POSITIVE`;
   toko tidak ada di `stg.stores` → `STR_STORE_EXISTS`).
2. `UPDATE dq.quarantine_customers` — set `error_reason = 'BIZ_CUST_DEDUP'`.
3. `INSERT INTO dq.fact_dq_error_event` dari `quarantine_pos_sales`
   (join `dq.dim_dq_rule` per `error_reason`; `source_table` =
   `pos_transactions` untuk `STR_STORE_EXISTS`, selain itu
   `pos_transaction_items`; `date_key`/`time_key` dari `transaction_ts`).
4. `INSERT INTO dq.fact_dq_error_event` dari `quarantine_customers`
   (rule `BIZ_CUST_DEDUP`, `natural_key_ref = customer_code`).
5. `INSERT INTO dq.fact_dq_error_event` dari `ods.crm_customers` audit
   aktif yang emailnya tidak berpola `%@%.%` (rule `COL_EMAIL_FORMAT`,
   WARNING) — **sebelum** normalisasi.
6. `UPDATE ods.crm_customers` — email tak valid menjadi
   `'invalid@unknown.local'`.
7. `UPDATE dw.dim_audit` — `status = 'SUCCESS'`,
   `rows_extracted` = line POS terstaging + baris CRM terstaging,
   `rows_rejected` = quarantine POS + quarantine CRM pada audit aktif,
   `dq_pass_rate = ROUND(100 × (extracted − rejected) / extracted, 2)`.

---

## Part 3 - Workflow `wf_dq_and_ods.hwf`

Susun 7 action:

```text
START
 -> WRITE_TO_LOG (BATCH_NAME)
 -> Start Audit (pl_meta_start_audit.hpl)
 -> Clean POS (pl_dq_clean_pos_sales.hpl)
 -> Clean Customers (pl_dq_clean_customers.hpl)
 -> Passthrough ODS (pl_ods_passthrough_masters.hpl)
 -> SUCCESS
```

Ketentuan:

- Hop pertama `Start -> Log Batch` unconditional; hop selebihnya hanya
  lanjut bila action sebelumnya sukses (`evaluation = Y`).
- Setiap action `PIPELINE` memakai `wait_until_finished = Y`,
  `run_configuration = local`, `pass_all_parameters = Y`, dan file
  `${PROJECT_HOME}/solution/m03/<file>.hpl` pada solusi referensi; di
  workspace peserta ganti dengan `${PROJECT_HOME}/workspace/m03/<file>.hpl`.
- Wajib ada notepad `#Story`, `#HowToTest`, `#Author`. Jumlah action < 15.

---

## Part 4 - Eksekusi Day 1 dan Day 3

### 4.1 Day 1 bersih

```powershell
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m03/wf_dq_and_ods.hwf -p BATCH_NAME=day1
```

Cek hasil:

```sql
SELECT batch_name, status, rows_extracted, rows_rejected, dq_pass_rate
FROM dw.dim_audit WHERE batch_name = 'day1';

SELECT COUNT(*) FROM ods.pos_sales_lines WHERE _batch_name = 'day1';
SELECT COUNT(*) FROM dq.quarantine_pos_sales;
SELECT COUNT(*) FROM dq.fact_dq_error_event;
```

Ekspektasi Day 1: audit `SUCCESS`, `rows_extracted = 21500`
(21.000 line POS + 500 CRM), `rows_rejected = 0`, `dq_pass_rate = 100.00`;
`ods.pos_sales_lines = 21000`, `ods.crm_customers = 500` (semua unik),
quarantine dan error events kosong. Jalankan ulang workflow `day1`;
angka harus tetap sama (idempoten per `batch_name`).

### 4.2 Day 3 dirty data

```powershell
python scripts/data_generator.py --batch day3
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m02/wf_extract_all.hwf -p BATCH_NAME=day3
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m03/wf_dq_and_ods.hwf -p BATCH_NAME=day3
```

Cek hasil:

```sql
SELECT error_reason, COUNT(*) FROM dq.quarantine_pos_sales GROUP BY 1 ORDER BY 1;
SELECT rule_code, COUNT(*) FROM dq.fact_dq_error_event e
JOIN dq.dim_dq_rule r ON r.dq_rule_sk = e.dq_rule_sk GROUP BY 1 ORDER BY 1;
SELECT COUNT(*) FROM ods.pos_sales_lines WHERE _batch_name = 'day3'
  AND (sku_code IS NULL OR unit_price <= 0);
SELECT COUNT(*), COUNT(DISTINCT customer_code) FROM ods.crm_customers
WHERE _batch_name = 'day3';
```

Ekspektasi Day 3:

| Pemeriksaan | Nilai |
|---|---|
| Line POS terstaging batch `day3` | 267 (termasuk 15 dirty) |
| `ods.pos_sales_lines` batch `day3` (`_batch_name`) | 252 |
| `dq.quarantine_pos_sales` per `error_reason` | 5 × `COL_SKU_NOT_NULL`, 5 × `BIZ_PRICE_POSITIVE`, 5 × `STR_STORE_EXISTS` (`transaction_id` 8101–8115) |
| `ods` bocor dirty (SKU null / harga ≤ 0 / toko yatim) | 0 |
| `dq.quarantine_customers` | 10, semua `BIZ_CUST_DEDUP` |
| Error events | 5 + 5 + 5 POS, 10 `BIZ_CUST_DEDUP`, 10 `COL_EMAIL_FORMAT` (total 35) |
| `ods.crm_customers` batch `day3` | 500 baris, 500 unik, 10 email `invalid@unknown.local` |
| Audit `day3` | `rows_extracted = 777`, `rows_rejected = 25`, `dq_pass_rate = 96.78`, `SUCCESS` |

Jalankan ulang workflow `day3`; quarantine tetap 15 dan error events
tetap 35 untuk audit `day3`.

### 4.3 Mini-Lab Superset #1 — DQ Operations

Di Superset (`http://localhost:8088`, login `admin`/`admin`):

1. **Dataset**: `+ Dataset` → connection **`NovaRetail DW (PostgreSQL)`**
   → tabel/view `dq.v_bi_dq_summary` → simpan sebagai
   **`dq_v_bi_dq_summary`**. Pastikan kolom bertipe benar:
   `error_count`, `rows_extracted`, `rows_rejected` (numerik),
   `dq_pass_rate` (numerik).
2. **Chart 1 — `M03 DQ Error Count by Rule Severity`**: tipe **Bar Chart**,
   *Group by* `rule_code` (kategori) dan `severity` (seri/warna),
   *Metric* `SUM(error_count)`, filter `error_count > 0`.
   Ekspektasi untuk batch `day3`: FATAL 15 (5 per rule POS) dan WARNING 20
   (10 dedup + 10 email); batch `day1` semua 0.
3. **Chart 2 — `M03 Pass vs Quarantine Rate by Source`**: tipe
   **Pivot Table**, *Rows* `batch_name`, *Metrics*
   `MAX(dq_pass_rate)`, `MAX(rows_extracted)`, `MAX(rows_rejected)`.
   Ekspektasi: `day1 → 100.00 / 21500 / 0`, `day3 → 96.78 / 777 / 25`.
4. File aset `modules/m03_dq_quarantine_audit/solution/superset_m03_dq_charts.zip`
   berisi `manifest.json` dan dua definisi chart di atas
   (`charts/m03_dq_error_count_by_rule_severity.json`,
   `charts/m03_pass_vs_quarantine_rate_by_source.json`) yang selaras dengan
   langkah UI ini.

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `Fields '0' used in the condition are not found` | `rightvalue` Filter Rows adalah nama field, bukan konstanta | Bandingkan dengan field pembanding dari SQL: `zero_const`, `one_const`, `email_pattern` |
| Semua baris POS Day 3 masuk `STR_STORE_EXISTS` | Lookup membaca `stg.stores` yang difilter `_batch_name='day3'` (delta master kosong) | `Read Stores`: `SELECT DISTINCT store_id FROM stg.stores` tanpa filter batch |
| `audit_sk` NULL / FK error saat menulis ODS | Pipeline DQ dijalankan sebelum `pl_meta_start_audit` | Jalankan workflow utuh; subquery `MAX(audit_sk)` per `batch_name` butuh baris audit `RUNNING` |
| Golden record CRM berisi email rusak | Duplikat Day 3 memang `updated_at` terbaru (`rn = 1`, newest wins) | Perilaku benar: event `COL_EMAIL_FORMAT` diterbitkan, email dinormalisasi Finish Audit menjadi `invalid@unknown.local` |
| `dq_pass_rate` tidak 100/96.78 | `rows_extracted`/`rows_rejected` dihitung manual keliru | Pakai definisi modul: extracted = line POS + CRM terstaging; rejected = quarantine saja (WARNING tidak dihitung) |
| Jumlah ODS berlipat saat rerun | `Clean Prior Batch` tidak menghapus batch aktif | Cek SQL `Clean Prior Batch`: delete berdasarkan `batch_name` aktif sebelum insert audit baru |

## Verifikasi Mandiri

```powershell
python modules/m03_dq_quarantine_audit/verify.py --mode solution
python modules/m03_dq_quarantine_audit/verify.py --mode workspace
python scripts/checkpoint.py --prepare m04
```

Verifier menjalankan ulang Day 1 bersih, Day 3 dirty, idempotensi kedua
batch, integritas FK `audit_sk`, view BI, dan checkpoint m04 secara live.
