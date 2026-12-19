from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parents[1]


class BackendSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BACKEND_",
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "0.0.0.0"
    port: int = 8000
    blur_threshold: float = 25.0
    image_dir: str = "apps/data/Number 2_ Image Dataset"
    output_csv: str = "volumes/output/image_summary.csv"
    api_base_url: str = "http://localhost:8000"
    http_timeout: float = 30.0

    def resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if path.is_absolute():
            return path
        return REPO_ROOT / path

    @property
    def image_dir_path(self) -> Path:
        return self.resolve_path(self.image_dir)

    @property
    def output_csv_path(self) -> Path:
        return self.resolve_path(self.output_csv)


def get_backend_settings() -> BackendSettings:
    return BackendSettings()
