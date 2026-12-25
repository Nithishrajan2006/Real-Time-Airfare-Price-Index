"""
tests/test_serpapi.py
=====================
Mocked offline tests for `SerpApiGoogleFlightsAdapter` and the live
`GET /api/flights/search` SerpApi integration path.

Zero paid SerpApi calls are consumed during tests.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base
from scraper.collectors.aggregator_adapter import (
    ProviderAPIError,
    SerpApiGoogleFlightsAdapter,
)
from scraper.models import AirfareRecord

FAKE_SERPAPI_KEY = "serpapi_TEST_SECRET_KEY_DO_NOT_LEAK_9876543210"


def _sample_serpapi_payload() -> dict:
    return {
        "best_flights": [
            {
                "price": 6240,
                "total_duration": 170,
                "flights": [
                    {
                        "airline": "IndiGo",
                        "flight_number": "6E 204",
                        "departure_airport": {"id": "MAA", "time": "2027-01-19 07:30"},
                        "arrival_airport": {"id": "DEL", "time": "2027-01-19 10:20"},
                    }
                ],
            }
        ],
        "other_flights": [
            {
                "price": "5,490",
                "total_duration": 255,
                "flights": [
                    {
                        "airline": "Air India",
                        "flight_number": "AI 538",
                        "departure_airport": {"id": "MAA", "time": "2027-01-19 09:00"},
                        "arrival_airport": {"id": "HYD", "time": "2027-01-19 10:15"},
                    },
                    {
                        "airline": "Air India",
                        "flight_number": "AI 542",
                        "departure_airport": {"id": "HYD", "time": "2027-01-19 11:00"},
                        "arrival_airport": {"id": "DEL", "time": "2027-01-19 13:15"},
                    },
                ],
            },
            # Malformed entries — must be skipped safely without crashing
            {"price": 4000, "flights": []},
            {"price": 0, "flights": [{"airline": "IndiGo", "flight_number": "6E 1"}]},
            {"flights": [{"airline": "IndiGo", "flight_number": "6E 2"}]},
        ],
    }


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


class TestSerpApiAdapter:

    def test_one_way_params_and_parsing(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["params"] = dict(request.url.params)
            return httpx.Response(200, json=_sample_serpapi_payload())

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        offers = adapter.fetch_live_offers("maa", "del", date(2027, 1, 19), adults=2)

        assert captured["url"].startswith("https://serpapi.com/search.json")
        p = captured["params"]
        assert p["engine"] == "google_flights"
        assert p["departure_id"] == "MAA"
        assert p["arrival_id"] == "DEL"
        assert p["outbound_date"] == "2027-01-19"
        assert p["type"] == "2"
        assert "return_date" not in p
        assert p["adults"] == "2"
        assert p["currency"] == "INR"
        assert p["gl"] == "in"
        assert p["hl"] == "en"
        assert p["api_key"] == FAKE_SERPAPI_KEY

        assert len(offers) == 2
        # Sorted cheapest first
        assert offers[0]["price"] == 5490.0
        assert offers[0]["airline"] == "Air India"
        assert offers[0]["flight_number"] == "AI-538"
        assert offers[0]["stops"] == 1
        assert offers[0]["departure_time"] == "09:00"
        assert offers[0]["arrival_time"] == "13:15"
        assert offers[0]["duration_minutes"] == 255
        assert offers[0]["currency"] == "INR"
        assert offers[0]["source"] == "Google Flights (SerpApi)"

        assert offers[1]["price"] == 6240.0
        assert offers[1]["airline"] == "IndiGo"
        assert offers[1]["flight_number"] == "6E-204"
        assert offers[1]["stops"] == 0

    def test_round_trip_sets_type_1_and_return_date(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["params"] = dict(request.url.params)
            return httpx.Response(200, json={"best_flights": [], "other_flights": []})

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        res = adapter.fetch_live_offers(
            "DEL", "BOM", date(2027, 1, 19), return_date=date(2027, 1, 24)
        )
        assert res == []
        assert captured["params"]["type"] == "1"
        assert captured["params"]["return_date"] == "2027-01-24"

    def test_parse_response_returns_airfare_records(self):
        adapter = SerpApiGoogleFlightsAdapter(api_key=FAKE_SERPAPI_KEY)
        records = adapter._parse_response(_sample_serpapi_payload())
        assert len(records) == 2
        assert all(isinstance(r, AirfareRecord) for r in records)
        assert {r.flight_number for r in records} == {"6E-204", "AI-538"}

    def test_no_results_error_text_returns_empty_list(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"error": "Google Flights hasn't returned any results for this query."},
            )

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        assert adapter.fetch_live_offers("DEL", "BOM", date(2027, 1, 19)) == []

    def test_invalid_route_and_dates_raise_400(self):
        adapter = SerpApiGoogleFlightsAdapter(api_key=FAKE_SERPAPI_KEY)
        with pytest.raises(ProviderAPIError) as exc1:
            adapter.fetch_live_offers("DEL", "DEL", date(2027, 1, 19))
        assert exc1.value.status_code == 400

        with pytest.raises(ProviderAPIError) as exc2:
            adapter.fetch_live_offers("DEL", "BOM", date(2027, 1, 25), return_date=date(2027, 1, 20))
        assert exc2.value.status_code == 400

    def test_missing_api_key_raises_503(self):
        adapter = SerpApiGoogleFlightsAdapter(api_key="")
        with pytest.raises(ProviderAPIError) as exc:
            adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        assert exc.value.status_code == 503

    def test_auth_error_401_scrubs_secret(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text=f"Invalid API key: {FAKE_SERPAPI_KEY}")

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        with pytest.raises(ProviderAPIError) as exc:
            adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        assert exc.value.status_code == 401
        assert FAKE_SERPAPI_KEY not in str(exc.value)

    def test_rate_limit_429(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": "Rate limit exceeded"})

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        with pytest.raises(ProviderAPIError) as exc:
            adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        assert exc.value.status_code == 429

    def test_timeout_raises_504_without_secret_leak(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout(f"timeout calling {request.url}")

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_SERPAPI_KEY,
            http_client=_mock_client(handler),
        )
        with pytest.raises(ProviderAPIError) as exc:
            adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        assert exc.value.status_code == 504
        assert FAKE_SERPAPI_KEY not in str(exc.value)


class TestSerpApiSearchEndpoint:

    @pytest.fixture
    def api_client(self, monkeypatch):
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
        monkeypatch.setattr(settings, "SERPAPI_KEY", FAKE_SERPAPI_KEY)

        yield TestClient(main_mod.app)
        engine.dispose()

    def test_search_returns_live_mode_on_success(self, api_client, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        def fake_fetch(self, origin, destination, departure_date, return_date=None, adults=1):
            return [
                {
                    "airline": "IndiGo",
                    "flight_number": "6E-204",
                    "source": "Google Flights (SerpApi)",
                    "origin": origin,
                    "destination": destination,
                    "departure_date": departure_date,
                    "price": 6240.0,
                    "currency": "INR",
                    "stops": 0,
                    "booking_window_days": 20,
                    "departure_time": "07:30",
                    "arrival_time": "10:20",
                    "duration_minutes": 170,
                }
            ]

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_live_offers", fake_fetch)

        dep = (date.today() + timedelta(days=20)).isoformat()
        resp = api_client.get(
            "/api/flights/search",
            params={"origin": "MAA", "destination": "DEL", "departure_date": dep, "adults": 1},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["data_mode"] == "live"
        assert data["data_provider"] == "Google Flights (SerpApi Live)"
        assert data["last_fetched_at"] is not None
        assert data["offers"][0]["flight_number"] == "6E-204"
        assert data["offers"][0]["price"] == 6240.0
        assert FAKE_SERPAPI_KEY not in resp.text

    def test_search_never_falls_back_to_sample_on_api_error(self, api_client, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        def fake_fail(self, *a, **kw):
            raise ProviderAPIError("SerpApi rate limit exceeded.", status_code=429)

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_live_offers", fake_fail)

        dep = (date.today() + timedelta(days=20)).isoformat()
        resp = api_client.get(
            "/api/flights/search",
            params={"origin": "MAA", "destination": "DEL", "departure_date": dep},
        )
        assert resp.status_code == 429
        assert "rate limit" in resp.json()["detail"].lower()
        assert FAKE_SERPAPI_KEY not in resp.text

    def test_search_returns_404_on_no_live_results(self, api_client, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        monkeypatch.setattr(
            agg_mod.SerpApiGoogleFlightsAdapter,
            "fetch_live_offers",
            lambda self, *a, **kw: [],
        )
        dep = (date.today() + timedelta(days=20)).isoformat()
        resp = api_client.get(
            "/api/flights/search",
            params={"origin": "MAA", "destination": "DEL", "departure_date": dep},
        )
        assert resp.status_code == 404
