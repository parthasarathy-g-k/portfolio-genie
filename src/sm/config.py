from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Zero-cost defaults. Everything overridable via SM_* env vars."""

    model_config = SettingsConfigDict(env_prefix="SM_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    timezone: str = "Asia/Kolkata"

    # Brain: auto-discovered when None.
    opencode_cli: str | None = None
    brain_model: str = "opencode-go/hy4-flash-free"
    brain_timeout_s: int = 240

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def curated_dir(self) -> Path:
        return self.data_dir / "curated"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    def ensure_dirs(self) -> None:
        for path in (self.raw_dir, self.curated_dir):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
