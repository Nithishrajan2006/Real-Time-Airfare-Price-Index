"""
tests/test_booking_options.py
=============================
Offline mocked tests for metasearch booking fields (`airline_logo`,
`booking_token`, `google_flights_url`) and `POST /api/flights/booking-options`
(including 15-minute quota-saving cache and strict URL validation).

Zero paid SerpApi calls are consumed.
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

FAKE_KEY = "serpapi_BOOKING_TEST_SECRET_111222333"


def _sample_booking_options_payload() -> dict:
    return {
        "search_metadata": {
            "google_flights_url": "https://www.google.com/travel/flights?hl=en&gl=in&curr=INR&tfs=REAL"
        },
        "booking_options": [
            {
                "together": {
                    "book_with": "Cleartrip",
                    "price": 10891,
                    "booking_request": {
                        "url": "https://www.google.com/travel/clk/f",
                        "post_data": "u=TOKEN_CLEARTRIP",
                    },
                    "airline_logos": ["https://www.gstatic.com/flights/airline_logos/70px/6E.png"],
                }
            },
            {
                "together": {
                    "book_with": "IndiGo",
                    "price": 10786,
                    "airline": True,
                    "booking_request": {
                        "url": "https://www.google.com/travel/clk/f",
                        "post_data": "u=TOKEN_INDIGO",
                    },
                    "baggage_prices": ["1 checked bag included"],
                }
            },
            {
                "together": {
                    "book_with": "DirectGetPartner",
                    "price": 11050,
                    "booking_request": {
                        "url": "https://partner.example/book?id=1",
                    },
                }
            },
            # Insecure non-https link must be stripped to None (never passed through)
            {
                "together": {
                    "book_with": "InsecureLinkPartner",
                    "price": 11200,
                    "booking_request": {
                        "url": "http://insecure.example/book",
                    },
                }
            },
            # Invalid entries skipped
            {"together": {"book_with": "", "price": 10000}},
            {"together": {"book_with": "ZeroPrice", "price": 0}},
        ],
    }


class TestSerpApiBookingParsing:

    def test_search_extracts_logo_token_and_google_flights_url(self):
        payload = {
            "search_metadata": {
                "google_flights_url": "https://www.google.com/travel/flights?hl=en&tfs=ABC"
            },
            "best_flights": [
                {
                    "price": 10786,
                    "total_duration": 170,
                    "airline_logo": "https://www.gstatic.com/flights/airline_logos/70px/6E.png",
                    "booking_token": "BT_SAMPLE_12345",
                    "flights": [
                        {
                            "airline": "IndiGo",
                            "flight_number": "6E 848",
                            "departure_airport": {"id": "MAA", "time": "2027-01-02 06:00"},
                            "arrival_airport": {"id": "DEL", "time": "2027-01-02 08:50"},
                        }
                    ],
                }
            ],
        }
        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
            ),
        )
        offers = adapter.fetch_live_offers("MAA", "DEL", date(2027, 1, 2))
        assert len(offers) == 1
        assert offers[0]["airline_logo"] == "https://www.gstatic.com/flights/airline_logos/70px/6E.png"
        assert offers[0]["booking_token"] == "BT_SAMPLE_12345"
        assert offers[0]["google_flights_url"] == "https://www.google.com/travel/flights?hl=en&tfs=ABC"

    def test_fetch_booking_options_sorts_diffs_and_validates_urls(self):
        captured: dict = {}

        def handler(req: httpx.Request) -> httpx.Response:
            captured["params"] = dict(req.url.params)
            return httpx.Response(200, json=_sample_booking_options_payload())

        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        res = adapter.fetch_booking_options("maa", "del", date(2027, 1, 2), "BT_VALID_123")

        assert captured["params"]["booking_token"] == "BT_VALID_123"
        assert captured["params"]["departure_id"] == "MAA"
        assert captured["params"]["arrival_id"] == "DEL"
        assert captured["params"]["currency"] == "INR"
        assert res["google_flights_url"].startswith("https://www.google.com/travel/flights")

        opts = res["options"]
        assert len(opts) == 4
        assert opts[0]["provider"] == "IndiGo"
        assert opts[0]["is_airline"] is True
        assert opts[0]["is_cheapest"] is True
        assert opts[0]["price_diff_from_cheapest"] == 0.0
        assert opts[0]["booking_method"] == "POST"
        assert opts[0]["booking_url"] == "https://www.google.com/travel/clk/f"
        assert opts[0]["booking_post_data"] == "u=TOKEN_INDIGO"
        assert opts[0]["baggage_prices"] == ["1 checked bag included"]

        assert opts[1]["provider"] == "Cleartrip"
        assert opts[1]["is_cheapest"] is False
        assert opts[1]["price_diff_from_cheapest"] == 105.0

        assert opts[2]["provider"] == "DirectGetPartner"
        assert opts[2]["booking_method"] == "GET"
        assert opts[2]["booking_url"] == "https://partner.example/book?id=1"

        assert opts[3]["provider"] == "InsecureLinkPartner"
        assert opts[3]["booking_url"] is None
        assert opts[3]["booking_method"] is None
        assert res["has_official_airline_link"] is True
        assert res["official_airline_provider"] == "IndiGo"

    def test_official_airline_sorted_first_even_when_ota_is_cheaper(self):
        payload = {
            "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?hl=en"},
            "booking_options": [
                {
                    "together": {
                        "book_with": "ly.com",
                        "price": 11280,
                        "booking_request": {
                            "url": "https://www.google.com/travel/clk/f",
                            "post_data": "u=ABtZKS5F5V",
                        },
                    }
                },
                {
                    "together": {
                        "book_with": "Air India",
                        "price": 11455,
                        "airline": True,
                        "booking_request": {
                            "url": "https://www.google.com/travel/clk/f",
                            "post_data": "u=ABtZKS5VIf",
                        },
                    }
                },
                {
                    "together": {
                        "book_with": "Cleartrip",
                        "price": 11765,
                        "booking_request": {
                            "url": "https://www.google.com/travel/clk/f",
                            "post_data": "u=ABtZKS5UV1",
                        },
                    }
                },
            ],
        }
        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
            ),
        )
        res = adapter.fetch_booking_options("MAA", "DEL", date(2027, 1, 9), "BT_AI_123")
        opts = res["options"]
        # Official airline MUST be first even though ly.com is cheaper
        assert opts[0]["provider"] == "Air India"
        assert opts[0]["is_airline"] is True
        assert opts[0]["is_cheapest"] is False
        assert opts[0]["price_diff_from_cheapest"] == pytest.approx(175.0)
        assert opts[0]["booking_post_data"] == "u=ABtZKS5VIf"
        # Cheapest OTA still accurately flagged as cheapest
        assert opts[1]["provider"] == "ly.com"
        assert opts[1]["is_cheapest"] is True
        assert opts[1]["price_diff_from_cheapest"] == 0.0
        assert res["has_official_airline_link"] is True
        assert res["official_airline_provider"] == "Air India"

    def test_no_official_airline_link_when_only_otas_or_insecure(self):
        payload = {
            "booking_options": [
                {
                    "together": {
                        "book_with": "ThirdPartyOTA",
                        "price": 9000,
                        "booking_request": {"url": "https://ota.example/book"},
                    }
                },
                {
                    "together": {
                        "book_with": "IndiGo",
                        "price": 9200,
                        "airline": True,
                        "booking_request": {"url": "http://insecure.example/book"},
                    }
                },
            ]
        }
        adapter = SerpApiGoogleFlightsAdapter(
            api_key=FAKE_KEY,
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
            ),
        )
        res = adapter.fetch_booking_options("DEL", "BOM", date(2027, 1, 9), "BT_NO_OFF")
        assert res["has_official_airline_link"] is False
        assert res["official_airline_provider"] is None


class TestBookingOptionsEndpoint:

    @pytest.fixture
    def api_client(self, monkeypatch):
        import backend.main as main_mod
        from backend.config import settings

        main_mod._BOOKING_OPTIONS_CACHE.clear()
        monkeypatch.setattr(settings, "SERPAPI_KEY", FAKE_KEY)
        yield TestClient(main_mod.app)
        main_mod._BOOKING_OPTIONS_CACHE.clear()

    def test_booking_options_cached_after_first_fetch(self, api_client, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        call_count = 0

        def fake_bo(self, origin, destination, departure_date, booking_token, return_date=None, adults=1):
            nonlocal call_count
            call_count += 1
            return {
                "origin": origin,
                "destination": destination,
                "departure_date": departure_date,
                "data_source": "Google Flights (SerpApi)",
                "google_flights_url": "https://www.google.com/travel/flights?hl=en",
                "fetched_at": date.today().isoformat() + "T10:00:00",
                "options": [
                    {
                        "provider": "IndiGo",
                        "price": 10786.0,
                        "currency": "INR",
                        "is_airline": True,
                        "is_cheapest": True,
                        "price_diff_from_cheapest": 0.0,
                        "booking_url": "https://www.google.com/travel/clk/f",
                        "booking_post_data": "u=REAL_TOKEN",
                        "booking_method": "POST",
                        "airline_logos": [],
                        "baggage_prices": [],
                    }
                ],
            }

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_booking_options", fake_bo)

        body = {
            "origin": "MAA",
            "destination": "DEL",
            "departure_date": (date.today() + timedelta(days=14)).isoformat(),
            "booking_token": "BT_CACHE_TEST_999",
        }
        r1 = api_client.post("/api/flights/booking-options", json=body)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["cached"] is False
        assert d1["total_options"] == 1
        assert d1["has_official_airline_link"] is True
        assert d1["official_airline_provider"] == "IndiGo"
        assert d1["options"][0]["provider"] == "IndiGo"

        r2 = api_client.post("/api/flights/booking-options", json=body)
        assert r2.status_code == 200
        assert r2.json()["cached"] is True
        assert call_count == 1

    def test_booking_options_503_when_unconfigured(self, api_client, monkeypatch):
        from backend.config import settings

        monkeypatch.setattr(settings, "SERPAPI_KEY", "")
        r = api_client.post(
            "/api/flights/booking-options",
            json={
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": (date.today() + timedelta(days=14)).isoformat(),
                "booking_token": "BT_TEST_12345",
            },
        )
        assert r.status_code == 503

    def test_booking_options_429_scrubs_secret_no_fake_fallback(self, api_client, monkeypatch):
        import scraper.collectors.aggregator_adapter as agg_mod

        def fail_429(self, *a, **kw):
            raise ProviderAPIError(f"Rate limit with {FAKE_KEY}", status_code=429)

        monkeypatch.setattr(agg_mod.SerpApiGoogleFlightsAdapter, "fetch_booking_options", fail_429)
        r = api_client.post(
            "/api/flights/booking-options",
            json={
                "origin": "MAA",
                "destination": "DEL",
                "departure_date": (date.today() + timedelta(days=14)).isoformat(),
                "booking_token": "BT_ERR_12345",
            },
        )
        assert r.status_code == 429
        assert FAKE_KEY not in r.text

    def test_booking_options_rejects_same_route(self, api_client):
        r = api_client.post(
            "/api/flights/booking-options",
            json={
                "origin": "DEL",
                "destination": "DEL",
                "departure_date": (date.today() + timedelta(days=14)).isoformat(),
                "booking_token": "BT_BAD_12345",
            },
        )
        assert r.status_code == 400
