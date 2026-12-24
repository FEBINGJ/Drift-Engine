"""Settings read from environment variables (see .env.example)."""
import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql+psycopg2://drift:drift@localhost:5433/drift")
    secret_key: str = os.getenv("SECRET_KEY", "change-me-before-real-use")


settings = Settings()
