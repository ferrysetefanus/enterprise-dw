# Lab 02 - Staging Area, Incremental Watermark & Multi-Source Extraction

Lab ini membangun staging area `stg.*`, tabel watermark `meta.etl_watermark`,
dan workflow `wf_extract_all.hwf`. Semua pipeline dibuat di
`hop/project/workspace/m02/` dengan nama file dan transform yang sama seperti
solusi referensi.

> **Prasyarat**: Modul 01 lulus, stack Docker `healthy`, dan
> `python scripts/checkpoint.py --prepare m02` berhasil.

## Persiapan

```powershell
python scripts/checkpoint.py --prepare m02
Get-Content modules/m02_staging_extraction/sql/01_create_staging_and_watermark.sql |
  docker compose -f infra/docker-compose.yml exec -T pg-dw `
  psql -U dw_user -d novaretail_dw
```

Ekspektasi: schema `stg` berisi 15 tabel dan `meta.etl_watermark` berisi 15 baris
dengan `last_watermark_ts = 1970-01-01 00:00:00`.

---

## Part 1 - Inspeksi DDL

Buka `modules/m02_staging_extraction/sql/01_create_staging_and_watermark.sql`.
Perhatikan:

1. Setiap tabel staging menyalin kolom sumber dan menambahkan `_batch_name`
   serta `_extracted_at`.
2. Tidak ada PK/FK di `stg.*`; data kotor harus bisa masuk.
3. `meta.etl_watermark` di-seed untuk 15 sumber (`11 OLTP + 4 file`).

Cek hasil:

```sql
SELECT source_name, last_watermark_ts, last_batch_name
FROM meta.etl_watermark ORDER BY source_name;
```

---

## Part 2 - Membangun Pipeline

### 2.1 Pola dasar ekstraksi OLTP

Semua pipeline OLTP memakai pola enam transform per entitas:

| Urutan | Nama transform | Tipe | Konfigurasi |
|---|---|---|---|
| 0 | `Read Watermarks` | Table Input | Connection `dw_db`; SQL `SELECT source_name, last_watermark_ts FROM meta.etl_watermark`; **Advanced > Distribute = Copy** (`<distribute>N</distribute>`) karena output dipakai beberapa Stream Lookup |
| 1 | `Read <Entity>` | Table Input | Connection `oltp_db`; SQL memilih kolom sumber + `'${BATCH_NAME}' AS _batch_name` + `'<table>' AS source_name`; **Variables active = Y** |
| 2 | `Lookup <Entity>` | Stream Lookup | Lookup stream `Read Watermarks`; key `source_name`; value `last_watermark_ts` (Timestamp) |
| 3 | `Keep <Entity>` | Filter Rows | `updated_at > last_watermark_ts`; `send_true_to` = `Prep <Entity>` |
| 4 | `Prep <Entity>` | Select Values | Select & Alter kolom sumber + `_batch_name`; **Include unspecified fields = N** |
| 5 | `Write <Entity>` | Table Output | Connection `dw_db`; schema `stg`; table `<table>`; **Truncate = N**; **Specify database fields = N**; Use batch = Y |

> **Penting**: `Read Watermarks` harus mengirim **copy** baris ke setiap Stream
> Lookup. Jika dibiarkan default (Distribute), hanya sebagian lookup yang
> menerima watermark dan filter akan meloloskan semua baris.

Pemetaan entitas ke pipeline (setiap file maksimum 16 transform):

| File pipeline | Entitas |
|---|---|
| `pl_stg_extract_oltp_master.hpl` | `categories`, `products` |
| `pl_stg_extract_oltp_master_ref.hpl` | `stores`, `employees` |
| `pl_stg_extract_oltp_tx.hpl` | `pos_transactions`, `ecom_orders`, `purchase_orders` |
| `pl_stg_extract_oltp_tx_items.hpl` | `pos_transaction_items`, `ecom_order_items` |
| `pl_stg_extract_oltp_tx_inventory.hpl` | `inventory_snapshots`, `purchase_order_items` |

Nama transform mengikuti label pendek berikut agar tetap <=20 karakter:

| Entitas | Read | Lookup | Keep | Prep | Write |
|---|---|---|---|---|---|
| `categories` | `Read Categories` | `Lookup Categories` | `Keep Categories` | `Prep Categories` | `Write Categories` |
| `products` | `Read Products` | `Lookup Products` | `Keep Products` | `Prep Products` | `Write Products` |
| `stores` | `Read Stores` | `Lookup Stores` | `Keep Stores` | `Prep Stores` | `Write Stores` |
| `employees` | `Read Employees` | `Lookup Employees` | `Keep Employees` | `Prep Employees` | `Write Employees` |
| `pos_transactions` | `Read POS Headers` | `Lookup POS Headers` | `Keep POS Headers` | `Prep POS Headers` | `Write POS Headers` |
| `pos_transaction_items` | `Read POS Items` | `Lookup POS Items` | `Keep POS Items` | `Prep POS Items` | `Write POS Items` |
| `ecom_orders` | `Read Ecom Orders` | `Lookup Ecom Orders` | `Keep Ecom Orders` | `Prep Ecom Orders` | `Write Ecom Orders` |
| `ecom_order_items` | `Read Ecom Items` | `Lookup Ecom Items` | `Keep Ecom Items` | `Prep Ecom Items` | `Write Ecom Items` |
| `inventory_snapshots` | `Read Inventory` | `Lookup Inventory` | `Keep Inventory` | `Prep Inventory` | `Write Inventory` |
| `purchase_orders` | `Read PO Headers` | `Lookup PO Headers` | `Keep PO Headers` | `Prep PO Headers` | `Write PO Headers` |
| `purchase_order_items` | `Read PO Items` | `Lookup PO Items` | `Keep PO Items` | `Prep PO Items` | `Write PO Items` |

### 2.2 `pl_stg_prepare_batch.hpl`

Dua transform:

1. `One Row` - Row Generator, limit 1.
2. `Clean Batch` - Execute SQL Script, connection `dw_db`, **Variable
   substitution = Y**, SQL berisi:

- `DELETE` batch aktif untuk 11 tabel OLTP **hanya jika** watermark sumber
  belum mencatat batch tersebut.
- `DELETE` batch aktif untuk 4 tabel file (selalu, karena file dibaca penuh).

### 2.3 `pl_stg_extract_csv.hpl`

Dua cabang, 8 transform:

| Cabang | Transform |
|---|---|
| CRM | `Read CRM` (CSV File Input) -> `Tag CRM` (Get Variable) -> `Prep CRM` (Select Values) -> `Write CRM` (Table Output) |
| Promotions | `Read Promos` -> `Tag Promos` -> `Prep Promos` -> `Write Promos` |

Konfigurasi `Read CRM`:

- File: `${LANDING_DIR}/${BATCH_NAME}/crm_customers_${BATCH_NAME}.csv`
- Separator `,`, enclosure `"`, header `Y`, encoding `UTF-8`
- `registration_date` Date `yyyy-MM-dd`; `updated_at` Timestamp
  `yyyy-MM-dd HH:mm:ss`

