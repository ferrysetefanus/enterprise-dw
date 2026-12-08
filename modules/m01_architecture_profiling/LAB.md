# LAB 01 — Arsitektur Kimball, Bus Matrix & Source Data Profiling

Panduan ini membangun artefak Modul 01 **dari nol**. Setiap nama file, koneksi, transform, dan
nilai verifikasi di sini identik dengan `solution/m01/` dan assertion `verify.py`.

---

## Persiapan

### 1. Reset checkpoint Day 1

```bash
python scripts/checkpoint.py --prepare m01
```

Perintah ini mengosongkan `pg-oltp` dan kelima schema `pg-dw`, lalu memuat batch `day1`.
Pastikan exit code `0` dan seluruh baris `[PASS]`.

### 2. Pastikan seluruh container aktif

```bash
docker compose -f infra/docker-compose.yml ps
```

Yang wajib `healthy`/`running`: `pg-oltp`, `pg-dw`, `hop-web`, `superset`. Container
`hop-cli` memang berstatus `running` (mode idle) dan dipakai lewat `docker compose run --rm`.

### 3. Cek baseline OLTP

```bash
docker compose -f infra/docker-compose.yml exec -T pg-oltp \
  psql -U oltp_user -d novaretail_oltp -c \
  "SELECT (SELECT COUNT(*) FROM products) AS products,
          (SELECT COUNT(*) FROM pos_transaction_items) AS pos_items;"
```

Nilai yang benar: `products = 150`, `pos_items = 20025`.

---

## Part 1 — Inspeksi 3NF & Data Profiling di PostgreSQL

### 1.1 Inspeksi skema sumber

```bash
docker compose -f infra/docker-compose.yml exec -T pg-oltp \
  psql -U oltp_user -d novaretail_oltp -c "\dt"
```

Ada 11 tabel OLTP. Perhatikan bahwa tabel saling berelasi lewat natural key/PK operasional
(`product_id`, `sku_code`, `store_id`, `transaction_id`) — ini adalah model **3NF**, bukan star
schema.

### 1.2 Jalankan koleksi query profiling

Query referensi tersedia di `modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql`.
Jalankan seluruhnya sekaligus:

**PowerShell**

```powershell
Get-Content modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql -Raw |
  docker compose -f infra/docker-compose.yml exec -T pg-oltp `
    psql -U oltp_user -d novaretail_oltp -v ON_ERROR_STOP=1 -f -
```

**Bash / Git Bash**

```bash
docker compose -f infra/docker-compose.yml exec -T pg-oltp \
  psql -U oltp_user -d novaretail_oltp -v ON_ERROR_STOP=1 -f - \
  < modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql
```

### 1.3 Interpretasi hasil profiling

| Kategori | Query | Temuan Day 1 yang harus Anda pahami |
|---|---|---|
| Row count | Blok 1 | `products=150`, `pos_transaction_items=20025` |
| Null check | Blok 2 | `sku_code` produk tidak null; line item boleh null di sumber (disiapkan untuk dirty data Day 3) |
| Cardinality | Blok 3 | `sku_code` unik per produk; `category_id`, `price_tier` low-cardinality |
| Orphan FK | Blok 4 | Nol orphan pada Day 1; orphan baru muncul di Day 3 (`store_id = 9999`) |
| Date range | Blok 5 | Transaksi POS `2025-01-01` s.d. `2025-03-31` |
| Distribution | Blok 6 | Kombinasi `payment_method`, `delivery_type`, `is_gift_wrapped`, `receipt_type` → calon `dim_junk_sales` |

> **Kesimpulan penting:** row count dan range harga ini menjadi angka eksak yang nanti harus
> muncul di `meta.source_profile_snapshot`. Jika pipeline Anda menghasilkan angka berbeda,
> jangan menambal dengan hardcode — perbaiki query/branch yang salah.

---

## Part 2 — Setup Project, Environment & Metadata Apache Hop

### 2.1 Buka Hop Web

Buka `http://localhost:8080/ui`. Project `novaretail` dan environment `dev` sudah terdaftar
otomatis oleh container (lihat `infra/hop-cli/entrypoint.sh`).

Verifikasi dari terminal:

```bash
docker compose -f infra/docker-compose.yml exec -T hop-cli \
  /opt/hop/hop-conf.sh -pl
docker compose -f infra/docker-compose.yml exec -T hop-cli \
  /opt/hop/hop-conf.sh -el
```

### 2.2 Pahami struktur metadata RDBMS

