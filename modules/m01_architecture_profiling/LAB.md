# Lab 01 - Arsitektur Kimball, Bus Matrix & Source Data Profiling

Lab ini membangun pipeline profiling pertama di Apache Hop dan menyimpan hasilnya
ke `meta.source_profile_snapshot`. Semua langkah harus mengikuti nama transform
dan konfigurasi yang sama dengan solusi referensi agar verifier dapat
membandingkan hasilnya.

> **Prasyarat**: Phase 00 lulus, stack Docker `healthy`, dan
> `python scripts/checkpoint.py --prepare m01` berhasil.

## Persiapan

```powershell
python scripts/checkpoint.py --prepare m01
docker compose -f infra/docker-compose.yml ps
```

Ekspektasi: `pg-oltp`, `pg-dw`, `hop-web`, dan `superset` berstatus `healthy`.

---

## Part 1 - Inspeksi Skema 3NF dan Data Profiling SQL

### 1.1 Lihat struktur tabel sumber

```powershell
docker compose -f infra/docker-compose.yml exec -T pg-oltp `
  psql -U oltp_user -d novaretail_oltp -c "\d products"

docker compose -f infra/docker-compose.yml exec -T pg-oltp `
  psql -U oltp_user -d novaretail_oltp -c "\d pos_transaction_items"
```

Perhatikan natural key `products.sku_code` dan `pos_transaction_items.sku_code`.
Keduanya akan menjadi bahan profiling utama modul ini.

### 1.2 Jalankan koleksi query profiling

Buka file `modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql`
dan jalankan query satu per satu. Fokus pada lima pemeriksaan berikut:

1. **Row count** seluruh tabel sumber.
2. **NULL check** pada `sku_code`, `category_id`, dan `unit_price`.
3. **Cardinality** `region`, `price_tier`, `channel_code`, `payment_method`.
4. **Orphan FK check** produk -> kategori, item POS -> produk, transaksi -> toko.
5. **Date range** transaksi POS dan e-commerce.

Contoh menjalankan query orphan FK:

```sql
SELECT COUNT(*) AS orphan_pos_item_sku
FROM pos_transaction_items i
LEFT JOIN products p ON p.sku_code = i.sku_code
WHERE i.sku_code IS NOT NULL
  AND p.sku_code IS NULL;
```

### 1.3 Catat baseline Day 1

| Sumber | `row_count` | `null_key_count` | `min_metric_val` | `max_metric_val` |
|---|---|---|---|---|
| `products` | `150` | `0` | `33836.99` | `3096012.96` |
| `pos_transaction_items` | `21000` | `0` | `33836.99` | `3096012.96` |

Angka ini nanti harus sama dengan isi `meta.source_profile_snapshot`.

---

## Part 2 - Verifikasi Project Apache Hop

Buka `http://localhost:8080/ui`.

### 2.1 Project dan environment

1. Pastikan project **`novaretail`** aktif.
2. Pastikan environment **`dev`** terpilih.
3. Buka folder `metadata/rdbms` dan cek dua koneksi:

| Nama koneksi | Tipe | Host | Port | Database | User |
|---|---|---|---|---|---|
| `oltp_db` | PostgreSQL | `pg-oltp` | `5432` | `novaretail_oltp` | `oltp_user` |
| `dw_db` | PostgreSQL | `pg-dw` | `5432` | `novaretail_dw` | `dw_user` |

4. Klik **Test connection** pada masing-masing koneksi. Keduanya harus berhasil.

> Jika koneksi gagal dari Hop CLI, pastikan service `hop-cli` berada di network
> Compose yang sama (tidak memakai `network_mode: default`).

### 2.2 Cek environment variables

File `hop/project/env-dev.json` harus memuat `OLTP_HOST`, `OLTP_DB`,
`DW_HOST`, `DW_DB`, dan `LANDING_DIR`. Metadata koneksi memakai variabel
`${OLTP_*}` dan `${DW_*}` agar tidak ada credential hardcoded di pipeline.

---

## Part 3 - Membangun Pipeline `pl_m01_source_profile.hpl`

Buat pipeline baru di **`hop/project/workspace/m01/`** dengan nama
`pl_m01_source_profile.hpl`. Susun **12 transform** berikut.

### 3.1 Dua cabang sumber

| Transform | Tipe | Konfigurasi utama |
|---|---|---|
| `Read Products` | Table Input | Connection `oltp_db`; SQL `SELECT sku_code, unit_price FROM public.products` |
| `Tag Products` | Add Constants | Field `source_name`, tipe `String`, value `products` |
| `Profile Products` | Group By | Group field `source_name`; agregat `row_count`=`COUNT_ALL`(`sku_code`), `non_null_sku`=`COUNT_ANY`(`sku_code`), `min_metric_val`=`MIN`(`unit_price`), `max_metric_val`=`MAX`(`unit_price`) |
| `Calc Null Products` | Calculator | `SUBTRACT`: `row_count` - `non_null_sku` -> field `null_key_count`, tipe `Integer` |
| `Prep Products` | Select Values | Select & Alter: `source_name`, `row_count`, `null_key_count`, `min_metric_val`, `max_metric_val`; **Include unspecified fields = N** |
| `Read POS Items` | Table Input | Connection `oltp_db`; SQL `SELECT sku_code, unit_price FROM public.pos_transaction_items` |
| `Tag POS Items` | Add Constants | Field `source_name`, tipe `String`, value `pos_transaction_items` |
| `Profile POS Items` | Group By | Group field `source_name`; agregat sama seperti `Profile Products` |
| `Calc Null POS Items` | Calculator | `SUBTRACT`: `row_count` - `non_null_sku` -> `null_key_count`, tipe `Integer` |
| `Prep POS Items` | Select Values | Select & Alter lima kolom yang sama; **Include unspecified fields = N** |