`Tag CRM` adalah **Get Variable** dengan `_batch_name = ${BATCH_NAME}`.

### 2.4 `pl_stg_extract_json.hpl`

Dua cabang, 8 transform:

| Cabang | Transform |
|---|---|
| Vendor | `Read Vendors` (JSON Input) -> `Tag Vendors` -> `Prep Vendors` -> `Write Vendors` |
| FX | `Read FX Rates` -> `Tag FX Rates` -> `Prep FX Rates` -> `Write FX Rates` |

Konfigurasi `Read Vendors`:

- File: `${LANDING_DIR}/${BATCH_NAME}/vendor_catalog_${BATCH_NAME}.json`
- Root JSON adalah array; setiap path memakai wildcard `$.*.<field>`, contoh
  `$.*.vendor_code`, `$.*.payment_terms_days`, `$.*.updated_at`.
- `Do not fail if no file = Y`; `Ignore missing path = Y`.

`Read FX Rates` memakai `$.*.rate_date`, `$.*.from_currency`,
`$.*.to_currency`, `$.*.exchange_rate`.

### 2.5 `pl_stg_update_watermark.hpl`

Dua transform:

1. `One Row` - Row Generator.
2. `Advance Watermarks` - Execute SQL Script, connection `dw_db`, variable
   substitution Y. SQL berisi 15 `UPDATE meta.etl_watermark`:

- 11 sumber OLTP: `MAX(updated_at)` dari `stg.<table>` untuk batch aktif.
- 3 file CSV/JSON: `MAX(updated_at)` dari `stg.<table>`.
- `fx_rates`: `MAX(rate_date)`.

Watermark hanya maju jika `MAX(...)` tidak NULL. Pipeline ini dijalankan
**setelah** semua extractor sukses.

---

## Part 3 - Workflow `wf_extract_all.hwf`

Susun 12 action:

```text
START
 -> WRITE_TO_LOG (BATCH_NAME)
 -> Prepare Batch
 -> Extract Master
 -> Extract Master Ref
 -> Extract TX
 -> Extract TX Items
 -> Extract TX Inventory
 -> Extract CSV
 -> Extract JSON
 -> Advance Watermark
 -> SUCCESS
```

Ketentuan:

- Setiap action `PIPELINE` memakai `wait_until_finished=Y`,
  `run_configuration=local`, dan `pass_all_parameters=Y`.
- File pipeline memakai `${PROJECT_HOME}/solution/m02/<file>.hpl` pada solusi
  referensi; di workspace peserta ganti dengan
  `${PROJECT_HOME}/workspace/m02/<file>.hpl`.