File connection ada di `hop/project/metadata/rdbms/`. Format JSON Hop 2.10 untuk PostgreSQL
**wajib** memakai key plugin `PostgreSQL` di dalam objek `rdbms`, sedangkan `name` di luar
adalah nama koneksi:

```json
{
  "rdbms": {
    "PostgreSQL": {
      "databaseName": "${OLTP_DB}",
      "pluginId": "PostgreSQL",
      "accessType": 0,
      "hostname": "${OLTP_HOST}",
      "password": "${OLTP_PASSWORD}",
      "pluginName": "PostgreSQL",
      "port": "${OLTP_PORT}",
      "username": "${OLTP_USER}",
      "attributes": {
        "SUPPORTS_TIMESTAMP_DATA_TYPE": "Y",
        "QUOTE_ALL_FIELDS": "N",
        "SUPPORTS_BOOLEAN_DATA_TYPE": "Y",
        "FORCE_IDENTIFIERS_TO_LOWERCASE": "N",
        "PRESERVE_RESERVED_WORD_CASE": "Y",
        "FORCE_IDENTIFIERS_TO_UPPERCASE": "N",
        "PREFERRED_SCHEMA_NAME": "public"
      },
      "manualUrl": "jdbc:postgresql://${OLTP_HOST}:${OLTP_PORT}/${OLTP_DB}"
    }
  },
  "name": "oltp_db"
}
```

`dw_db.json` memakai pola sama dengan `PREFERRED_SCHEMA_NAME = dw`, `databaseName ${DW_DB}`,
dan `hostname ${DW_HOST}`.

> Jika Anda memakai key `"oltp_db"` sebagai key di dalam `rdbms`, Hop akan gagal dengan pesan
> `Cannot invoke IPlugin.getMainType() because "plugin" is null`. Key di dalam `rdbms` adalah
> **plugin id**, bukan nama koneksi.

### 2.3 Uji koneksi dari Hop

Di Hop Web bukan GUI desktop, gunakan pipeline kecil atau langsung uji lewat CLI setelah
pipeline dibuat pada Part 3. Untuk memastikan driver PostgreSQL tersedia:

```bash
docker compose -f infra/docker-compose.yml exec -T hop-cli \
  ls /opt/hop/plugins/databases/postgresql
```

---

## Part 3 — Membangun Pipeline `pl_m01_source_profile.hpl`

### 3.1 Buat file kerja

Buat folder dan file berikut di project Hop (bisa lewat Hop Web **File → New → Pipeline**,
lalu **Save As**):

```text
hop/project/workspace/m01/pl_m01_source_profile.hpl
```

Pipeline ini memiliki **14 transform** (batas standar `< 20`) dan dua branch paralel:

```text
Branch 1 (y=200, kiri → kanan):
Read Products → Profile Products → Calc Null Products → Tag Products
              → Clear Products → Prep Products → Write Products

Branch 2 (y=500, kanan → kiri):
Read POS Items → Profile POS Items → Calc Null Items → Tag POS Items
               → Clear POS Items → Prep POS Items → Write POS Items
```

### 3.2 Konfigurasi transform branch `products`

| No | Nama transform | Tipe | Konfigurasi eksak |
|---:|---|---|---|
| 1 | `Read Products` | Table Input | Connection `oltp_db`; SQL `SELECT sku_code, unit_price FROM public.products`; Limit `0`; Execute each row `N`. |
| 2 | `Profile Products` | Group By | Group fields: **kosong** (global aggregate). Aggregates: `row_count` = Number of rows (`COUNT_ALL`) subject `sku_code`; `sku_not_null` = Number of values (`COUNT_ANY`) subject `sku_code`; `min_metric_val` = Minimum subject `unit_price`; `max_metric_val` = Maximum subject `unit_price`. |
| 3 | `Calc Null Products` | Calculator | Calculation `SUBTRACT`; Field A `row_count`; Field B `sku_not_null`; New field `null_key_count`; Value type `Integer`. |
| 4 | `Tag Products` | Add Constants | Field `source_name`, type `String`, value `products`. |
| 5 | `Clear Products` | Delete | Connection `dw_db`; Target schema `meta`; Target table `source_profile_snapshot`; Key field name `source_name`, table field `source_name`, condition `=`. |
| 6 | `Prep Products` | Select Values | Select & Alter, urutan: `source_name`, `row_count`, `null_key_count`, `min_metric_val`, `max_metric_val`; Include unspecified fields `N`. |
| 7 | `Write Products` | Table Output | Connection `dw_db`; Schema `meta`; Table `source_profile_snapshot`; Specify database fields `Y`. Mapping: `source_name→source_name`, `row_count→row_count`, `null_key_count→null_key_count`, `min_metric_val→min_metric_val`, `max_metric_val→max_metric_val`. `profiled_at` **tidak** dikirim (memakai DEFAULT `CURRENT_TIMESTAMP`). |

