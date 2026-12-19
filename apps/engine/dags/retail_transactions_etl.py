from datetime import UTC, datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from engine.services.config import get_engine_settings
from engine.services.dummy_generator import simulate_hourly_changes
from engine.services.etl_pipeline import extract_incremental, merge_staging_to_dwh, validate_sync

DEFAULT_ARGS = {
    "owner": "lion-parcel-de",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


def _extract_task(**context):
    settings = get_engine_settings()
    run_id = context["ts_nodash"]
    return extract_incremental(settings, run_id=run_id)


def _merge_task(**context):
    settings = get_engine_settings()
    extract_meta = context["ti"].xcom_pull(task_ids="extract_incremental")
    return merge_staging_to_dwh(settings, extract_meta)


def _validate_task(**context):
    settings = get_engine_settings()
    extract_meta = context["ti"].xcom_pull(task_ids="extract_incremental")
    return validate_sync(settings, window_end=extract_meta["window_end"])


def _simulate_task():
    settings = get_engine_settings()
    return simulate_hourly_changes(settings)


with DAG(
    dag_id="retail_transactions_hourly_etl",
    description="Hourly incremental ELT from PostgreSQL OLTP to DuckDB DWH with soft-delete preservation",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    schedule="0 * * * *",
    catchup=False,
    max_active_runs=1,
    tags=["lion-parcel", "elt", "duckdb", "soft-delete"],
) as etl_dag:
    extract_op = PythonOperator(
        task_id="extract_incremental",
        python_callable=_extract_task,
    )

    merge_op = PythonOperator(
        task_id="merge_staging_to_dwh",
        python_callable=_merge_task,
    )

    validate_op = PythonOperator(
        task_id="validate_sync",
        python_callable=_validate_task,
    )

    extract_op >> merge_op >> validate_op


with DAG(
    dag_id="simulate_retail_transactions_activity",
    description="Manual helper DAG to generate inserts, status updates, and soft-deletes in source DB",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["lion-parcel", "simulator"],
) as sim_dag:
    PythonOperator(
        task_id="simulate_source_changes",
        python_callable=_simulate_task,
    )