- Wajib ada notepad `#Story`, `#HowToTest`, `#Author`.
- Jumlah action <15.

---

## Part 4 - Eksekusi Day 1 dan Day 2

### 4.1 Day 1

```powershell
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m02/wf_extract_all.hwf -p BATCH_NAME=day1
```

Cek staging:

```sql
SELECT 'products' AS t, COUNT(*) FROM stg.products WHERE _batch_name='day1'
UNION ALL SELECT 'pos_transactions', COUNT(*) FROM stg.pos_transactions WHERE _batch_name='day1'
UNION ALL SELECT 'pos_transaction_items', COUNT(*) FROM stg.pos_transaction_items WHERE _batch_name='day1'
UNION ALL SELECT 'ecom_orders', COUNT(*) FROM stg.ecom_orders WHERE _batch_name='day1'
UNION ALL SELECT 'crm_customers', COUNT(*) FROM stg.crm_customers WHERE _batch_name='day1';
```

Ekspektasi Day 1:

| Tabel | Baris |
|---|---|
| `stg.categories` | `34` |
| `stg.products` | `150` |
| `stg.stores` | `12` |
| `stg.employees` | `60` |
| `stg.pos_transactions` | `7000` |
| `stg.pos_transaction_items` | `21000` |
| `stg.ecom_orders` | `1500` |
| `stg.ecom_order_items` | `4000` |
| `stg.inventory_snapshots` | `10800` |
| `stg.purchase_orders` | `600` |
| `stg.purchase_order_items` | `1200` |
| `stg.crm_customers` | `500` |
| `stg.promotions` | `15` |
| `stg.vendor_catalog` | `20` |
| `stg.fx_rates` | `270` |

Jalankan ulang workflow `BATCH_NAME=day1`; jumlah baris harus tetap sama
(idempoten).

### 4.2 Day 2 incremental

```powershell
python scripts/data_generator.py --batch day2
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m02/wf_extract_all.hwf -p BATCH_NAME=day2
```

Ekspektasi delta `_batch_name='day2'`:

| Tabel | Baris | Catatan |
|---|---|---|
| `stg.products` | `8` | 5 SCD + 3 typo |
| `stg.pos_transactions` | `80` | 78 baru + 2 soft-delete |
| `stg.pos_transaction_items` | `234` | line item baru |
| `stg.ecom_orders` | `217` | 200 progress + 17 baru |
| `stg.ecom_order_items` | `34` | line item baru |
| `stg.inventory_snapshots` | `120` | snapshot Day 2 |
| `stg.crm_customers` | `500` | file penuh batch day2 |
| `stg.promotions` | `15` | file penuh |
| `stg.vendor_catalog` | `20` | file penuh |
| `stg.fx_rates` | `3` | kurs Day 2 |
| Master & PO lain | `0` | tidak ada perubahan |

Cek soft-delete:

```sql
SELECT transaction_id, is_deleted
FROM stg.pos_transactions
WHERE _batch_name='day2' AND is_deleted
ORDER BY transaction_id;
```

Ekspektasi: `(123, TRUE)` dan `(456, TRUE)`.

Cek watermark:

```sql
SELECT source_name, last_watermark_ts, last_batch_name
FROM meta.etl_watermark ORDER BY source_name;
```

Sumber yang berubah harus `last_batch_name='day2'` dan watermark bergerak ke
timestamp Day 2. Jalankan ulang workflow `day2`; jumlah baris harus tetap sama.

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| Semua baris lolos filter | `Read Watermarks` ter-distribute ke banyak lookup | Set `distribute=N` (Copy) pada `Read Watermarks` |
| `No file(s) specified` pada JSON Input | `<file>` dibungkus `<files>` | Gunakan `<file>` langsung di bawah `<transform>` |
| JSON hanya membaca 3 baris | Path array memakai `$.[*]` | Gunakan `$.*.<field>` untuk root array |
| `_batch_name` berisi `${BATCH_NAME}` | Add Constants tidak melakukan substitusi | Gunakan Get Variable untuk `_batch_name` |
| Watermark tidak maju | `MAX(updated_at)` NULL atau pipeline watermark tidak dijalankan | Jalankan `Advance Watermark` setelah semua extractor |
| Row count berlipat saat re-run | Prepare tidak menghapus/watermark-aware | Cek SQL `Clean Batch` dan `last_batch_name` |
| Cross-database error | Satu SQL menggabungkan `pg-oltp` dan `pg-dw` | Pisahkan Table Input dan gunakan Stream Lookup |

## Verifikasi Mandiri

```powershell
python modules/m02_staging_extraction/verify.py --mode solution
python modules/m02_staging_extraction/verify.py --mode workspace
python scripts/checkpoint.py --prepare m03
```

Verifier menjalankan ulang Day 1, Day 2, soft-delete, idempotensi, watermark,
dan checkpoint m03 secara live.
