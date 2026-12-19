from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENGINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_ROOT.parents[1]


class EngineSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ENGINE_",
        env_file=str(ENGINE_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    source_db_url: str = "postgresql://lparcel:lparcel@localhost:5432/retail_db"
    dwh_db_path: str = "volumes/db/warehouse.duckdb"
    staging_dir: str = "volumes/etl_staging"
    batch_size: int = 1000
    lookback_seconds: int = 60
    seed_count: int = 200

    def resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        return path if path.is_absolute() else REPO_ROOT / path

    @property
    def dwh_db(self) -> Path:
        return self.resolve_path(self.dwh_db_path)

    @property
    def staging_path(self) -> Path:
        return self.resolve_path(self.staging_dir)


def get_engine_settings() -> EngineSettings:
    return EngineSettings()
