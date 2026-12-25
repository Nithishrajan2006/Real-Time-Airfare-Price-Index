"""
scraper/models.py
=================
Pydantic data models for raw airfare records collected from any source.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


from scraper.airports import VALID_IATA_CODES as _ALL_INDIAN_IATA_CODES

# ── Allowed IATA airport codes (all verified Indian commercial airports) ─────
VALID_IATA_CODES: frozenset[str] = _ALL_INDIAN_IATA_CODES

# ── Canonical airline names ───────────────────────────────────────────────────
CANONICAL_AIRLINES: dict[str, str] = {
    "indigo": "IndiGo",
    "6e": "IndiGo",
    "air india": "Air India",
    "ai": "Air India",
    "air india express": "Air India Express",
    "ix": "Air India Express",
    "spicejet": "SpiceJet",
    "sg": "SpiceJet",
    "akasa air": "Akasa Air",
    "qp": "Akasa Air",
    "vistara": "Vistara",
    "uk": "Vistara",
    "go first": "Go First",
    "g8": "Go First",
    "alliance air": "Alliance Air",
    "cd": "Alliance Air",
}

# ── Booking source labels ─────────────────────────────────────────────────────
VALID_SOURCES: frozenset[str] = frozenset(
    {
        "IndiGo Direct",
        "Air India Direct",
        "SpiceJet Direct",
        "Akasa Air Direct",
        "Vistara Direct",
        "MakeMyTrip",
        "Cleartrip",
        "Ixigo",
        "EaseMyTrip",
        "Yatra",
        "Paytm Flights",
        "Amadeus Live API",
        "Google Flights (SerpApi)",
        "Google Flights (Apify)",
    }
)


class AirfareRecord(BaseModel):
    """
    A single observed airfare price for one flight on one specific date,
    captured from a particular booking source.
    """

    airline: str = Field(..., description="Canonical airline name, e.g. 'IndiGo'")
    flight_number: str = Field(
        ..., description="IATA flight number, e.g. '6E-204'", min_length=3
    )
    source: str = Field(
        ..., description="Where the price was observed, e.g. 'MakeMyTrip'"
    )
    origin: str = Field(..., description="Departure airport IATA code, e.g. 'DEL'")
    destination: str = Field(
        ..., description="Arrival airport IATA code, e.g. 'BOM'"
    )
    departure_date: date = Field(..., description="Scheduled departure date")
    price: float = Field(..., gt=0, description="One-way economy fare in INR")
    currency: Literal["INR"] = Field(
        default="INR", description="Must always be INR for this index"
    )
    collected_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="UTC timestamp when the price was recorded",
    )
    stops: int = Field(
        default=0, ge=0, description="Number of layovers (0 = direct flight)"
    )
    booking_window_days: int = Field(
        default=0,
        ge=0,
        description="Days between collection date and departure_date",
    )

    # ── Validators ────────────────────────────────────────────────────────────

    @field_validator("origin", "destination")
    @classmethod
    def validate_iata(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in VALID_IATA_CODES:
            raise ValueError(
                f"'{code}' is not a recognised Indian domestic IATA code. "
                f"Valid codes: {sorted(VALID_IATA_CODES)}"
            )
        return code

    @field_validator("origin", "destination", mode="after")
    @classmethod
    def origin_destination_differ(cls, v: str, info) -> str:
        # Pydantic v2: info.data holds already-validated fields
        if info.field_name == "destination":
            origin = info.data.get("origin")
            if origin and origin == v:
                raise ValueError("Origin and destination must be different airports.")
        return v

    @field_validator("airline")
    @classmethod
    def normalise_airline(cls, v: str) -> str:
        key = v.strip().lower()
        return CANONICAL_AIRLINES.get(key, v.strip())

    @field_validator("flight_number")
    @classmethod
    def normalise_flight_number(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("source")
    @classmethod
    def validate_source(cls, v: str) -> str:
        stripped = v.strip()
        if stripped not in VALID_SOURCES:
            raise ValueError(
                f"Unknown source '{stripped}'. "
                f"Known sources: {sorted(VALID_SOURCES)}"
            )
        return stripped

    model_config = {"str_strip_whitespace": True}


class CollectionSummary(BaseModel):
    """High-level statistics returned after a collector run."""

    source: str
    routes_attempted: int
    records_collected: int
    errors: int
    duration_seconds: float
