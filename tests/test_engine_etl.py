from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from engine.services.config import EngineSettings, get_engine_settings
from engine.services.db import get_dwh_connection, get_source_connection, init_databases, utc_now
from engine.services.dummy_generator import seed_initial_data, simulate_hourly_changes
from engine.services.etl_pipeline import run_full_sync, validate_sync

TEST_DB_NAME = "retail_db_pytest"


@pytest.fixture
def pg_settings(tmp_path: Path):
    base_url = get_engine_settings().source_db_url
    admin_url = base_url.rsplit("/", 1)[0] + "/postgres"
    test_url = base_url.rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"

    try:
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)")
            conn.execute(f"CREATE DATABASE {TEST_DB_NAME}")
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL not reachable at {base_url}: {exc}")

    settings = EngineSettings(
        source_db_url=test_url,
        dwh_db_path=str(tmp_path / "warehouse.duckdb"),
        staging_dir=str(tmp_path / "staging"),
        batch_size=25,
        lookback_seconds=60,
        seed_count=50,
    )
    yield settings

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)")


def test_seed_and_initial_sync(pg_settings: EngineSettings) -> None:
    seeded = seed_initial_data(pg_settings, count=50)
    assert seeded["inserted"] == 50

    skipped = seed_initial_data(pg_settings, count=50, if_empty=True)
    assert skipped["inserted"] == 0

    result = run_full_sync(pg_settings, run_id="test_run_1")
    assert result["extract"]["rows_extracted"] == 50
    assert result["validation"]["in_sync"] is True
    assert result["validation"]["dwh_total"] == 50
    assert result["validation"]["dwh_deleted"] == seeded["soft_deleted"]

    with get_dwh_connection(pg_settings) as dwh:
        active_cnt = dwh.execute("SELECT COUNT(*) FROM dwh.v_retail_transactions_active").fetchone()[0]
        audit_cnt = dwh.execute("SELECT COUNT(*) FROM dwh.v_retail_transactions_audit").fetchone()[0]
        assert active_cnt == 50 - seeded["soft_deleted"]
        assert audit_cnt == 50


def test_soft_delete_preserved_even_without_updated_at_change(pg_settings: EngineSettings) -> None:
    init_databases(pg_settings)
    t0 = utc_now() - timedelta(hours=2)

    with get_source_connection(pg_settings) as src:
        src.execute(
            """
            INSERT INTO public.retail_transactions (
                id, customer_id, last_status, pos_origin, pos_destination,
                created_at, updated_at, deleted_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            ("LP-TEST-001", "CUST-999", "DONE", "CGK-POS-01", "SUB-POS-01", t0, t0, None),
        )
        src.commit()

    run_full_sync(pg_settings, run_id="sync_before_delete")

    delete_ts = utc_now()
    with get_source_connection(pg_settings) as src:
        src.execute(
            "UPDATE public.retail_transactions SET deleted_at = %s WHERE id = %s",
            (delete_ts, "LP-TEST-001"),
        )
        src.commit()

    sync_res = run_full_sync(pg_settings, run_id="sync_after_delete")
    assert sync_res["extract"]["rows_extracted"] == 1
    assert sync_res["extract"]["rows_soft_deleted"] == 1
    assert sync_res["validation"]["in_sync"] is True

    with get_dwh_connection(pg_settings) as dwh:
        row = dwh.execute(
            "SELECT id, deleted_at, is_deleted FROM dwh.v_retail_transactions_audit WHERE id = ?",
            ["LP-TEST-001"],
        ).fetchone()
        assert row is not None
        assert row[1] is not None
        assert row[2] is True

        active_row = dwh.execute(
            "SELECT id FROM dwh.v_retail_transactions_active WHERE id = ?",
            ["LP-TEST-001"],
        ).fetchone()
        assert active_row is None


def test_simulate_and_idempotent_rerun(pg_settings: EngineSettings) -> None:
    seed_initial_data(pg_settings, count=40)
    run_full_sync(pg_settings, run_id="run_1")

    sim = simulate_hourly_changes(pg_settings, new_count=10, update_count=8, soft_delete_count=5)
    assert sim["inserted"] == 10

    run_full_sync(pg_settings, run_id="run_2")
    run_full_sync(pg_settings, run_id="run_3_idempotent")

    report = validate_sync(pg_settings)
    assert report["in_sync"] is True
    assert report["dwh_total"] == 50
