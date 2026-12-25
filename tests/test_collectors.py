"""
tests/test_collectors.py
========================
Unit tests for Module 1: AirfareRecord model and IndiaAirfareCollector.
"""
from __future__ import annotations

import pytest
from datetime import date, datetime, timedelta

from scraper.models import AirfareRecord, CollectionSummary, VALID_IATA_CODES
from scraper.collectors.india_airlines import (
    IndiaAirfareCollector,
    ROUTES,
    SOURCES,
    _booking_window_multiplier,
)


# ── AirfareRecord model tests ─────────────────────────────────────────────────

class TestAirfareRecord:
    """Tests for the Pydantic AirfareRecord model."""

    def _base(self, **overrides):
        """Return a dict of valid base fields, with optional overrides."""
        base = {
            "airline": "IndiGo",
            "flight_number": "6E-204",
            "source": "MakeMyTrip",
            "origin": "DEL",
            "destination": "BOM",
            "departure_date": date.today() + timedelta(days=14),
            "price": 3500.0,
            "currency": "INR",
            "collected_at": datetime.utcnow(),
            "stops": 0,
            "booking_window_days": 14,
        }
        base.update(overrides)
        return base

    def test_valid_record_creation(self):
        record = AirfareRecord(**self._base())
        assert record.airline == "IndiGo"
        assert record.origin == "DEL"
        assert record.destination == "BOM"
        assert record.price == 3500.0
        assert record.currency == "INR"

    def test_price_must_be_positive(self):
        with pytest.raises(Exception):
            AirfareRecord(**self._base(price=0.0))
        with pytest.raises(Exception):
            AirfareRecord(**self._base(price=-100.0))

    def test_invalid_iata_code_raises(self):
        with pytest.raises(Exception):
            AirfareRecord(**self._base(origin="XYZ"))

    def test_all_valid_iata_codes_accepted(self):
        # DEL→BOM is valid
        record = AirfareRecord(**self._base(origin="DEL", destination="BOM"))
        assert record.origin == "DEL"
        assert record.destination == "BOM"

    def test_iata_codes_uppercased(self):
        record = AirfareRecord(**self._base(origin="del", destination="bom"))
        assert record.origin == "DEL"
        assert record.destination == "BOM"

    def test_currency_must_be_inr(self):
        with pytest.raises(Exception):
            AirfareRecord(**self._base(currency="USD"))

    def test_stops_cannot_be_negative(self):
        with pytest.raises(Exception):
            AirfareRecord(**self._base(stops=-1))

    def test_flight_number_uppercased(self):
        record = AirfareRecord(**self._base(flight_number="6e-204"))
        assert record.flight_number == "6E-204"

    def test_airline_name_normalised_from_lowercase(self):
        record = AirfareRecord(**self._base(airline="indigo"))
        assert record.airline == "IndiGo"

    def test_air_india_normalised(self):
        record = AirfareRecord(**self._base(airline="air india"))
        assert record.airline == "Air India"

    def test_invalid_source_raises(self):
        with pytest.raises(Exception):
            AirfareRecord(**self._base(source="SomeRandomOTA"))

    def test_all_valid_sources_accepted(self):
        for source in [
            "IndiGo Direct",
            "Air India Direct",
            "MakeMyTrip",
            "Cleartrip",
            "Ixigo",
        ]:
            rec = AirfareRecord(**self._base(source=source))
            assert rec.source == source

    def test_model_dump_has_all_fields(self):
        record = AirfareRecord(**self._base())
        d = record.model_dump()
        for field in [
            "airline", "flight_number", "source", "origin", "destination",
            "departure_date", "price", "currency", "collected_at",
            "stops", "booking_window_days",
        ]:
            assert field in d, f"Missing field: {field}"


# ── Booking window multiplier tests ──────────────────────────────────────────

class TestBookingWindowMultiplier:

    def test_last_minute_is_expensive(self):
        mult = _booking_window_multiplier(1)
        assert mult >= 1.5, "Last-minute fares should be at least 1.5× base"

    def test_early_bird_is_cheaper(self):
        mult = _booking_window_multiplier(90)
        assert mult < 1.1, "90-day advance fares should be below 1.1× base"

    def test_monotone_trend(self):
        """On average, booking earlier should be cheaper."""
        import statistics
        samples_early = [_booking_window_multiplier(90) for _ in range(100)]
        samples_late  = [_booking_window_multiplier(1)  for _ in range(100)]
        assert statistics.mean(samples_early) < statistics.mean(samples_late)


# ── IndiaAirfareCollector tests ───────────────────────────────────────────────

class TestIndiaAirfareCollector:

    @pytest.fixture
    def collector(self):
        # Use a small booking window set to keep tests fast
        return IndiaAirfareCollector(booking_windows=[7, 30], seed_offset=42)

    def test_collect_returns_list_of_airfare_records(self, collector):
        records, _ = collector.run()
        assert isinstance(records, list)
        assert len(records) > 0
        assert all(isinstance(r, AirfareRecord) for r in records)

    def test_collect_covers_all_routes(self, collector):
        records, _ = collector.run()
        observed_routes = {(r.origin, r.destination) for r in records}
        for route in ROUTES:
            assert route in observed_routes, f"Route {route} not found in output"

    def test_all_currencies_are_inr(self, collector):
        records, _ = collector.run()
        assert all(r.currency == "INR" for r in records)

    def test_prices_are_positive(self, collector):
        records, _ = collector.run()
        assert all(r.price > 0 for r in records)

    def test_booking_window_days_matches_config(self, collector):
        records, _ = collector.run()
        windows_found = {r.booking_window_days for r in records}
        for w in collector.booking_windows:
            assert w in windows_found

    def test_summary_has_correct_route_count(self, collector):
        _, summary = collector.run()
        assert isinstance(summary, CollectionSummary)
        assert summary.routes_attempted == len(ROUTES)

    def test_summary_duration_is_positive(self, collector):
        _, summary = collector.run()
        assert summary.duration_seconds > 0

    def test_deterministic_with_same_seed(self):
        c1 = IndiaAirfareCollector(booking_windows=[14], seed_offset=0)
        c2 = IndiaAirfareCollector(booking_windows=[14], seed_offset=0)
        r1, _ = c1.run()
        r2, _ = c2.run()
        prices1 = sorted(r.price for r in r1)
        prices2 = sorted(r.price for r in r2)
        assert prices1 == prices2, "Same seed must produce identical prices"

    def test_different_seeds_produce_different_prices(self):
        c1 = IndiaAirfareCollector(booking_windows=[14], seed_offset=0)
        c2 = IndiaAirfareCollector(booking_windows=[14], seed_offset=999)
        r1, _ = c1.run()
        r2, _ = c2.run()
        prices1 = sorted(r.price for r in r1)
        prices2 = sorted(r.price for r in r2)
        assert prices1 != prices2, "Different seeds should produce different prices"

    def test_stops_are_non_negative(self, collector):
        records, _ = collector.run()
        assert all(r.stops >= 0 for r in records)

    def test_origins_and_destinations_are_valid_iata(self, collector):
        records, _ = collector.run()
        for r in records:
            assert r.origin in VALID_IATA_CODES
            assert r.destination in VALID_IATA_CODES