### 3.2 Gabungkan dan tulis

| Transform | Tipe | Konfigurasi utama |
|---|---|---|
| `Append Profiles` | Append | Head = `Prep Products`; Tail = `Prep POS Items` |
| `Write Profiles` | Table Output | Connection `dw_db`; schema `meta`; table `source_profile_snapshot`; **Truncate table = Y**; **Specify database fields = N**; Use batch = Y |

### 3.3 Alur hop

```text
Read Products -> Tag Products -> Profile Products -> Calc Null Products -> Prep Products ------\
                                                                                                -> Append Profiles -> Write Profiles
Read POS Items -> Tag POS Items -> Profile POS Items -> Calc Null POS Items -> Prep POS Items --/
```

### 3.4 Layout dan notepad

- Gunakan grid 32px, alur S-Curve: baris produk di `yloc=160`, baris POS di
  `yloc=320`, `Append Profiles` dan `Write Profiles` di `yloc=256`.
- Wajib ada tiga notepad: `#Story`, `#HowToTest`, dan `#Author` (sertakan
  atribusi AI Agent).
- Nama transform maksimum 20 karakter dan tidak boleh diawali tipe transform.

### 3.5 DDL tabel target

Jalankan:

```powershell
Get-Content modules/m01_architecture_profiling/sql/01_create_profile_table.sql |
  docker compose -f infra/docker-compose.yml exec -T pg-dw `
  psql -U dw_user -d novaretail_dw
```

Atau jalankan file SQL tersebut dari SQL client PostgreSQL DW.

---

## Part 4 - Eksekusi, Inspeksi, dan Superset

### 4.1 Jalankan pipeline

Dari Hop Web, buka pipeline workspace lalu klik **Run**. Dari CLI:

```powershell
docker compose -f infra/docker-compose.yml run --rm hop-cli `
  hop-run.sh -j novaretail -e dev -r local `
  -f /files/project/solution/m01/pl_m01_source_profile.hpl
```

### 4.2 Inspeksi hasil

```sql
SELECT source_name, row_count, null_key_count,
       min_metric_val, max_metric_val, profiled_at
FROM meta.source_profile_snapshot
ORDER BY source_name;
```

Ekspektasi:

| `source_name` | `row_count` | `null_key_count` | `min_metric_val` | `max_metric_val` |
|---|---|---|---|---|
| `pos_transaction_items` | `21000` | `0` | `33836.99` | `3096012.96` |
| `products` | `150` | `0` | `33836.99` | `3096012.96` |

Jalankan pipeline **dua kali**. Karena `Write Profiles` memakai
**Truncate table = Y**, hasilnya harus tetap tepat 2 baris (idempoten).

### 4.3 Apache Superset SQL Lab

1. Buka `http://localhost:8088` dan login `admin` / `admin`.
2. Masuk ke **SQL Lab** -> **SQL Editor**.
3. Pilih database **`NovaRetail DW (PostgreSQL)`**.
4. Jalankan:

```sql
SELECT source_name, row_count, null_key_count,
       min_metric_val, max_metric_val, profiled_at
FROM meta.source_profile_snapshot
ORDER BY source_name;
```

5. Pastikan dua baris di atas tampil dengan angka yang sama.

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `Error connecting to database [${DW_DB}]` | Hop CLI berada di network default | Hapus `network_mode: default` dari service `hop-cli`, lalu jalankan ulang |
| Variabel Hop tidak ter-resolve | `env-dev.json` tidak dimuat | Pastikan environment `dev` terdaftar dan file `env-dev.json` ada di root project |
| `relation "meta.source_profile_snapshot" does not exist` | DDL belum dijalankan | Jalankan `01_create_profile_table.sql` |
| Pipeline sukses tetapi tabel kosong | `Write Profiles` gagal / truncate tanpa insert | Cek log transform `Write Profiles` di Hop Web |
| `null_key_count` negatif | `COUNT_ANY` bukan count non-NULL | Pastikan tipe agregat `COUNT_ANY` dan Calculator `SUBTRACT` benar |
| Superset connection test gagal | Kredensial DW salah | Cek `DW_USER` / `DW_PASSWORD` di `infra/.env` dan metadata `dw_db` |

## Verifikasi Mandiri

```powershell
# Solusi referensi
python modules/m01_architecture_profiling/verify.py --mode solution

# Pipeline peserta di workspace/m01
python modules/m01_architecture_profiling/verify.py --mode workspace
```

Verifier memeriksa metadata Hop, validitas XML dan standar pipeline, DDL,
eksekusi pipeline, angka snapshot, idempotensi, koneksi Superset, dan
`checkpoint.py --prepare m02`.
