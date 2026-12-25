"""
tests/test_airports_and_providers.py
====================================
Unit & FastAPI tests for:
  - Complete Indian commercial airport registry (`scraper/airports.py` & `/api/airports`).
  - Pluggable live flight-data provider registry (`provider_registry.py`,
    `/api/providers`, `/api/flights/live`, and `live_only=true`).
  - Strict separation of live vs sample data (`last_fetched_at`, zero fake fallback).
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base
from scraper.airports import (
    AIRPORT_BY_CODE,
    AIRPORT_REGIONS,
    INDIAN_AIRPORTS,
    VALID_IATA_CODES,
    estimate_duration_minutes,
    haversine_km,
    search_airports,
)


@pytest.fixture
def client(monkeypatch):
    import backend.main as main_mod
    import database.db as db_mod
    from backend.config import settings

    db_name = uuid.uuid4().hex
    engine = create_engine(
        f"sqlite:///file:{db_name}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    MemSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", MemSession)
    monkeypatch.setattr(main_mod, "SessionLocal", MemSession)
    monkeypatch.setattr(settings, "AMADEUS_API_KEY", "")
    monkeypatch.setattr(settings, "AMADEUS_API_SECRET", "")
    monkeypatch.setattr(settings, "SERPAPI_KEY", "")

    yield TestClient(main_mod.app)
    engine.dispose()


class TestIndianAirportRegistry:

    def test_large_unique_verified_registry(self):
        assert len(INDIAN_AIRPORTS) >= 100
        assert len(VALID_IATA_CODES) == len(INDIAN_AIRPORTS)
        for a in INDIAN_AIRPORTS:
            assert len(a.code) == 3 and a.code.isupper()
            assert a.region in AIRPORT_REGIONS

    def test_key_regional_and_new_codes_accurate(self):
        assert AIRPORT_BY_CODE["HSR"].city == "Rajkot"
        assert AIRPORT_BY_CODE["HSS"].city == "Hisar"
        assert AIRPORT_BY_CODE["RQY"].city == "Shivamogga"
        assert AIRPORT_BY_CODE["REW"].city == "Rewa"
        assert AIRPORT_BY_CODE["AYJ"].city == "Ayodhya"
        assert AIRPORT_BY_CODE["HGI"].city == "Itanagar"
        assert AIRPORT_BY_CODE["HDO"].city == "Ghaziabad"
        assert AIRPORT_BY_CODE["COK"].city == "Kochi"
        assert AIRPORT_BY_CODE["GAU"].city == "Guwahati"
        assert AIRPORT_BY_CODE["IXZ"].city == "Port Blair"

    def test_covers_all_regions(self):
        regions_present = {a.region for a in INDIAN_AIRPORTS}
        assert set(AIRPORT_REGIONS) == regions_present

    def test_distance_and_duration_helpers(self):
        dist = haversine_km("DEL", "BOM")
        assert 1100 < dist < 1200
        dur = estimate_duration_minutes("CJB", "MAA")
        assert 55 <= dur <= 75

    def test_search_by_code_city_and_state(self):
        assert search_airports(q="TRZ")[0].code == "TRZ"
        assert any(a.code == "COK" for a in search_airports(q="Kerala"))
        assert all(a.region == "North-East" for a in search_airports(region="North-East"))


class TestAirportAndProviderEndpoints:

    def test_get_airports_all_and_filtered(self, client):
        r = client.get("/api/airports")
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == len(INDIAN_AIRPORTS)

        r2 = client.get("/api/airports", params={"q": "Tamil Nadu"})
        assert r2.status_code == 200
        codes = {a["code"] for a in r2.json()["airports"]}
        assert {"MAA", "CJB", "TRZ", "IXM", "TCR", "SXV"}.issubset(codes)

    def test_non_basket_airport_pair_supported_in_sample_mode(self, client):
        dep = (date.today() + timedelta(days=20)).isoformat()
        r = client.get(
            "/api/flights/search",
            params={"origin": "COK", "destination": "GAU", "departure_date": dep},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["origin"] == "COK"
        assert data["destination"] == "GAU"
        assert data["data_mode"] == "simulated"
        assert data["last_fetched_at"] is not None
        assert data["total_offers"] > 0

    def test_live_only_returns_503_when_no_provider_configured(self, client):
        dep = (date.today() + timedelta(days=20)).isoformat()
        r = client.get("/api/flights/live", params={"origin": "MAA", "destination": "DEL", "departure_date": dep})
        assert r.status_code == 503
        assert "Live airfare data is unavailable" in r.json()["detail"]

        r2 = client.get(
            "/api/flights/search",
            params={"origin": "MAA", "destination": "DEL", "departure_date": dep, "live_only": "true"},
        )
        assert r2.status_code == 503

    def test_providers_endpoint_lists_registered_without_secrets(self, client):
        r = client.get("/api/providers")
        assert r.status_code == 200
        data = r.json()
        ids = {p["provider_id"] for p in data["providers"]}
        assert {"amadeus", "serpapi"}.issubset(ids)

    def test_custom_registered_live_provider_returns_live_mode(self, client, monkeypatch):
        import scraper.collectors.provider_registry as reg

        dep = date.today() + timedelta(days=15)

        class DummyLiveProvider:
            provider_id = "dummy_test"
            label = "Dummy Authorised Live API"

            def is_configured(self) -> bool:
                return True

            def fetch_offers(self, origin, destination, departure_date, return_date=None, adults=1):
                return [
                    {
                        "airline": "IndiGo",
                        "flight_number": "6E-101",
                        "source": "Amadeus Live API",
                        "origin": origin,
                        "destination": destination,
                        "departure_date": departure_date,
                        "price": 5400.0,
                        "currency": "INR",
                        "stops": 0,
                        "booking_window_days": 15,
                        "departure_time": "08:45",
                        "arrival_time": "09:45",
                        "duration_minutes": 60,
                    }
                ]

        monkeypatch.setattr(reg, "_PROVIDERS", [DummyLiveProvider()])
        r = client.get(
            "/api/flights/live",
            params={"origin": "CJB", "destination": "MAA", "departure_date": dep.isoformat()},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["data_mode"] == "live"
        assert data["data_provider"] == "Dummy Authorised Live API"
        assert data["last_fetched_at"] is not None
        assert data["offers"][0]["departure_time"] == "08:45"
        assert data["offers"][0]["price"] == 5400.0
