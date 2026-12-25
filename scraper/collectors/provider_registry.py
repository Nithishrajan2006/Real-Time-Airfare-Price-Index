"""
scraper/collectors/provider_registry.py
=======================================
Modular, pluggable registry for authorised live flight-data providers.

Adding a new authorised provider (e.g., Duffel, Skyscanner Partner API, Kiwi)
only requires implementing `LiveFlightProvider` and registering it via
`register_provider()` — no FastAPI route or frontend changes needed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Protocol

from backend.config import settings


class LiveFlightProvider(Protocol):
    """Uniform interface for authorised live flight-offer providers."""

    provider_id: str
    label: str

    def is_configured(self) -> bool:
        ...

    def fetch_offers(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
    ) -> List[Dict[str, Any]]:
        ...


@dataclass
class LiveFetchResult:
    provider_id: str
    provider_label: str
    fetched_at: datetime
    offers: List[Dict[str, Any]]


class _AmadeusProvider:
    provider_id = "amadeus"

    @property
    def label(self) -> str:
        return f"Amadeus Live API ({settings.AMADEUS_ENV})"

    def is_configured(self) -> bool:
        return bool(settings.AMADEUS_API_KEY and settings.AMADEUS_API_SECRET)

    def fetch_offers(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
    ) -> List[Dict[str, Any]]:
        from scraper.collectors.aggregator_adapter import AmadeusAdapter

        adapter = AmadeusAdapter(
            api_key=settings.AMADEUS_API_KEY,
            api_secret=settings.AMADEUS_API_SECRET,
            env=settings.AMADEUS_ENV,
        )
        return adapter.fetch_live_offers(origin, destination, departure_date)


class _SerpApiProvider:
    provider_id = "serpapi"
    label = "Google Flights (SerpApi Live)"

    def is_configured(self) -> bool:
        return bool(settings.SERPAPI_KEY)

    def fetch_offers(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
    ) -> List[Dict[str, Any]]:
        from scraper.collectors.aggregator_adapter import SerpApiGoogleFlightsAdapter

        adapter = SerpApiGoogleFlightsAdapter(api_key=settings.SERPAPI_KEY)
        return adapter.fetch_live_offers(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
        )


_PROVIDERS: List[LiveFlightProvider] = [
    _AmadeusProvider(),
    _SerpApiProvider(),
]


def register_provider(provider: LiveFlightProvider, *, priority: int | None = None) -> None:
    """Register an additional authorised live flight-data provider."""
    if priority is None:
        _PROVIDERS.append(provider)
    else:
        _PROVIDERS.insert(max(0, priority), provider)


def list_providers() -> List[Dict[str, object]]:
    """Non-secret metadata for all registered live providers."""
    return [
        {
            "provider_id": p.provider_id,
            "label": p.label,
            "configured": p.is_configured(),
        }
        for p in _PROVIDERS
    ]


def get_active_live_provider() -> Optional[LiveFlightProvider]:
    """Return the highest-priority configured authorised live provider, or None."""
    for p in _PROVIDERS:
        if p.is_configured():
            return p
    return None


def fetch_live_flights(
    origin: str,
    destination: str,
    departure_date: date,
    return_date: Optional[date] = None,
    adults: int = 1,
) -> Optional[LiveFetchResult]:
    """
    Fetch current live flight offers using the active authorised provider.
    Returns `None` when no authorised provider is configured.
    Never substitutes sample/simulated data.
    """
    provider = get_active_live_provider()
    if provider is None:
        return None
    offers = provider.fetch_offers(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        return_date=return_date,
        adults=adults,
    )
    return LiveFetchResult(
        provider_id=provider.provider_id,
        provider_label=provider.label,
        fetched_at=datetime.now(timezone.utc).replace(tzinfo=None),
        offers=offers,
    )
