# PHASE 04 (Modul 04) — Core Dimensions, Surrogate Keys, Calendar, Role-Playing & Junk Dimensions

## 1. Tujuan Modul
Membangun lapisan dimensi dasar Presentation Area (`dw.*`) sesuai Kimball Subsystems 10 & 13–14: aturan Surrogate Key & Unknown Members (`-1`, `-2`), Calendar `dim_date` & `dim_time` yang di-generate murni lewat Apache Hop, Role-Playing Views, Junk Dimension (`dim_junk_sales`), serta Conformed Dimensions (`dim_store`, `dim_channel`, `dim_promotion`, `dim_vendor`, `dim_employee`, `dim_currency_rate`).

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_03` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 2 (*Dimension Table Techniques*), Ch. 3 (*Retail Sales Dimensions*)
  - `[ETL-TK]` Ch. 5 (*Basic Structure of a Dimension, Date/Time Dimensions, Surrogate Keys, Junk & Role-Playing*)
  - `[DW-TK]` Ch. 19 (*Subsystems 10, 13–14*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m04_core_dimensions/README.md` — Teori Surrogate Keys, Smart Date Keys, Unknown/N-A Rows (`-1`/`-2`), Role-Playing Views, dan Junk Dimensions.
2. `modules/m04_core_dimensions/LAB.md` — Panduan build-from-scratch lengkap di PostgreSQL & Apache Hop Web UI.
3. `modules/m04_core_dimensions/sql/01_create_core_dimensions.sql` — DDL seluruh tabel berikut + seed baris Unknown (`-1`) dan Not Applicable (`-2`) + Role-Playing Views:
   - `dw.dim_date` (`date_key` PK, rentang 2022-01-01 s.d. 2028-12-31 + `-1` & `-2`)
   - `dw.dim_time` (`time_key` PK, `0000`–`2359` + `-1`)
   - `dw.dim_channel` (`POS`, `ECOM`, `MOBILE_APP`, dll.)
   - `dw.dim_store`
   - `dw.dim_employee`
   - `dw.dim_promotion`
   - `dw.dim_vendor`
   - `dw.dim_junk_sales` (Cartesian produk kombinasi `payment_method` x `delivery_type` x `is_gift_wrapped` x `receipt_type`)
   - `dw.dim_currency_rate`
   - Role-Playing Views: `dw.v_dim_order_date`, `dw.v_dim_paid_date`, `dw.v_dim_packed_date`, `dw.v_dim_shipped_date`, `dw.v_dim_delivered_date`, `dw.v_dim_po_date`.
4. Solusi Apache Hop di `hop/project/solution/m04/`:
   - `pl_dw_dim_date.hpl` — Membangun seluruh 2.557 baris tanggal (2022–2028) memakai `Generate Rows` + `Add Sequence` + `Calculator` + `Formula` (termasuk `fiscal_year`, `fiscal_quarter`, `is_weekend`, hari libur utama Indonesia) -> `Insert / Update` ke `dw.dim_date`.
   - `pl_dw_dim_time.hpl` — Membangun 1.440 menit (`0000`–`2359`) dengan `day_part` (`Morning`/`Afternoon`/`Evening`/`Night`) & `shift_name` -> `Insert / Update` ke `dw.dim_time`.
   - `pl_dw_dim_junk_sales.hpl` — Menghasilkan seluruh kombinasi unik atribut junk (`payment_method`, `delivery_type`, `is_gift_wrapped`, `receipt_type`) -> `Combination Lookup / Update` atau `Insert / Update` ke `dw.dim_junk_sales`.
   - `pl_dw_dim_conformed_core.hpl` — Memuat `dim_store`, `dim_employee`, `dim_promotion`, `dim_vendor`, `dim_channel`, `dim_currency_rate` dari `ods.*` secara idempoten (Type 1 `Insert / Update`, mempertahankan `sk` yang sudah ada dan tidak menimpa baris `-1`/`-2`). *(Pecah menjadi 2 pipeline jika >18 transforms!)*
   - `wf_load_core_dims.hwf` — Orkestrasi seluruh pipeline dimensi dasar.
5. `modules/m04_core_dimensions/verify.py` — Auto-verifier (`--mode solution|workspace`).
6. Update `scripts/checkpoint.py` menambahkan step `m04`.

## 4. Spesifikasi Teknis
- Semua dimensi WAJIB memiliki baris `-1` (`UNKNOWN`) dan `-2` (`N/A`) yang tetap utuh setelah pipeline dijalankan berulang kali.
- `dw.dim_date` harus memiliki tepat `2557 + 2 = 2559` baris (`2022-01-01`..`2028-12-31` termasuk tahun kabisat 2024 & 2028, plus `-1` dan `-2`).
- `dw.dim_time` harus memiliki tepat `1440 + 1 = 1441` baris (`0000`..`2359` plus `-1`).
- Semua baris non-seed di `dim_store`, `dim_employee`, `dim_promotion`, `dim_vendor`, `dim_junk_sales`, `dim_currency_rate` wajib memiliki `audit_sk > 0`.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m04` -> exit code `0`.
2. `python modules/m04_core_dimensions/verify.py --mode solution` -> exit code `0`, semua cek `[PASS]`:
   - Jumlah baris eksak `dim_date` (2559) & `dim_time` (1441).
   - Seed `-1` dan `-2` hadir di seluruh tabel dimensi.
   - Seluruh 6 Role-Playing Views valid & queryable.
   - `dim_junk_sales`, `dim_store` (12 toko + seed), `dim_vendor` (20 vendor + seed), `dim_promotion` (15 promo + seed) terisi akurat dan idempoten saat dijalankan 2 kali.
3. `python scripts/checkpoint.py --prepare m05` berjalan sukses.
