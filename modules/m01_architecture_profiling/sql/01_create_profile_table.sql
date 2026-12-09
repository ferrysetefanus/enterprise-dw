-- =============================================================================
-- Modul 01 - Source Data Profiling snapshot
-- Target: PostgreSQL DW (novaretail_dw), schema meta
-- =============================================================================

CREATE TABLE IF NOT EXISTS meta.source_profile_snapshot (
    profile_id      BIGSERIAL PRIMARY KEY,
    source_name     VARCHAR(80)  NOT NULL,
    row_count       BIGINT       NOT NULL CHECK (row_count >= 0),
    null_key_count  BIGINT       NOT NULL CHECK (null_key_count >= 0),
    min_metric_val  NUMERIC(14, 2),
    max_metric_val  NUMERIC(14, 2),
    profiled_at     TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_source_profile_snapshot_source
    ON meta.source_profile_snapshot (source_name, profiled_at DESC);

COMMENT ON TABLE meta.source_profile_snapshot IS
    'Ringkasan hasil Data Profiling per sumber OLTP (Kimball ETL Subsystem 1)';
COMMENT ON COLUMN meta.source_profile_snapshot.null_key_count IS
    'Jumlah baris yang natural/business key-nya NULL (mis. sku_code)';
