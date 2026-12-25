"""
tests/test_phase1_p0.py
=======================
Offline mocked tests for Phase 1 (P0) fixes:
1. Deterministic non-colliding IDs for missing flight numbers.
2. Cross-group deduplication on live SerpApi offers (best_flights + other_flights).
3. Persistence of validated one-way single-adult live SerpApi offers into `fare_observations`.
4. Duplicate skip on repeated searches (no double-counting) and no persistence for round-trip/multi-adult.
5. `GET /api/flights/compare` live-vs-historical comparison (equivalent conditions, dedup, verdicts, provenance).
6. `GET /api/flights/calendar` DB-only 7-day strip (0 live API calls, no synthetic fallback).
7. Failed live API responses never substitute sample data or write fake rows.

Zero paid SerpApi calls are consumed.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, FareObservation
from scraper.collectors.aggregator_adapter import (
    ProviderAPIError,
    SerpApiGoogleFlightsAdapter,
)

FAKE_KEY = "serpapi_PHASE1_TEST_SECRET_000111222"


@pytest.fixture
def env(monkeypatch):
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
    monkeypatch.setattr(settings, "SERPAPI_KEY", FAKE_KEY)

    client = TestClient(main_mod.app)
    yield client, MemSession
    engine.dispose()


def _seed_obs(
    Session,
    *,
    airline: str = "IndiGo",
    flight_number: str,
    source: str,
    origin: str = "MAA",
    destination: str = "DEL",
    departure_date: date,
    price: float,
    stops: int = 0,
    booking_window_days: int = 14,
):
    db = Session()
    try:
        db.add(
            FareObservation(
                airline=airline,
                flight_number=flight_number,
                source=source,
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                price=price,
                currency="INR",
                collected_at=datetime(2026, 12, 10, 9, 0, 0),
                stops=stops,
                booking_window_days=booking_window_days,
                is_valid=True,
            )
        )
        db.commit()
    finally:
        db.close()


class TestUnknownFlightNumbersAndDedup:

    def test_missing_flight_numbers_do_not_collide_and_are_deterministic(self):
        payload = {
            "best_flights": [
                {
                    "price": 6200,
                    "total_duration": 165,
                    "flights": [
                        {
                            "airline": "IndiGo",
                            "departure_airport": {"id": "MAA", "time": "2027-01-19 06:00"},
                            "arrival_airport": {"id": "DEL", "time": "2027-01-19 08:45"},
                        }
                    ],
                },
                {
                    "price": 6400,
                    "total_duration": 170,
                    "flights": [
                        {
                            "airline": "IndiGo",
                            "departure_airport": {"id": "MAA", "time": "2027-01-19 19:00"},
                            "arrival_airport": {"id": "DEL", "time": "2027-01-19 21:50"},
                        }
                    ],
                },
            ]
        }

        def handler(req):
            return httpx.Response(200, json=payload)

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        run1 = adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        run2 = adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))

        assert len(run1) == 2
        assert run1[0]["flight_number"] != run1[1]["flight_number"]
        assert run1[0]["flight_number"].startswith("UNK-")
        assert run1[1]["flight_number"].startswith("UNK-")
        assert run1[0]["flight_number"] == run2[0]["flight_number"]
        assert run1[1]["flight_number"] == run2[1]["flight_number"]

    def test_duplicate_flight_across_best_and_other_keeps_lowest_price(self):
        payload = {
            "best_flights": [
                {
                    "price": 6900,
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
                    "price": 6400,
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
        }

        def handler(req):
            return httpx.Response(200, json=payload)

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        offers = adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 19))
        assert len(offers) == 1
        assert offers[0]["flight_number"] == "6E-204"
        assert offers[0]["price"] == 6400.0

        recs = adapter._parse_response(payload)
        assert len(recs) == 1
        assert recs[0].price == 6400.0


class TestLivePersistenceAndComparison:

    def test_live_one_way_persists_once_and_skips_duplicates(self, env, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        client, Session = env
        dep = date.today() + timedelta(days=14)
        other_dep = date.today() + timedelta(days=10)

        # Seed historical sample baseline (with cross-source duplicate for flight 6E-100)
        _seed_obs(Session, flight_number="6E-100", source="Ixigo", departure_date=other_dep, price=8000.0, stops=0, booking_window_days=14)
        _seed_obs(Session, flight_number="6E-100", source="MakeMyTrip", departure_date=other_dep, price=9500.0, stops=0, booking_window_days=14)
        _seed_obs(Session, flight_number="AI-200", source="Cleartrip", departure_date=other_dep, price=10000.0, stops=0, booking_window_days=14)
        # Deduped baseline = mean(8000, 10000) = 9000.0

        fake_offers = [
            {
                "airline": "IndiGo",
                "flight_number": "6E-501",
                "source": "Google Flights (SerpApi)",
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": dep,
                "price": 7200.0,
                "currency": "INR",
                "stops": 0,
                "booking_window_days": 14,
                "departure_time": "08:00",
                "arrival_time": "10:50",
                "duration_minutes": 170,
            },
            {
                "airline": "Air India",
                "flight_number": "AI-502",
                "source": "Google Flights (SerpApi)",
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": dep,
                "price": 8100.0,
                "currency": "INR",
                "stops": 0,
                "booking_window_days": 14,
                "departure_time": "11:00",
                "arrival_time": "13:55",
                "duration_minutes": 175,
            },
        ]
        monkeypatch.setattr(
            agg_mod.SerpApiGoogleFlightsAdapter,
            "fetch_live_offers",
            lambda self, *a, **kw: fake_offers,
        )

        # First live search persists 2 rows and computes live vs historical comparison
        r1 = client.get("/api/flights/search", params={"origin": "MAA", "destination": "DEL", "departure_date": dep.isoformat()})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["data_mode"] == "live"
        assert d1["db_observations_saved"] == 2
        assert d1["db_duplicates_skipped"] == 0
        cmp = d1["historical_comparison"]
        assert cmp["status"] == "compared"
        assert cmp["num_observations"] == 2
        assert cmp["historical_avg_fare"] == 9000.0
        assert cmp["price_difference"] == -1800.0
        assert cmp["pct_difference"] == -20.0
        assert cmp["verdict"] == "below_average"
        assert cmp["verdict_label"] == "Below Historical Average"
        assert cmp["historical_data_mode"] == "sample"
        assert cmp["historical_sample_count"] == 2
        assert cmp["historical_live_count"] == 0

        # Second search for same route/date skips duplicates cleanly
        r2 = client.get("/api/flights/search", params={"origin": "MAA", "destination": "DEL", "departure_date": dep.isoformat()})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["db_observations_saved"] == 0
        assert d2["db_duplicates_skipped"] == 2
        # Still compares against other_dep (not circularly against dep)
        assert d2["historical_comparison"]["historical_avg_fare"] == 9000.0

        db = Session()
        try:
            live_saved = db.query(FareObservation).filter(
                FareObservation.source == "Google Flights (SerpApi)"
            ).all()
            assert len(live_saved) == 2
            assert {r.flight_number for r in live_saved} == {"6E-501", "AI-502"}
        finally:
            db.close()

    def test_round_trip_and_multi_adult_not_persisted(self, env, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        client, Session = env
        dep = date.today() + timedelta(days=14)
        ret = dep + timedelta(days=5)
        fake_offers = [
            {
                "airline": "IndiGo",
                "flight_number": "6E-901",
                "source": "Google Flights (SerpApi)",
                "origin": "DEL",
                "destination": "BOM",
                "departure_date": dep,
                "price": 14500.0,
                "currency": "INR",
                "stops": 0,
                "booking_window_days": 14,
            }
        ]
        monkeypatch.setattr(
            agg_mod.SerpApiGoogleFlightsAdapter,
            "fetch_live_offers",
            lambda self, *a, **kw: fake_offers,
        )

        r_rt = client.get("/api/flights/search", params={"origin": "DEL", "destination": "BOM", "departure_date": dep.isoformat(), "return_date": ret.isoformat()})
        assert r_rt.status_code == 200
        assert r_rt.json()["db_observations_saved"] == 0
        assert r_rt.json()["historical_comparison"] is None

        r_adults = client.get("/api/flights/search", params={"origin": "DEL", "destination": "BOM", "departure_date": dep.isoformat(), "adults": 2})
        assert r_adults.status_code == 200
        assert r_adults.json()["db_observations_saved"] == 0
        assert r_adults.json()["historical_comparison"] is None

        db = Session()
        try:
            assert db.query(FareObservation).count() == 0
        finally:
            db.close()

    def test_compare_endpoint_above_average_nearest_window_and_no_history(self, env):
        client, Session = env
        dep = date.today() + timedelta(days=15)
        other_dep = date.today() + timedelta(days=20)
        _seed_obs(
            Session,
            flight_number="6E-301",
            source="Google Flights (SerpApi)",
            origin="DEL",
            destination="BLR",
            departure_date=other_dep,
            price=7000.0,
            stops=0,
            booking_window_days=14,
        )

        r = client.get(
            "/api/flights/compare",
            params={
                "origin": "DEL",
                "destination": "BLR",
                "departure_date": dep.isoformat(),
                "live_price": 8400,
                "stops": 0,
                "booking_window_days": 15,
            },
        )
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "compared"
        assert d["window_match_type"] == "nearest_within_tolerance"
        assert d["matched_booking_window_days"] == 14
        assert d["historical_avg_fare"] == 7000.0
        assert d["price_difference"] == 1400.0
        assert d["pct_difference"] == 20.0
        assert d["verdict"] == "above_average"
        assert d["historical_data_mode"] == "live_history"
        assert d["historical_live_count"] == 1

        # No history for a different stops filter
        r_none = client.get(
            "/api/flights/compare",
            params={
                "origin": "DEL",
                "destination": "BLR",
                "departure_date": dep.isoformat(),
                "live_price": 8400,
                "stops": 1,
                "booking_window_days": 15,
            },
        )
        assert r_none.status_code == 200
        assert r_none.json()["status"] == "no_history"
        assert r_none.json()["verdict"] == "no_history"
        assert r_none.json()["historical_avg_fare"] is None

    def test_search_falls_back_to_cheapest_nonstop_offer_when_no_1stop_history(self, env, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        client, Session = env
        dep = date.today() + timedelta(days=14)
        other_dep = date.today() + timedelta(days=10)
        _seed_obs(
            Session,
            flight_number="6E-777",
            source="Ixigo",
            origin="MAA",
            destination="DEL",
            departure_date=other_dep,
            price=13000.0,
            stops=0,
            booking_window_days=14,
        )
        fake_offers = [
            {
                "airline": "IndiGo",
                "flight_number": "6E-111",
                "source": "Google Flights (SerpApi)",
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": dep,
                "price": 10700.0,
                "currency": "INR",
                "stops": 1,
                "booking_window_days": 14,
            },
            {
                "airline": "IndiGo",
                "flight_number": "6E-222",
                "source": "Google Flights (SerpApi)",
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": dep,
                "price": 11300.0,
                "currency": "INR",
                "stops": 0,
                "booking_window_days": 14,
            },
        ]
        monkeypatch.setattr(
            agg_mod.SerpApiGoogleFlightsAdapter,
            "fetch_live_offers",
            lambda self, *a, **kw: fake_offers,
        )
        r = client.get("/api/flights/search", params={"origin": "MAA", "destination": "DEL", "departure_date": dep.isoformat()})
        assert r.status_code == 200
        cmp = r.json()["historical_comparison"]
        assert cmp["status"] == "compared"
        assert cmp["stops_filter"] == 0
        assert cmp["live_price"] == 11300.0
        assert cmp["historical_avg_fare"] == 13000.0
        assert cmp["verdict"] == "below_average"
        assert "non-stop" in cmp["baseline_note"].lower()

    def test_compare_rejects_same_origin_destination(self, env):
        client, _ = env
        r = client.get(
            "/api/flights/compare",
            params={"origin": "DEL", "destination": "DEL", "departure_date": date.today().isoformat()},
        )
        assert r.status_code == 400


class TestFareCalendarDBOnly:

    def test_calendar_makes_zero_live_calls_and_prefers_cached_live(self, env, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        client, Session = env
        start = date.today() + timedelta(days=10)
        d_live = start
        d_sample = start + timedelta(days=1)

        # Day 0 has both sample (cheaper) and cached live → must label live_cached
        _seed_obs(Session, flight_number="6E-11", source="Ixigo", departure_date=d_live, price=5000.0)
        _seed_obs(Session, flight_number="6E-12", source="Google Flights (SerpApi)", departure_date=d_live, price=5600.0)
        # Day 1 has only sample
        _seed_obs(Session, flight_number="6E-21", source="MakeMyTrip", departure_date=d_sample, price=6100.0)

        def fail_if_called(self, *a, **kw):
            raise AssertionError("Calendar endpoint must NEVER call SerpApi!")

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_live_offers", fail_if_called)

        r = client.get(
            "/api/flights/calendar",
            params={"origin": "MAA", "destination": "DEL", "start_date": start.isoformat(), "days": 7},
        )
        assert r.status_code == 200
        days = r.json()["days_data"]
        assert len(days) == 7

        assert days[0]["data_mode"] == "live_cached"
        assert days[0]["cheapest_fare"] == 5600.0
        assert days[1]["data_mode"] == "historical_sample"
        assert days[1]["cheapest_fare"] == 6100.0
        for empty_day in days[2:]:
            assert empty_day["data_mode"] == "none"
            assert empty_day["cheapest_fare"] is None

    def test_failed_live_api_does_not_persist_or_fallback(self, env, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        client, Session = env
        dep = date.today() + timedelta(days=14)

        def fake_429(self, *a, **kw):
            raise ProviderAPIError("SerpApi rate limit exceeded.", status_code=429)

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_live_offers", fake_429)

        r = client.get("/api/flights/search", params={"origin": "MAA", "destination": "DEL", "departure_date": dep.isoformat()})
        assert r.status_code == 429
        db = Session()
        try:
            assert db.query(FareObservation).count() == 0
        finally:
            db.close()
