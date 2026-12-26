"""
backend/config.py
=================
Centralised application configuration loaded from environment variables.
Uses python-dotenv so a local `.env` file is picked up automatically.
"""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (two levels up from this file)
_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")


class Settings:
    """All runtime-configurable settings live here."""

    # ── Application ──────────────────────────────────────────────────────────
    APP_NAME: str = os.getenv("APP_NAME", "Airfare Price Index API")
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"

    # ── Database ─────────────────────────────────────────────────────────────
    # Default: SQLite for zero-setup local dev.
    # Switch to postgresql+psycopg://user:pass@host/db for production (sync SQLAlchemy).
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{_ROOT / 'airfare_index.db'}",
    )

    # ── Scraper ───────────────────────────────────────────────────────────────
    SCRAPER_DELAY_SECONDS: float = float(os.getenv("SCRAPER_DELAY_SECONDS", "1.0"))
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))

    # ── Index Calculation ─────────────────────────────────────────────────────
    BASE_YEAR: int = int(os.getenv("BASE_YEAR", "2024"))

    # ── Live Authorised Flight APIs (Optional) ────────────────────────────────
    # Set EITHER Amadeus credentials OR SerpApi key in `.env` to switch from
    # calibrated demo data to 100% live real-time airline schedules & fares.
    AMADEUS_API_KEY: str = os.getenv("AMADEUS_API_KEY", "").strip()
    AMADEUS_API_SECRET: str = os.getenv("AMADEUS_API_SECRET", "").strip()
    AMADEUS_ENV: str = os.getenv("AMADEUS_ENV", "test").strip().lower()
    SERPAPI_KEY: str = (
        os.getenv("SERPAPI_API_KEY") or os.getenv("SERPAPI_KEY") or ""
    ).strip()

    # ── Apify Google Flights Prices API ──────────────────────────────────────
    # Loaded securely from root `.env`; never log, print, or return the token.
    APIFY_API_TOKEN: str = os.getenv("APIFY_API_TOKEN", "").strip()
    APIFY_GOOGLE_FLIGHTS_ACTOR: str = os.getenv(
        "APIFY_GOOGLE_FLIGHTS_ACTOR",
        "insights_data~google-flights-prices-api",
    ).strip()
    APIFY_TIMEOUT_SECONDS: int = int(os.getenv("APIFY_TIMEOUT_SECONDS", "120"))
    APIFY_USE_PROXY: bool = os.getenv("APIFY_USE_PROXY", "false").lower() == "true"

    @property
    def apify_configured(self) -> bool:
        return bool(self.APIFY_API_TOKEN)

    @property
    def live_provider(self) -> str:
        """Returns 'amadeus', 'serpapi', or 'simulated' for automatic search."""
        if self.AMADEUS_API_KEY and self.AMADEUS_API_SECRET:
            return "amadeus"
        if self.SERPAPI_KEY:
            return "serpapi"
        return "simulated"

    @property
    def provider_label(self) -> str:
        if self.live_provider == "amadeus":
            return f"Amadeus Live API ({self.AMADEUS_ENV})"
        if self.live_provider == "serpapi":
            return "Google Flights (SerpApi Live)"
        if self.apify_configured:
            return "Calibrated Simulator (Apify available via /api/apify/collect)"
        return "Calibrated Simulator (No API Key)"

    # ── CORS (for FastAPI) ────────────────────────────────────────────────────
    ALLOWED_ORIGINS: list[str] = os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173"
    ).split(",")


settings = Settings()
