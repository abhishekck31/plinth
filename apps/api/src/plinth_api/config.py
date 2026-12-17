from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting can be set by an environment variable prefixed ``PLINTH_``."""

    model_config = SettingsConfigDict(env_prefix="PLINTH_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    secret_key: str = Field(default="dev-insecure-change-me-0123456789abcdef", min_length=32)
    database_url: str = "postgresql+psycopg://plinth:plinth@localhost:5432/plinth"
    redis_url: str = "redis://localhost:6379/0"
    public_url: str = "http://localhost:8080"
    cors_origins: list[str] = Field(default_factory=list)

    # storage: "local" for a directory (a Docker volume in compose), "s3" for any S3-compatible bucket
    storage: Literal["s3", "local"] = "s3"
    storage_dir: str = "./data/storage"
    s3_endpoint: str | None = None
    s3_region: str = "auto"
    s3_bucket: str = "plinth"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    # redirect artifact downloads to presigned URLs instead of streaming them through the API
    artifact_redirect: bool = False

    # job queue: "rq" (Redis) or "inline" (run in-process; tests and tiny installs)
    queue: Literal["rq", "inline"] = "rq"
    builder_cmd: str = "python -m plinth_builder"
    build_timeout_s: int = 900  # a high-quality bake of a big house takes a few minutes

    session_days: int = 14
    cookie_secure: bool = False
    signup_open: bool = True

    billing_provider: Literal["none", "razorpay"] = "none"
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None
    razorpay_plan_pro: str | None = None

    max_plan_bytes: int = 2_000_000
    max_underlay_bytes: int = 10_000_000
    max_import_bytes: int = 25_000_000  # a DXF or PDF plan to read into a plan

    def check_production(self) -> None:
        if self.env == "prod" and self.secret_key.startswith(("dev-", "change-me")):
            raise RuntimeError("PLINTH_SECRET_KEY must be set in production")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.check_production()
    return s
