from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application Settings validated via Pydantic.
    Reads values from environment variables or a .env file.
    """
    PROJECT_NAME: str = "LogPilot AI Analyzer"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    # CORS configuration
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Scanner Limits & Security
    SCANNER_VERSION: str = "0.2.0"
    MAX_FILE_SIZE_BYTES: int = 1_048_576  # 1MB limit per source file
    MAX_FILES_PER_SCAN: int = 500         # Max files per single scan run
    ALLOWED_BASE_DIR: str = ""            # Allowed root path for scans (defaults to repo root)

    # AI configuration
    AI_PROVIDER: str = "mock"
    AI_API_KEY: str = ""

    # Database configuration
    # SQLite (default) — works with zero setup for local development.
    # To use PostgreSQL instead, set DATABASE_URL in your .env file:
    #   DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/logpilot
    DATABASE_URL: str = "sqlite+aiosqlite:///./logpilot_dev.db"


    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        """Convert comma-separated CORS_ORIGINS string into a list of strings."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
