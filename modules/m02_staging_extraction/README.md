# Modul 02 - Staging Area, Multi-Source Extraction & Incremental Watermark

Modul ini membangun **Back Room** ETL: menyalin data sumber heterogen ke schema
`stg` sebelum dibersihkan dan dimodelkan. Fokusnya adalah ekstraksi yang
**idempoten**, **incremental**, dan mampu mendeteksi **soft-delete**.

> **Prasyarat**: Modul 01 lulus 100%.

## 1. Peta Referensi Buku Kimball

| Referensi | Bab / Topik | Dipakai untuk |
|---|---|---|
| `[ETL-TK]` | Ch. 2 - To Stage or Not to Stage, Designing the Staging Area | Peran dan desain staging |
| `[ETL-TK]` | Ch. 3 Part 2 - Extracting Relational Data | Incremental extraction dari OLTP |
| `[ETL-TK]` | Ch. 3 Part 3 - Extracting Flat Files | CSV dan JSON drops |
| `[ETL-TK]` | Ch. 3 Part 3 - Detecting Deletes | Soft-delete dan hard-delete |
| `[DW-TK]` | Ch. 19 - Subsystems 2-3 | Change data capture dan extract system |

## 2. Posisi Staging di Arsitektur 5-Schema

```mermaid
flowchart LR
    OLTP[(pg-oltp\n3NF)] -->|watermark extract| STG[stg.*\nmirror + metadata]
    CSV[CRM & Promo CSV] -->|full file per batch| STG
    JSON[Vendor & FX JSON] -->|full file per batch| STG
    STG -->|Modul 03| DQ[dq.*\nDQ screens]
    DQ --> ODS[ods.*]
    ODS --> DW[dw.*\nstar schema]
    META[(meta.etl_watermark)] -.->|last watermark| OLTP
```

Staging **bukan** tempat modeling. Tujuannya:

1. Mengisolasi sumber dari pipeline transformasi.
2. Menyimpan salinan apa adanya (termasuk data kotor Day 3).
3. Menyediakan titik restart dan audit per batch.
4. Menjadi buffer agar source system tidak dibebani query analitik.

## 3. Full vs Incremental Extraction

| Strategi | Kapan dipakai | Kelebihan | Risiko |
|---|---|---|---|
| **Full snapshot** | Tabel master kecil, file harian | Sederhana, selalu lengkap | Boros I/O dan storage |
| **Incremental high-watermark** | Tabel transaksi besar | Murah, cepat | Perlu watermark dan late-arriving handling |
| **CDC log-based** | Sumber mendukung log | Real-time, menangkap delete | Kompleks, butuh akses log |

Modul ini memakai **high-watermark** pada kolom `updated_at`:

```text
extract rows WHERE updated_at > last_watermark_ts
```

Setelah batch sukses, watermark maju ke `MAX(updated_at)` dari delta yang
berhasil diekstrak. Jika tidak ada delta, watermark tidak berubah.

## 4. Kontrak `meta.etl_watermark`

| Kolom | Tipe | Arti |
|---|---|---|
| `source_name` | `VARCHAR(80)` PK | Nama tabel/file sumber |
| `last_watermark_ts` | `TIMESTAMP` | Batas atas data yang sudah diekstrak |
| `last_batch_name` | `VARCHAR(50)` | Batch terakhir yang sukses |
| `updated_at` | `TIMESTAMPTZ` | Waktu watermark diperbarui |

Seed awal untuk seluruh 15 sumber adalah `1970-01-01 00:00:00`, sehingga batch
`day1` mengekstrak seluruh populasi.

## 5. Tabel Staging

Semua tabel `stg.*` menyalin kolom sumber dan menambahkan:

- `_batch_name` - nama batch (`day1`, `day2`, ...)
- `_extracted_at` - timestamp saat baris masuk staging

