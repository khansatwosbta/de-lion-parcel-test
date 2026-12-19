CREATE TABLE IF NOT EXISTS public.retail_transactions (
    id              VARCHAR(64) PRIMARY KEY,
    customer_id     VARCHAR(64) NOT NULL,
    last_status     VARCHAR(32) NOT NULL,
    pos_origin      VARCHAR(64) NOT NULL,
    pos_destination VARCHAR(64) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at      TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_retail_tx_updated_at
    ON public.retail_transactions (updated_at);

CREATE INDEX IF NOT EXISTS idx_retail_tx_deleted_at
    ON public.retail_transactions (deleted_at)
    WHERE deleted_at IS NOT NULL;
