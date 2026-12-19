import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from loguru import logger

from engine.services.config import EngineSettings
from engine.services.db import (
    format_utc,
    get_dwh_connection,
    get_source_connection,
    init_databases,
    utc_now,
)

PIPELINE_NAME = "retail_transactions_hourly_etl"
COLUMNS = [
    "id",
    "customer_id",
    "last_status",
    "pos_origin",
    "pos_destination",
    "created_at",
    "updated_at",
    "deleted_at",
]


def _get_watermark(settings: EngineSettings) -> datetime | None:
    with get_dwh_connection(settings) as dwh:
        row = dwh.execute(
            "SELECT last_synced_at FROM dwh.etl_watermarks WHERE pipeline_name = ?",
            [PIPELINE_NAME],
        ).fetchone()
    if not row or row[0] is None:
        return None
    ts = row[0]
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


def extract_incremental(
    settings: EngineSettings,
    run_id: str | None = None,
    window_end: datetime | None = None,
) -> dict[str, Any]:
    init_databases(settings)
    run_label = run_id or utc_now().strftime("%Y%m%dT%H%M%SZ")
    end_dt = window_end or utc_now()

    last_synced = _get_watermark(settings)
    start_dt = (
        last_synced - timedelta(seconds=settings.lookback_seconds)
        if last_synced is not None
        else datetime(1970, 1, 1, tzinfo=UTC)
    )

    settings.staging_path.mkdir(parents=True, exist_ok=True)
    csv_path = settings.staging_path / f"retail_transactions_{run_label}.csv"

    rows_extracted = 0
    rows_soft_deleted = 0

    with (
        get_source_connection(settings) as src,
        src.cursor() as cur,
        csv_path.open("w", newline="", encoding="utf-8") as fh,
    ):
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)

        cur.execute(
            """
            SELECT id, customer_id, last_status, pos_origin, pos_destination,
                   created_at, updated_at, deleted_at
            FROM public.retail_transactions
            WHERE GREATEST(updated_at, COALESCE(deleted_at, updated_at)) > %s
              AND GREATEST(updated_at, COALESCE(deleted_at, updated_at)) <= %s
            ORDER BY GREATEST(updated_at, COALESCE(deleted_at, updated_at)) ASC
            """,
            (start_dt, end_dt),
        )

        while batch := cur.fetchmany(settings.batch_size):
            for row in batch:
                deleted_val = format_utc(row["deleted_at"]) if row["deleted_at"] else ""
                if deleted_val:
                    rows_soft_deleted += 1
                writer.writerow(
                    [
                        row["id"],
                        row["customer_id"],
                        row["last_status"],
                        row["pos_origin"],
                        row["pos_destination"],
                        format_utc(row["created_at"]),
                        format_utc(row["updated_at"]),
                        deleted_val,
                    ]
                )
                rows_extracted += 1

    result = {
        "run_id": run_label,
        "window_start": format_utc(start_dt),
        "window_end": format_utc(end_dt),
        "staging_file": str(csv_path),
        "rows_extracted": rows_extracted,
        "rows_soft_deleted": rows_soft_deleted,
    }
    logger.info(f"Extracted {rows_extracted} rows ({rows_soft_deleted} soft-deleted) -> {csv_path}")
    return result


