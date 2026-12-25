"""
tests/test_apify.py
===================
Unit and FastAPI endpoint tests for the Apify Google Flights Prices API
integration (`scraper/collectors/apify_google_flights.py` and `/api/apify/*`).

All HTTP calls to Apify are mocked via `httpx.MockTransport` so tests are
fast, deterministic, offline, and never consume Apify credits or leak tokens.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from data_processing.cleaning import clean_records
from database.models import Base, FareObservation
from scraper.collectors.apify_google_flights import (
    ApifyAPIError,
    ApifyConfigError,
    ApifyGoogleFlightsCollector,
    ApifyRunError,
    validate_route_inputs,
)
from scraper.models import AirfareRecord

FAKE_TOKEN = "apify_api_TEST_SECRET_DO_NOT_LEAK_1234567890"


def _sample_apify_item(
    *,
    currency: str = "INR",
    price: float = 10420.0,
    flight_numbers: list[str] | None = None,
    airline: str = "IndiGo",
    origin: str = "MAA",
    destination: str = "DEL",
    dep_date: str = "2027-01-19",
    stops: int = 1,
) -> dict:
    return {
        "type": "flight",
        "rank": 1,
        "searchRoute": f"{origin}-{destination}",
        "origin": origin,
        "destination": destination,
        "departureDate": dep_date,
        "returnDate": "2027-01-23",
        "tripType": "Round trip",
        "cabinClass": "Economy",
        "currency": currency,
        "price": price,
        "airline": airline,
        "airlineCodes": ["6E"],
        "flightNumbers": flight_numbers if flight_numbers is not None else ["6E 588", "6E 5008"],
        "stops": stops,
        "departAirport": origin,
        "departAt": f"{dep_date} 18:55",
        "arriveAirport": destination,
        "arriveAt": "2027-01-20 01:05",
        "totalDurationMinutes": 370,
        "scrapedAt": "2026-12-19T05:00:00Z",
    }


def _mock_transport(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# ── Input Validation ─────────────────────────────────────────────────────────

class TestApifyValidation:

    def test_valid_route_normalised(self):
        dep = date.today() + timedelta(days=20)
        ret = dep + timedelta(days=4)
        orig, dest = validate_route_inputs(" maa ", "del", dep, ret)
        assert (orig, dest) == ("MAA", "DEL")

    def test_same_origin_destination_raises(self):
        dep = date.today() + timedelta(days=10)
        with pytest.raises(ValueError, match="differ"):
            validate_route_inputs("DEL", "DEL", dep)

    def test_unsupported_iata_raises(self):
        dep = date.today() + timedelta(days=10)
        with pytest.raises(ValueError, match="Unsupported"):
            validate_route_inputs("ZZZ", "DEL", dep)

    def test_return_before_departure_raises(self):
        dep = date.today() + timedelta(days=20)
        ret = dep - timedelta(days=1)
        with pytest.raises(ValueError, match="return_date"):
            validate_route_inputs("MAA", "DEL", dep, ret)

    def test_actor_input_uses_dash_route_format(self):
        c = ApifyGoogleFlightsCollector(api_token=FAKE_TOKEN)
        dep = date(2027, 1, 19)
        ret = date(2027, 1, 23)
        payload = c._build_actor_input("MAA", "DEL", dep, ret, max_items=15)
        assert payload["routes"] == ["MAA-DEL"]
        assert payload["departureDate"] == "2027-01-19"
        assert payload["returnDate"] == "2027-01-23"
        assert payload["currency"] == "INR"
        assert payload["country"] == "in"
        assert payload["maxItems"] == 15

    def test_one_way_omits_return_date(self):
        c = ApifyGoogleFlightsCollector(api_token=FAKE_TOKEN)
        payload = c._build_actor_input("CJB", "MAA", date(2027, 1, 19))
        assert "returnDate" not in payload
        assert payload["routes"] == ["CJB-MAA"]


# ── Collector Behaviour ──────────────────────────────────────────────────────

class TestApifyCollector:

    def test_missing_token_raises_config_error(self):
        c = ApifyGoogleFlightsCollector(api_token="")
        with pytest.raises(ApifyConfigError, match="APIFY_API_TOKEN"):
            c.fetch_route("MAA", "DEL", date(2027, 1, 19))

    def test_successful_inr_collection_converts_and_cleans(self):
        items = [
            _sample_apify_item(price=10420.0, flight_numbers=["6E 588", "6E 5008"], airline="IndiGo"),
            _sample_apify_item(price=11200.0, flight_numbers=["AI 540"], airline="Air India", stops=0),
            # Exact duplicate should be removed by clean_records
            _sample_apify_item(price=10420.0, flight_numbers=["6E 588", "6E 5008"], airline="IndiGo"),
        ]
        summary_kv = {
            "totals": {"searchesOk": 1, "searchesFailed": 0, "proxyTier": "residential"},
            "inputs": [{"search": "MAA-DEL", "status": "ok", "error": None}],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/runs") and request.method == "POST":
                body = json.loads(request.content.decode())
                assert body["routes"] == ["MAA-DEL"]
                assert request.headers["authorization"] == f"Bearer {FAKE_TOKEN}"
                return httpx.Response(
                    201,
                    json={
                        "data": {
                            "id": "run_ok_1",
                            "status": "SUCCEEDED",
                            "statusMessage": "2 flights saved",
                            "defaultDatasetId": "ds_ok_1",
                            "defaultKeyValueStoreId": "kv_ok_1",
                        }
                    },
                )
            if path.endswith("/records/RUN_SUMMARY"):
                return httpx.Response(200, json=summary_kv)
            if path.endswith("/datasets/ds_ok_1/items"):
                return httpx.Response(200, json=items)
            return httpx.Response(404)

        collector = ApifyGoogleFlightsCollector(
            api_token=FAKE_TOKEN, http_client=_mock_transport(handler)
        )
        res = collector.fetch_route("MAA", "DEL", date(2027, 1, 19), date(2027, 1, 23))

        assert len(res.records) == 3
        assert all(isinstance(r, AirfareRecord) for r in res.records)
        assert res.records[0].flight_number == "6E-588"
        assert res.records[0].source == "Google Flights (Apify)"
        assert res.records[0].currency == "INR"
        assert res.rich_offers[0]["departure_time"] == "18:55"
        assert res.rich_offers[0]["arrival_time"] == "01:05"
        assert res.rich_offers[0]["duration_minutes"] == 370
        assert res.diagnostics.proxy_tier == "residential"

        cleaned = clean_records(res.records)
        assert cleaned.clean_count == 2
        assert cleaned.removed_exact_duplicates == 1

    def test_non_inr_items_never_faked_as_inr(self):
        items = [_sample_apify_item(currency="USD", price=219.0)]

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/runs") and request.method == "POST":
                return httpx.Response(
                    201,
                    json={
                        "data": {
                            "id": "run_usd",
                            "status": "SUCCEEDED",
                            "statusMessage": "1 flight saved",
                            "defaultDatasetId": "ds_usd",
                            "defaultKeyValueStoreId": "kv_usd",
                        }
                    },
                )
            if path.endswith("/records/RUN_SUMMARY"):
                return httpx.Response(200, json={"totals": {"searchesOk": 1, "searchesFailed": 0}})
            if path.endswith("/datasets/ds_usd/items"):
                return httpx.Response(200, json=items)
            return httpx.Response(404)

        collector = ApifyGoogleFlightsCollector(
            api_token=FAKE_TOKEN, http_client=_mock_transport(handler)
        )
        res = collector.fetch_route("MAA", "DEL", date(2027, 1, 19))
        assert res.records == []
        assert res.diagnostics.dataset_items_count == 1
        assert res.diagnostics.skipped_non_inr == 1
        assert res.diagnostics.non_inr_currencies == ["USD"]

    def test_empty_run_reports_google_connectivity_error(self):
        summary_kv = {
            "totals": {"searchesOk": 0, "searchesFailed": 1, "proxyTier": "datacenter"},
            "inputs": [{"search": "MAA-DEL", "status": "failed", "error": "could not reach Google"}],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/runs") and request.method == "POST":
                return httpx.Response(
                    201,
                    json={
                        "data": {
                            "id": "run_empty",
                            "status": "SUCCEEDED",
                            "statusMessage": "No flights collected",
                            "defaultDatasetId": "ds_empty",
                            "defaultKeyValueStoreId": "kv_empty",
                        }
                    },
                )
            if path.endswith("/records/RUN_SUMMARY"):
                return httpx.Response(200, json=summary_kv)
            if path.endswith("/datasets/ds_empty/items"):
                return httpx.Response(200, json=[])
            return httpx.Response(404)

        collector = ApifyGoogleFlightsCollector(
            api_token=FAKE_TOKEN, http_client=_mock_transport(handler)
        )
        res = collector.fetch_route("MAA", "DEL", date(2027, 1, 19), date(2027, 1, 23))
        assert res.records == []
        assert res.diagnostics.actor_error == "could not reach Google"
        assert res.diagnostics.proxy_tier == "datacenter"
        assert res.diagnostics.searches_failed == 1

    def test_failed_actor_run_raises_run_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/runs"):
                return httpx.Response(
                    201,
                    json={
                        "data": {
                            "id": "run_fail",
                            "status": "FAILED",
                            "statusMessage": 'Input problem: "MAA" is not a route (write it like LAX-JFK)',
                            "defaultDatasetId": "ds_fail",
                            "defaultKeyValueStoreId": "kv_fail",
                        }
                    },
                )
            return httpx.Response(404)

        collector = ApifyGoogleFlightsCollector(
            api_token=FAKE_TOKEN, http_client=_mock_transport(handler)
        )
        with pytest.raises(ApifyRunError, match="not a route"):
            collector.fetch_route("MAA", "DEL", date(2027, 1, 19))

    def test_http_401_raises_api_error_without_token_leak(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text=f"Invalid token {FAKE_TOKEN}")

        collector = ApifyGoogleFlightsCollector(
            api_token=FAKE_TOKEN, http_client=_mock_transport(handler)
        )
        with pytest.raises(ApifyAPIError) as exc_info:
            collector.fetch_route("MAA", "DEL", date(2027, 1, 19))
        assert exc_info.value.status_code == 401
        assert FAKE_TOKEN not in str(exc_info.value)


# ── FastAPI Endpoint Tests ───────────────────────────────────────────────────

class TestApifyEndpoints:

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
        monkeypatch.setattr(settings, "APIFY_API_TOKEN", FAKE_TOKEN)

        yield TestClient(main_mod.app), MemSession
        engine.dispose()

    def test_status_never_exposes_token(self, api_client):
        client, _ = api_client
        resp = client.get("/api/apify/status")
        assert resp.status_code == 200
        body = resp.text
        assert FAKE_TOKEN not in body
        data = resp.json()
        assert data["configured"] is True
        assert data["actor_id"] == "insights_data~google-flights-prices-api"

    def test_collect_rejects_invalid_dates(self, api_client):
        client, _ = api_client
        resp = client.post(
            "/api/apify/collect",
            json={
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": "2027-01-25",
                "return_date": "2027-01-20",
            },
        )
        assert resp.status_code == 400

    def test_collect_saves_real_records_to_db(self, api_client, monkeypatch):
        import scraper.collectors.apify_google_flights as apify_mod

        client, MemSession = api_client
        rec = AirfareRecord(
            airline="IndiGo",
            flight_number="6E-588",
            source="Google Flights (Apify)",
            origin="MAA",
            destination="DEL",
            departure_date=date(2027, 1, 19),
            price=10420.0,
            currency="INR",
            stops=1,
            booking_window_days=31,
        )
        fake_res = apify_mod.ApifyCollectionResult(
            records=[rec],
            rich_offers=[
                {
                    **rec.model_dump(),
                    "departure_time": "18:55",
                    "arrival_time": "01:05",
                    "duration_minutes": 370,
                }
            ],
            diagnostics=apify_mod.ApifyRunDiagnostics(
                run_id="run_test_1",
                run_status="SUCCEEDED",
                proxy_tier="residential",
                searches_ok=1,
                dataset_items_count=1,
            ),
            duration_seconds=2.5,
        )
        monkeypatch.setattr(apify_mod.ApifyGoogleFlightsCollector, "fetch_route", lambda *a, **kw: fake_res)

        resp = client.post(
            "/api/apify/collect",
            json={
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": "2027-01-19",
                "return_date": "2027-01-23",
                "save_to_db": True,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["records_converted"] == 1
        assert data["db_observations_inserted"] == 1
        assert data["offers"][0]["flight_number"] == "6E-588"
        assert data["offers"][0]["departure_time"] == "18:55"
        assert FAKE_TOKEN not in resp.text

        s = MemSession()
        rows = s.query(FareObservation).filter_by(source="Google Flights (Apify)").all()
        s.close()
        assert len(rows) == 1
        assert rows[0].price == 10420.0

    def test_collect_returns_no_data_not_success_when_google_unreachable(self, api_client, monkeypatch):
        import scraper.collectors.apify_google_flights as apify_mod

        client, _ = api_client
        empty_res = apify_mod.ApifyCollectionResult(
            records=[],
            rich_offers=[],
            diagnostics=apify_mod.ApifyRunDiagnostics(
                run_id="run_empty_1",
                run_status="SUCCEEDED",
                status_message="No flights collected",
                actor_error="could not reach Google",
                proxy_tier="datacenter",
                searches_failed=1,
                dataset_items_count=0,
            ),
            duration_seconds=5.4,
        )
        monkeypatch.setattr(apify_mod.ApifyGoogleFlightsCollector, "fetch_route", lambda *a, **kw: empty_res)

        resp = client.post(
            "/api/apify/collect",
            json={
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": "2027-01-19",
                "return_date": "2027-01-23",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "no_data"
        assert data["db_observations_inserted"] == 0
        assert data["diagnostics"]["actor_error"] == "could not reach Google"
        assert data["offers"] == []
