from datetime import UTC, datetime

import duckdb
import psycopg
from psycopg.rows import dict_row

from engine.services.config import ENGINE_ROOT, EngineSettings

SQL_DIR = ENGINE_ROOT / "sql"
UTC_FORMAT = "%Y-%m-%dT%H:%M:%S.%f+00:00"


def format_utc(dt: datetime) -> str:
    dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return dt.strftime(UTC_FORMAT)


def utc_now() -> datetime:
    return datetime.now(UTC)


def get_source_connection(settings: EngineSettings) -> psycopg.Connection:
    return psycopg.connect(settings.source_db_url, row_factory=dict_row)


def get_dwh_connection(settings: EngineSettings) -> duckdb.DuckDBPyConnection:
    db_path = settings.dwh_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path))


def init_databases(settings: EngineSettings) -> None:
    source_sql = (SQL_DIR / "source_init.sql").read_text(encoding="utf-8")
    dwh_sql = (SQL_DIR / "dwh_init.sql").read_text(encoding="utf-8")

    with get_source_connection(settings) as src:
        src.execute(source_sql)
        src.commit()

    with get_dwh_connection(settings) as dwh:
        dwh.execute(dwh_sql)