| Kelompok | Tabel |
|---|---|
| Master OLTP | `stg.categories`, `stg.products`, `stg.stores`, `stg.employees` |
| Transaksi OLTP | `stg.pos_transactions`, `stg.pos_transaction_items`, `stg.ecom_orders`, `stg.ecom_order_items` |
| Snapshot & PO | `stg.inventory_snapshots`, `stg.purchase_orders`, `stg.purchase_order_items` |
| CSV | `stg.crm_customers`, `stg.promotions` |
| JSON | `stg.vendor_catalog`, `stg.fx_rates` |

Tidak ada PK/FK di staging: data kotor Day 3 (NULL SKU, `store_id=9999`,
duplikat CRM) harus tetap bisa masuk untuk diuji Modul 03.

## 6. Deteksi Delete

Sumber tidak mengirim event delete eksplisit. Modul ini memakai **soft-delete**:

- `pos_transactions.is_deleted` diubah menjadi `TRUE` pada Day 2.
- Kolom `updated_at` ikut berubah sehingga baris tersebut ikut terekstrak oleh
  filter watermark.
- Staging menyimpan `is_deleted = TRUE`; Modul 03/07 yang memutuskan apakah
  fact harus dibalik (reversal) atau diabaikan.

Hard-delete tidak dipakai pada dataset kursus agar riwayat tetap reproducible.

## 7. Idempotensi per Batch

Aturan idempotensi:

1. **OLTP**: jika watermark sudah mencatat batch tersebut (`last_batch_name`),
   baris batch lama dipertahankan dan ekstraksi menghasilkan 0 baris. Jika batch
   baru/parsial, baris batch tersebut dibersihkan lalu diekstrak ulang.
2. **CSV/JSON**: file dibaca penuh per batch. Baris batch aktif selalu dihapus
   lalu dimuat ulang, sehingga re-run tidak menggandakan baris.
3. Workflow selalu menjalankan `Prepare Batch` sebelum pipeline extractor.

Dengan aturan ini, `day1` dan `day2` boleh dijalankan berulang tanpa duplikasi.

## 8. Skenario Bisnis NovaRetail

- **Day 1**: full load 11 tabel OLTP + 4 file landing (500 CRM, 15 promo,
  20 vendor, 270 FX).
- **Day 2**: hanya delta yang berubah:
  - 8 produk (5 SCD + 3 koreksi typo)
  - 80 header POS (78 baru + 2 soft-delete)
  - 234 line item POS baru
  - 217 e-commerce order (200 progress + 17 baru)
  - 34 line item e-commerce baru
  - 120 snapshot inventori
  - 4 file landing dibaca penuh untuk batch `day2`
- **Day 3**: data kotor, late-arriving, dan reversal (akan dipakai Modul 03-09).

## 9. Anti-Pattern

- **Watermark naik sebelum load sukses**: data hilang permanen. Update watermark
  harus menjadi langkah terakhir setelah semua extractor sukses.
- **Menggunakan `>=` tanpa alasan**: baris batas batch sebelumnya ikut
  terekstrak dan duplikat.
- **Truncate seluruh staging**: batch lama hilang; hapus hanya batch aktif.
- **Mengandalkan hard-delete**: source jarang mengirim sinyal delete; gunakan
  soft-delete flag atau snapshot comparison.
- **SQL lintas database di satu `Table Input`**: OLTP dan DW adalah database
  berbeda; gunakan lookup/join stream atau pipeline watermark terpisah.

## 10. Deliverable

| Artefak | Lokasi |
|---|---|
| Teori | `modules/m02_staging_extraction/README.md` |
| Lab | `modules/m02_staging_extraction/LAB.md` |
| DDL staging & watermark | `modules/m02_staging_extraction/sql/01_create_staging_and_watermark.sql` |
| Pipeline referensi | `hop/project/solution/m02/*.hpl` |
| Workflow referensi | `hop/project/solution/m02/wf_extract_all.hwf` |
| Auto-verifier | `modules/m02_staging_extraction/verify.py` |
