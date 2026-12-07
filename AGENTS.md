# AGENTS.md — AI Agent Instructions for `enterprise-dw`

Repositori ini dirancang untuk dibangun secara bertahap (1 Fase = 1 GitHub Issue = 1 Sesi/Subagent) dengan standar verifikasi deterministik.

## Aturan Wajib Sebelum Menulis Kode
1. **Baca Single Source of Truth (SSOT)**:
   - `docs/ARCHITECTURE.md` — Kontrak nama service Docker, port, database, 5 schema (`stg`, `dq`, `ods`, `dw`, `meta`), tabel, kolom kunci, Unknown member (`-1`/`-2`), dan generator data multi-hari.
   - `docs/DEVELOPMENT_PLAN.md` — SOP 6-langkah eksekusi, graf dependensi, dan template wajib `README.md` + `LAB.md` + `verify.py`.
   - `docs/tasks/PHASE_XX_*.md` — Kontrak spesifik fase/issue yang sedang Anda kerjakan.
2. **Standar Apache Hop**:
   - Seluruh file `.hpl` wajib `< 20` transforms; seluruh file `.hwf` wajib `< 15` actions.
   - Patuhi layout S/U-Curve (150px grid), wajib menyertakan `<notepads>` (`#Story`, `#HowToTest`, `#Author`), utamakan native transforms daripada scripting, gunakan variabel `${PROJECT_HOME}` / `${LANDING_DIR}` (tanpa hardcode path lokal), dan awali setiap `.hwf` dengan `WRITE_TO_LOG`.
   - Jika environment Anda memiliki skill `apache-hop-development`, **WAJIB** baca `SKILL.md` dan `STANDARDS.md` terlebih dahulu.
3. **Verifikasi Live Wajib (Zero Unverified Code)**:
   - Setiap perubahan fase harus dibuktikan dengan eksekusi nyata terhadap Docker Compose (`pg-oltp`, `pg-dw`, `hop-cli`, `superset`) dan menjalankan `python modules/mXX_.../verify.py --mode solution` hingga **exit code `0`** dengan semua cek `[PASS]`.
   - Jangan pernah menandai issue selesai jika verifikasi hanya berupa cek statis.
4. **Anti-Drift Dokumentasi Lab**:
   - Setiap nama file, tabel, kolom, konfigurasi transform Apache Hop, dan nama chart/dataset Superset pada `modules/mXX_.../LAB.md` **harus 100% identik** dengan reference `solution/` dan assertion di `verify.py`.
5. **Bahasa**:
   - Narasi panduan (`README.md`, `LAB.md`) dalam Bahasa Indonesia natural dengan istilah teknis Kimball/DW tetap Bahasa Inggris.
   - Seluruh nama objek teknis (tabel SQL, kolom, file, kode Python, pipeline/workflow Hop) dalam Bahasa Inggris standar industri.
6. **Jaga Kebersihan Git**:
   - Jangan pernah men-commit folder `resource/`, file `.env`, atau data hasil generate di `data/landing/`.