### 3.3 Konfigurasi transform branch `pos_transaction_items`

| No | Nama transform | Tipe | Konfigurasi eksak |
|---:|---|---|---|
| 1 | `Read POS Items` | Table Input | Connection `oltp_db`; SQL `SELECT sku_code, unit_price FROM public.pos_transaction_items`; Limit `0`. |
| 2 | `Profile POS Items` | Group By | Sama seperti `Profile Products`, subject `unit_price` dari line item. |
| 3 | `Calc Null Items` | Calculator | `SUBTRACT` `row_count - sku_not_null` → `null_key_count`. |
| 4 | `Tag POS Items` | Add Constants | `source_name` = `pos_transaction_items`. |
| 5 | `Clear POS Items` | Delete | Key `source_name` pada `meta.source_profile_snapshot`. |
| 6 | `Prep POS Items` | Select Values | Urutan kolom yang sama dengan `Prep Products`. |
| 7 | `Write POS Items` | Table Output | Mapping kolom yang sama ke `meta.source_profile_snapshot`. |

### 3.4 Notepad wajib

Setiap file Hop wajib punya tiga notepad di `yloc = 0`:

- `#Story` — di `xloc=0`, `width=224`, background biru muda.
- `#HowToTest` — di `xloc=256`, `width=352`, background hijau.
- `#Author` — di `xloc=640`, `width=448`, cantumkan `AI Agent` bila dibuat dengan bantuan AI.

Gunakan line break manual; Hop tidak melakukan auto-wrap pada notepad.

### 3.5 Mengapa ada `Delete` per branch?

`meta.source_profile_snapshot` memiliki unique index pada `source_name`. Setiap branch
menghapus baris miliknya sendiri **sebelum** insert, sehingga:

- run pertama: 0 baris dihapus, 1 baris ditambahkan;
- run berikutnya: 1 baris lama dihapus, 1 baris baru ditambahkan;
- dua branch tidak saling menghapus karena key-nya berbeda.

Ini adalah pola **delete-then-insert per natural key**, bukan `TRUNCATE` global yang rawan
race condition saat branch berjalan paralel.

### 3.6 Simpan workflow orkestrasi

Untuk eksekusi berulang dan replay checkpoint, buat juga:

```text
hop/project/solution/m01/wf_m01_source_profile.hwf
```

Workflow berisi 4 action: `Start` → `Log Run Context` (`WRITE_TO_LOG`, mencatat
`${BATCH_NAME}`) → `Profile Sources` (`PIPELINE` ke
`${PROJECT_HOME}/solution/m01/pl_m01_source_profile.hpl`) → `Success`.

---

## Part 4 — Eksekusi, Inspeksi & Superset SQL Lab

### 4.1 Buat tabel snapshot

**PowerShell**

```powershell
Get-Content modules/m01_architecture_profiling/sql/01_create_profile_table.sql -Raw |
  docker compose -f infra/docker-compose.yml exec -T pg-dw `
    psql -U dw_user -d novaretail_dw -v ON_ERROR_STOP=1 -f -
```

**Bash / Git Bash**

```bash
docker compose -f infra/docker-compose.yml exec -T pg-dw \
  psql -U dw_user -d novaretail_dw -v ON_ERROR_STOP=1 -f - \
  < modules/m01_architecture_profiling/sql/01_create_profile_table.sql
```

### 4.2 Jalankan pipeline (workspace Anda)

```bash
docker compose -f infra/docker-compose.yml run --rm hop-cli \
  hop-run.sh -j novaretail -e dev -r local \
  -f /files/project/workspace/m01/pl_m01_source_profile.hpl \
  -p BATCH_NAME=day1
```

Atau jalankan referensi lewat workflow:

```bash
docker compose -f infra/docker-compose.yml run --rm hop-cli \
  hop-run.sh -j novaretail -e dev -r local \
  -f /files/project/solution/m01/wf_m01_source_profile.hwf \
  -p BATCH_NAME=day1
```

Keduanya harus berakhir dengan exit code `0` dan baris log `Workflow execution finished` /
`Pipeline execution finished`.

### 4.3 Inspeksi hasil

```bash
docker compose -f infra/docker-compose.yml exec -T pg-dw \
  psql -U dw_user -d novaretail_dw -c \
  "SELECT source_name, row_count, null_key_count,
          min_metric_val, max_metric_val, profiled_at
   FROM meta.source_profile_snapshot ORDER BY source_name;"