def merge_staging_to_dwh(settings: EngineSettings, extract_meta: dict[str, Any]) -> dict[str, Any]:
    init_databases(settings)
    csv_path = Path(extract_meta["staging_file"])
    rows_extracted = int(extract_meta["rows_extracted"])
    rows_soft_deleted = int(extract_meta["rows_soft_deleted"])
    window_end = extract_meta["window_end"]
    run_id = extract_meta["run_id"]

    with get_dwh_connection(settings) as dwh:
        dwh.execute("BEGIN TRANSACTION;")
        try:
            if rows_extracted > 0:
                dwh.execute(
                    """
                    INSERT INTO dwh.retail_transactions (
                        id, customer_id, last_status, pos_origin, pos_destination,
                        created_at, updated_at, deleted_at, dwh_loaded_at
                    )
                    SELECT
                        id, customer_id, last_status, pos_origin, pos_destination,
                        created_at, updated_at, deleted_at, CURRENT_TIMESTAMP
                    FROM read_csv(
                        ?,
                        header = true,
                        nullstr = '',
                        columns = {
                            'id': 'VARCHAR',
                            'customer_id': 'VARCHAR',
                            'last_status': 'VARCHAR',
                            'pos_origin': 'VARCHAR',
                            'pos_destination': 'VARCHAR',
                            'created_at': 'TIMESTAMPTZ',
                            'updated_at': 'TIMESTAMPTZ',
                            'deleted_at': 'TIMESTAMPTZ'
                        }
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        customer_id = EXCLUDED.customer_id,
                        last_status = EXCLUDED.last_status,
                        pos_origin = EXCLUDED.pos_origin,
                        pos_destination = EXCLUDED.pos_destination,
                        updated_at = EXCLUDED.updated_at,
                        deleted_at = EXCLUDED.deleted_at,
                        dwh_loaded_at = EXCLUDED.dwh_loaded_at;
                    """,
                    [str(csv_path)],
                )

            dwh.execute(
                """
                INSERT INTO dwh.etl_watermarks (
                    pipeline_name, last_synced_at, rows_extracted, rows_upserted,
                    rows_soft_deleted, run_id, updated_at
                )
                VALUES (?, CAST(? AS TIMESTAMPTZ), ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT (pipeline_name) DO UPDATE SET
                    last_synced_at = EXCLUDED.last_synced_at,
                    rows_extracted = EXCLUDED.rows_extracted,
                    rows_upserted = EXCLUDED.rows_upserted,
                    rows_soft_deleted = EXCLUDED.rows_soft_deleted,
                    run_id = EXCLUDED.run_id,
                    updated_at = EXCLUDED.updated_at;
                """,
                [PIPELINE_NAME, window_end, rows_extracted, rows_extracted, rows_soft_deleted, run_id],
            )
            dwh.execute("COMMIT;")
        except Exception:
            dwh.execute("ROLLBACK;")
            raise

    result = {
        "run_id": run_id,
        "window_end": window_end,
        "rows_upserted": rows_extracted,
        "rows_soft_deleted": rows_soft_deleted,
    }
    logger.info(f"Merged {rows_extracted} rows into DuckDB dwh.retail_transactions")
    return result


def validate_sync(settings: EngineSettings, window_end: str | None = None) -> dict[str, Any]:
    init_databases(settings)

    with get_source_connection(settings) as src:
        if window_end:
            src_row = src.execute(
                """
                SELECT
                    COUNT(*) AS total_rows,
                    COUNT(*) FILTER (WHERE deleted_at IS NULL) AS active_rows,
                    COUNT(*) FILTER (WHERE deleted_at IS NOT NULL) AS deleted_rows
                FROM public.retail_transactions
                WHERE GREATEST(updated_at, COALESCE(deleted_at, updated_at)) <= %s
                """,
                (window_end,),
            ).fetchone()
        else:
            src_row = src.execute(
                """
                SELECT
                    COUNT(*) AS total_rows,
                    COUNT(*) FILTER (WHERE deleted_at IS NULL) AS active_rows,
                    COUNT(*) FILTER (WHERE deleted_at IS NOT NULL) AS deleted_rows
                FROM public.retail_transactions
                """
            ).fetchone()

    with get_dwh_connection(settings) as dwh:
        dwh_row = dwh.execute(
            """
            SELECT
                COUNT(*) AS total_rows,
                COUNT(*) FILTER (WHERE deleted_at IS NULL) AS active_rows,
                COUNT(*) FILTER (WHERE deleted_at IS NOT NULL) AS deleted_rows
            FROM dwh.retail_transactions
            """
        ).fetchone()

    src_total = int(src_row["total_rows"] or 0)
    src_active = int(src_row["active_rows"] or 0)
    src_deleted = int(src_row["deleted_rows"] or 0)

    dwh_total = int(dwh_row[0] or 0)
    dwh_active = int(dwh_row[1] or 0)
    dwh_deleted = int(dwh_row[2] or 0)

    in_sync = (src_total == dwh_total) and (src_active == dwh_active) and (src_deleted == dwh_deleted)
    report = {
        "source_total": src_total,
        "dwh_total": dwh_total,
        "source_active": src_active,
        "dwh_active": dwh_active,
        "source_deleted": src_deleted,
        "dwh_deleted": dwh_deleted,
        "in_sync": in_sync,
    }
    logger.info(f"Sync validation report: {report}")
    if not in_sync:
        raise RuntimeError(f"Source and DWH out of sync: {report}")
    return report


def run_full_sync(settings: EngineSettings, run_id: str | None = None) -> dict[str, Any]:
    extract_meta = extract_incremental(settings, run_id=run_id)
    merge_meta = merge_staging_to_dwh(settings, extract_meta)
    validation = validate_sync(settings, window_end=extract_meta["window_end"])
    return {"extract": extract_meta, "merge": merge_meta, "validation": validation}
