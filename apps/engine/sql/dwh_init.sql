CREATE SCHEMA IF NOT EXISTS dwh;

CREATE TABLE IF NOT EXISTS dwh.retail_transactions (
    id VARCHAR PRIMARY KEY,
    customer_id VARCHAR NOT NULL,
    last_status VARCHAR NOT NULL,
    pos_origin VARCHAR NOT NULL,
    pos_destination VARCHAR NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    deleted_at TIMESTAMPTZ,
    dwh_loaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dwh.etl_watermarks (
    pipeline_name VARCHAR PRIMARY KEY,
    last_synced_at TIMESTAMPTZ NOT NULL,
    rows_extracted BIGINT NOT NULL DEFAULT 0,
    rows_upserted BIGINT NOT NULL DEFAULT 0,
    rows_soft_deleted BIGINT NOT NULL DEFAULT 0,
    run_id VARCHAR NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE VIEW dwh.v_retail_transactions_active AS
SELECT
    id,
    customer_id,
    last_status,
    pos_origin,
    pos_destination,
    created_at,
    updated_at,
    dwh_loaded_at
FROM dwh.retail_transactions
WHERE deleted_at IS NULL;

CREATE OR REPLACE VIEW dwh.v_retail_transactions_audit AS
SELECT
    id,
    customer_id,
    last_status,
    pos_origin,
    pos_destination,
    created_at,
    updated_at,
    deleted_at,
    deleted_at IS NOT NULL AS is_deleted,
    dwh_loaded_at
FROM dwh.retail_transactions;

CREATE OR REPLACE VIEW dwh.v_retail_transactions_hourly_summary AS
SELECT
    date_trunc('hour', created_at) AS transaction_hour,
    pos_origin,
    pos_destination,
    last_status,
    COUNT(*) AS total_transactions,
    COUNT(*) FILTER (WHERE deleted_at IS NULL) AS active_transactions,
    COUNT(*) FILTER (WHERE deleted_at IS NOT NULL) AS soft_deleted_transactions
FROM dwh.retail_transactions
GROUP BY 1, 2, 3, 4;