```

Hasil yang benar untuk Day 1:

| source_name | row_count | null_key_count | min_metric_val | max_metric_val |
|---|---:|---:|---:|---:|
| `pos_transaction_items` | 20025 | 0 | 24600.0000 | 853500.0000 |
| `products` | 150 | 0 | 24600.0000 | 853500.0000 |

Jalankan pipeline **sekali lagi**, lalu cek:

```sql
SELECT COUNT(*) AS rows, COUNT(DISTINCT source_name) AS sources
FROM meta.source_profile_snapshot;
```

Harus tetap `rows = 2`, `sources = 2`.

### 4.4 Superset SQL Lab

1. Buka `http://localhost:8088` dan login `admin` / `admin`.
2. Masuk ke **SQL Lab → SQL Editor**.
3. Pada dropdown **Database**, pilih **`NovaRetail DW (PostgreSQL)`**.
4. Pada dropdown **Schema**, pilih `meta`.
5. Jalankan:

```sql
SELECT source_name,
       row_count,
       null_key_count,
       min_metric_val,
       max_metric_val,
       profiled_at
FROM meta.source_profile_snapshot
ORDER BY source_name;
```

6. Pastikan muncul **tepat 2 baris** dengan angka yang sama seperti tabel di 4.3.

> Jika dropdown database kosong, cek health endpoint `http://localhost:8088/health` dan
> pastikan container `superset` serta `pg-dw` berada di network `novaretail`.

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `Driver class '' could not be found ... 'No connection type'` | File metadata tidak terbaca; objek jatuh ke default `NONE`. | Pastikan format wrapper `"rdbms": { "PostgreSQL": { ... } }, "name": "oltp_db"` dan `pluginId = PostgreSQL`. |
| `Cannot invoke "IPlugin.getMainType()" because "plugin" is null` | Key di dalam `rdbms` memakai nama koneksi (`oltp_db`) alih-alih plugin id. | Ganti key menjadi `PostgreSQL`. |
| `Connection refused` / `UnknownHostException` | Memakai `localhost` di dalam container Hop. | Gunakan `${OLTP_HOST}=pg-oltp` dan `${DW_HOST}=pg-dw` (sudah ada di `env-dev.json`). |
| `relation "meta.source_profile_snapshot" does not exist` | DDL belum dijalankan. | Jalankan `01_create_profile_table.sql` (langkah 4.1) sebelum pipeline. |
| `duplicate key value violates unique constraint "ux_source_profile_snapshot_source_name"` | Transform `Delete` tidak dikonfigurasi atau key field salah. | Set key `source_name = source_name` pada `Clear Products` dan `Clear POS Items`. |
| `min_metric_val`/`max_metric_val` kosong | Subject Group By salah (bukan `unit_price`) atau Select Values membuang kolom. | Cek aggregate subject dan urutan kolom di `Select Values`. |
| Hop Web tidak bisa membuka project | Project/environment belum terdaftar. | Jalankan ulang `docker compose ... up -d hop-web`, cek log container. |
| Superset tidak bisa query DW | URI koneksi salah atau pg-dw belum sehat. | Cek `docker compose ps`, lalu login sebagai admin dan uji **Settings → Database Connections**. |

---

## Verifikasi Mandiri

```bash
# Verifikasi artefak Anda di workspace/m01/
python modules/m01_architecture_profiling/verify.py --mode workspace

# Verifikasi solusi referensi (75 checks)
python modules/m01_architecture_profiling/verify.py --mode solution
```

Verifier akan:

1. memeriksa metadata `oltp_db.json`, `dw_db.json`, `local.json`, dan `env-dev.json`;
2. memvalidasi XML pipeline (well-formed, `< 20` transform, notepad lengkap, tanpa hardcoded path);
3. menerapkan DDL snapshot secara live;
4. menjalankan pipeline dua kali untuk membuktikan idempotensi;
5. membandingkan angka snapshot dengan populasi aktual `pg-oltp`;
6. menguji koneksi Superset ke `pg-dw` lewat engine SQLAlchemy yang terdaftar.

Target akhir: **semua baris `[PASS]`, `SUMMARY: 75/75 checks passed`, `RESULT: PASS`, exit code `0`**.

Setelah lulus, lanjutkan ke **Modul 02 — Staging & Multi-Source Extraction**
(`python scripts/checkpoint.py --prepare m02`).
