# Modul 00 — Platform Foundation

Modul ini bukan modul Kimball, melainkan fondasi teknis yang dipakai seluruh
Phase 01–12: Docker Compose, Apache Hop project, generator data deterministik,
checkpoint manager, dan shared verifier library.

## Artefak

| Artefak | Lokasi |
|---|---|
| Docker Compose (pg-oltp, pg-dw, hop-web, hop-cli, superset) | `infra/docker-compose.yml` |
| DDL OLTP 11 tabel | `infra/postgres-oltp/init.sql` |
| DDL 5 schema DW | `infra/postgres-dw/init.sql` |
| Superset bootstrap & koneksi DW | `infra/superset/` |
| Project Apache Hop `novaretail` | `hop/project/` |
| Generator data multi-hari | `scripts/data_generator.py` |
| Checkpoint manager | `scripts/checkpoint.py` |
| Shared verifier library | `scripts/verifier_lib.py` |

## Verifikasi

```powershell
docker compose -f infra/docker-compose.yml up -d --build
python modules/m00_platform_foundation/verify.py --mode solution
```

Verifier menjalankan seluruh Acceptance Criteria Phase 00 dan berakhir dengan
exit code `0` hanya jika semua check `[PASS]`.
