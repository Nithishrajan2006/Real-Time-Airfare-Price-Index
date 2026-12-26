"""
scraper/collectors/aggregator_adapter.py
========================================
Authorised third-party flight-data API adapters for real-time Indian
domestic flights, schedules, flight numbers, and live INR fares.

Supported Providers
-------------------
1. **AmadeusAdapter** (Flight Offers Search API v2)
   Set in `.env`:
       AMADEUS_API_KEY=<client_id>
       AMADEUS_API_SECRET=<client_secret>
       AMADEUS_ENV=test            # or "production"
   Docs: https://developers.amadeus.com/self-service/category/flights

2. **SerpApiGoogleFlightsAdapter** (Google Flights via SerpApi)
   Set in `.env`:
       SERPAPI_KEY=<your_serpapi_key>
   Docs: https://serpapi.com/google-flights-api

IMPORTANT — Ethical & Legal Notice
------------------------------------
These adapters call *authorised* APIs exclusively. They do NOT scrape
booking sites, bypass CAPTCHAs, or violate any Terms of Service.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
from abc import abstractmethod
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from rich.console import Console

from scraper.collectors.base import BaseCollector
from scraper.models import AirfareRecord, CANONICAL_AIRLINES

console = Console()


class ProviderAPIError(RuntimeError):
    """Typed, secret-scrubbed error raised by live flight API adapters."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _scrub_secret(text: str, secret: Optional[str]) -> str:
    if not text or not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _parse_iso_duration(iso: str) -> Optional[int]:
    """Convert ISO-8601 duration like 'PT1H30M' into total minutes."""
    if not iso:
        return None
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?", iso.upper())
    if not m:
        return None
    hours = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    return hours * 60 + mins if (hours or mins) else None


def _canonical_airline(code_or_name: str) -> str:
    key = (code_or_name or "").strip().lower()
    return CANONICAL_AIRLINES.get(key, code_or_name.strip() or "Unknown")


class AggregatorAdapter(BaseCollector):
    """Abstract adapter for authorised flight-data APIs."""

    SOURCE_NAME: str = "Generic Aggregator Adapter"
    BASE_URL: str = ""

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        requests_per_minute: int = 30,
    ) -> None:
        super().__init__()
        self.api_key = api_key or os.getenv("AGGREGATOR_API_KEY", "")
        self.api_secret = api_secret or os.getenv("AGGREGATOR_API_SECRET", "")
        self._delay = 60.0 / requests_per_minute
        self._attempted_routes_count = 0

        if not self.api_key:
            self._log_warning(
                "No API key found. Configure credentials in your .env file."
            )

    def collect(self) -> List[AirfareRecord]:
        from datetime import timedelta
        from scraper.collectors.india_airlines import ROUTES

        all_records: List[AirfareRecord] = []
        for (origin, destination) in ROUTES.keys():
            self._attempted_routes_count += 1
            departure_date = date.today() + timedelta(days=14)
            try:
                raw = self._fetch_raw(origin, destination, str(departure_date))
                records = self._parse_response(raw)
                all_records.extend(records)
                self._log_success(
                    f"  Got {len(records)} live records for {origin}→{destination}"
                )
            except Exception as exc:
                self._log_error(f"Live API error for {origin}→{destination}: {exc}")
            time.sleep(self._delay)
        return all_records

    def _routes_attempted(self) -> int:
        return self._attempted_routes_count

    @abstractmethod
    def _fetch_raw(self, origin: str, destination: str, departure_date: str) -> Dict[str, Any]:
        ...

    @abstractmethod
    def _parse_response(self, raw: Dict[str, Any]) -> List[AirfareRecord]:
        ...

    def _get_auth_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}


# ── Amadeus Flight Offers Search API (v2) ────────────────────────────────────

class AmadeusAdapter(AggregatorAdapter):
    """
    Live adapter for Amadeus Flight Offers Search API (v2).
    Returns real Indian domestic flight numbers, departure/arrival times,
    durations, stops, and live INR fares.
    """

    SOURCE_NAME = "Amadeus Live API"

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        env: str | None = None,
    ) -> None:
        self.env = (env or os.getenv("AMADEUS_ENV", "test")).strip().lower()
        host = (
            "https://api.amadeus.com"
            if self.env == "production"
            else "https://test.api.amadeus.com"
        )
        self._token_url = f"{host}/v1/security/oauth2/token"
        self.BASE_URL = f"{host}/v2/shopping/flight-offers"
        self._access_token: str | None = None
        super().__init__(
            api_key=api_key or os.getenv("AMADEUS_API_KEY"),
            api_secret=api_secret or os.getenv("AMADEUS_API_SECRET"),
            requests_per_minute=10,
        )

    def _get_access_token(self) -> str:
        try:
            resp = httpx.post(
                self._token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.api_key,
                    "client_secret": self.api_secret,
                },
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()["access_token"]
        except httpx.HTTPError as exc:
            msg = _scrub_secret(_scrub_secret(f"Amadeus auth error: {exc}", self.api_key), self.api_secret)
            raise ProviderAPIError(msg, status_code=401) from exc

    def _get_auth_headers(self) -> Dict[str, str]:
        if not self._access_token:
            self._access_token = self._get_access_token()
        return {"Authorization": f"Bearer {self._access_token}"}

    def _fetch_raw(self, origin: str, destination: str, departure_date: str) -> Dict[str, Any]:
        headers = self._get_auth_headers()
        params = {
            "originLocationCode": origin.upper(),
            "destinationLocationCode": destination.upper(),
            "departureDate": departure_date,
            "adults": 1,
            "currencyCode": "INR",
            "max": 25,
        }
        try:
            resp = httpx.get(self.BASE_URL, headers=headers, params=params, timeout=20)
            resp.raise_for_status()
            return resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderAPIError("Amadeus request timed out.", status_code=504) from exc
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code if exc.response is not None else 502
            status = code if code in (400, 401, 403, 429) else 502
            msg = _scrub_secret(_scrub_secret(f"Amadeus API error (HTTP {code}).", self.api_key), self.api_secret)
            raise ProviderAPIError(msg, status_code=status) from exc
        except httpx.HTTPError as exc:
            msg = _scrub_secret(_scrub_secret(f"Amadeus network error: {exc}", self.api_key), self.api_secret)
            raise ProviderAPIError(msg, status_code=502) from exc

    def fetch_live_offers(
        self,
        origin: str,
        destination: str,
        departure_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Return rich live offer dicts (including real departure_time,
        arrival_time, duration_minutes) for GET /api/flights/search.
        """
        raw = self._fetch_raw(origin, destination, departure_date.isoformat())
        carriers = raw.get("dictionaries", {}).get("carriers", {})
        today = date.today()
        window = max(0, (departure_date - today).days)
        results: List[Dict[str, Any]] = []

        for offer in raw.get("data", []):
            try:
                itinerary = offer["itineraries"][0]
                segments = itinerary["segments"]
                first_seg = segments[0]
                last_seg = segments[-1]
                price_total = float(offer["price"]["grandTotal"])
                carrier_code = first_seg["carrierCode"]
                airline_name = _canonical_airline(
                    carrier_code if carrier_code.lower() in CANONICAL_AIRLINES else carriers.get(carrier_code, carrier_code)
                )
                dep_at = first_seg["departure"]["at"]   # e.g. "2027-01-02T07:30:00"
                arr_at = last_seg["arrival"]["at"]
                dur_mins = _parse_iso_duration(itinerary.get("duration", ""))

                results.append(
                    {
                        "airline": airline_name,
                        "flight_number": f"{carrier_code}-{first_seg['number']}",
                        "source": self.SOURCE_NAME,
                        "origin": first_seg["departure"]["iataCode"],
                        "destination": last_seg["arrival"]["iataCode"],
                        "departure_date": departure_date,
                        "price": round(price_total, 2),
                        "currency": "INR",
                        "stops": max(0, len(segments) - 1),
                        "booking_window_days": window,
                        "departure_time": dep_at[11:16] if len(dep_at) >= 16 else None,
                        "arrival_time": arr_at[11:16] if len(arr_at) >= 16 else None,
                        "duration_minutes": dur_mins,
                    }
                )
            except Exception as exc:
                self._log_warning(f"Skipped Amadeus offer: {exc}")

        results.sort(key=lambda r: r["price"])
        return results

    def _parse_response(self, raw: Dict[str, Any]) -> List[AirfareRecord]:
        records: List[AirfareRecord] = []
        today = date.today()
        for offer in raw.get("data", []):
            try:
                itinerary = offer["itineraries"][0]
                segments = itinerary["segments"]
                first_seg = segments[0]
                last_seg = segments[-1]
                dep_date = date.fromisoformat(first_seg["departure"]["at"][:10])
                carrier_code = first_seg["carrierCode"]
                records.append(
                    AirfareRecord(
                        airline=_canonical_airline(carrier_code),
                        flight_number=f"{carrier_code}-{first_seg['number']}",
                        source=self.SOURCE_NAME,
                        origin=first_seg["departure"]["iataCode"],
                        destination=last_seg["arrival"]["iataCode"],
                        departure_date=dep_date,
                        price=round(float(offer["price"]["grandTotal"]), 2),
                        currency="INR",
                        collected_at=datetime.utcnow(),
                        stops=max(0, len(segments) - 1),
                        booking_window_days=max(0, (dep_date - today).days),
                    )
                )
            except Exception as exc:
                self._log_warning(f"Could not parse Amadeus offer: {exc}")
        return records


# ── Google Flights via SerpApi ───────────────────────────────────────────────

class SerpApiGoogleFlightsAdapter(AggregatorAdapter):
    """
    Live backend-only adapter for Google Flights via SerpApi
    (`https://serpapi.com/search.json`, `engine=google_flights`).

    Reads `SERPAPI_API_KEY` (falling back to `SERPAPI_KEY`) from environment /
    root `.env`. Never logs, prints, or exposes the API key in errors.
    """

    SOURCE_NAME = "Google Flights (SerpApi)"
    BASE_URL = "https://serpapi.com/search.json"

    def __init__(
        self,
        api_key: str | None = None,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        resolved_key = (
            api_key
            if api_key is not None
            else (os.getenv("SERPAPI_API_KEY") or os.getenv("SERPAPI_KEY") or "")
        ).strip()
        self._client = http_client
        self._timeout = timeout_seconds
        super().__init__(
            api_key=resolved_key,
            requests_per_minute=20,
        )

    def _build_params(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: Optional[str] = None,
        adults: int = 1,
    ) -> Dict[str, Any]:
        orig = origin.strip().upper()
        dest = destination.strip().upper()
        if len(orig) != 3 or len(dest) != 3 or not orig.isalpha() or not dest.isalpha():
            raise ProviderAPIError(
                f"Invalid IATA airport code(s): origin='{orig}', destination='{dest}'.",
                status_code=400,
            )
        if orig == dest:
            raise ProviderAPIError(
                "Origin and destination airports must differ.",
                status_code=400,
            )
        if adults < 1 or adults > 9:
            raise ProviderAPIError("adults must be between 1 and 9.", status_code=400)

        params: Dict[str, Any] = {
            "engine": "google_flights",
            "departure_id": orig,
            "arrival_id": dest,
            "outbound_date": departure_date,
            "adults": int(adults),
            "currency": "INR",
            "hl": "en",
            "gl": "in",
            "api_key": self.api_key,
        }
        if return_date:
            if return_date < departure_date:
                raise ProviderAPIError(
                    "return_date must be on or after departure_date.",
                    status_code=400,
                )
            params["type"] = 1          # round-trip
            params["return_date"] = return_date
        else:
            params["type"] = 2          # one-way
        return params

    def _fetch_raw(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: Optional[str] = None,
        adults: int = 1,
    ) -> Dict[str, Any]:
        if not self.api_key:
            raise ProviderAPIError(
                "SERPAPI_API_KEY is not configured in the root .env file.",
                status_code=503,
            )

        params = self._build_params(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
        )

        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            resp = client.get(self.BASE_URL, params=params, timeout=self._timeout)
        except httpx.TimeoutException as exc:
            raise ProviderAPIError(
                "SerpApi Google Flights request timed out.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(
                _scrub_secret(f"SerpApi network error: {exc}", self.api_key),
                status_code=502,
            ) from exc
        finally:
            if own_client:
                client.close()

        if resp.status_code in (401, 403):
            raise ProviderAPIError(
                "SerpApi authentication failed. Verify SERPAPI_API_KEY in root .env.",
                status_code=401,
            )
        if resp.status_code == 429:
            raise ProviderAPIError(
                "SerpApi rate limit or monthly search quota exceeded (HTTP 429).",
                status_code=429,
            )
        if resp.status_code in (400, 422):
            raise ProviderAPIError(
                _scrub_secret(f"SerpApi rejected the flight query (HTTP {resp.status_code}).", self.api_key),
                status_code=400,
            )
        if resp.status_code >= 400:
            raise ProviderAPIError(
                _scrub_secret(f"SerpApi upstream error (HTTP {resp.status_code}).", self.api_key),
                status_code=502,
            )

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderAPIError(
                "SerpApi returned invalid JSON.",
                status_code=502,
            ) from exc

        if not isinstance(data, dict):
            raise ProviderAPIError(
                "SerpApi returned an unexpected response structure.",
                status_code=502,
            )

        err = data.get("error")
        if err:
            err_msg = _scrub_secret(str(err), self.api_key)
            low = err_msg.lower()
            if "hasn't returned any results" in low or "no flights" in low:
                return {"best_flights": [], "other_flights": []}
            if "invalid api key" in low or "unauthorized" in low:
                raise ProviderAPIError(
                    "SerpApi authentication failed. Verify SERPAPI_API_KEY in root .env.",
                    status_code=401,
                )
            if "run out of searches" in low or "rate limit" in low:
                raise ProviderAPIError(
                    f"SerpApi quota/rate limit error: {err_msg}",
                    status_code=429,
                )
            raise ProviderAPIError(f"SerpApi error: {err_msg}", status_code=502)

        return data

    @staticmethod
    def _extract_hhmm(raw_time: Any) -> Optional[str]:
        if not isinstance(raw_time, str):
            return None
        m = re.search(r"(\d{2}:\d{2})", raw_time)
        return m.group(1) if m else None

    @staticmethod
    def _normalise_flight_number(raw_fn: Any) -> Optional[str]:
        if not isinstance(raw_fn, str) or not raw_fn.strip():
            return None
        cleaned = re.sub(r"\s+", "-", raw_fn.strip().upper())
        return cleaned[:16] if len(cleaned) >= 3 else None

    @staticmethod
    def _unknown_flight_id(
        airline: str,
        origin: str,
        destination: str,
        dep_time_raw: Any,
        arr_time_raw: Any,
        stops: int,
        duration_minutes: Optional[int],
    ) -> str:
        """
        Deterministic fallback ID when a live provider omits `flight_number`.
        Prevents unrelated flights from colliding on a shared placeholder like
        'XX-000', while ensuring the exact same flight hashes identically for
        duplicate detection.
        """
        fingerprint = "|".join(
            [
                airline.strip().lower(),
                origin.strip().upper(),
                destination.strip().upper(),
                str(dep_time_raw or "").strip(),
                str(arr_time_raw or "").strip(),
                str(stops),
                str(duration_minutes if duration_minutes is not None else ""),
            ]
        )
        digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:8].upper()
        return f"UNK-{digest}"

    @staticmethod
    def _safe_https_url(raw_url: Any) -> Optional[str]:
        if not isinstance(raw_url, str):
            return None
        u = raw_url.strip()
        return u if u.startswith("https://") else None

    def _parse_offer_pair(
        self,
        item: Dict[str, Any],
        fallback_origin: str,
        fallback_destination: str,
        fallback_dep_date: date,
        google_flights_url: Optional[str] = None,
    ) -> Optional[tuple[AirfareRecord, Dict[str, Any]]]:
        if not isinstance(item, dict):
            return None
        legs = item.get("flights")
        if not isinstance(legs, list) or not legs:
            return None
        first_leg = legs[0]
        last_leg = legs[-1]
        if not isinstance(first_leg, dict) or not isinstance(last_leg, dict):
            return None

        raw_price = item.get("price")
        if isinstance(raw_price, str):
            raw_price = re.sub(r"[^\d.]", "", raw_price)
        try:
            price = round(float(raw_price), 2)
            if price <= 0:
                return None
        except (TypeError, ValueError):
            return None

        dep_airport = first_leg.get("departure_airport") or {}
        arr_airport = last_leg.get("arrival_airport") or {}
        orig = str(dep_airport.get("id") or fallback_origin).strip().upper()
        dest = str(arr_airport.get("id") or fallback_destination).strip().upper()

        dep_time_raw = dep_airport.get("time", "")
        arr_time_raw = arr_airport.get("time", "")
        dep_date = fallback_dep_date
        if isinstance(dep_time_raw, str) and len(dep_time_raw) >= 10:
            try:
                dep_date = date.fromisoformat(dep_time_raw[:10])
            except ValueError:
                dep_date = fallback_dep_date

        dur = item.get("total_duration")
        try:
            duration_minutes = int(dur) if dur is not None else None
        except (TypeError, ValueError):
            duration_minutes = None

        airline = _canonical_airline(str(first_leg.get("airline") or "Unknown"))
        stops = max(0, len(legs) - 1)
        window = max(0, (dep_date - date.today()).days)
        flight_num = self._normalise_flight_number(first_leg.get("flight_number")) or self._unknown_flight_id(
            airline=airline,
            origin=orig,
            destination=dest,
            dep_time_raw=dep_time_raw,
            arr_time_raw=arr_time_raw,
            stops=stops,
            duration_minutes=duration_minutes,
        )

        record = AirfareRecord(
            airline=airline,
            flight_number=flight_num,
            source=self.SOURCE_NAME,
            origin=orig,
            destination=dest,
            departure_date=dep_date,
            price=price,
            currency="INR",
            collected_at=datetime.now(timezone.utc).replace(tzinfo=None),
            stops=stops,
            booking_window_days=window,
        )

        airline_logo = self._safe_https_url(
            item.get("airline_logo") or first_leg.get("airline_logo")
        )
        raw_bt = item.get("booking_token")
        booking_token = raw_bt.strip() if isinstance(raw_bt, str) and raw_bt.strip() else None

        offer_dict: Dict[str, Any] = {
            "airline": record.airline,
            "flight_number": record.flight_number,
            "source": record.source,
            "origin": record.origin,
            "destination": record.destination,
            "departure_date": record.departure_date,
            "price": record.price,
            "currency": record.currency,
            "stops": record.stops,
            "booking_window_days": record.booking_window_days,
            "departure_time": self._extract_hhmm(dep_time_raw),
            "arrival_time": self._extract_hhmm(arr_time_raw),
            "duration_minutes": duration_minutes,
            "airline_logo": airline_logo,
            "booking_token": booking_token,
            "google_flights_url": self._safe_https_url(google_flights_url),
        }
        return record, offer_dict

    def fetch_live_offers(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
    ) -> List[Dict[str, Any]]:
        raw = self._fetch_raw(
            origin=origin,
            destination=destination,
            departure_date=departure_date.isoformat(),
            return_date=return_date.isoformat() if return_date else None,
            adults=adults,
        )
        gf_url = self._safe_https_url(
            (raw.get("search_metadata") or {}).get("google_flights_url")
        )
        groups = (raw.get("best_flights") or []) + (raw.get("other_flights") or [])
        results: List[Dict[str, Any]] = []

        for item in groups:
            try:
                parsed = self._parse_offer_pair(
                    item=item,
                    fallback_origin=origin.upper(),
                    fallback_destination=destination.upper(),
                    fallback_dep_date=departure_date,
                    google_flights_url=gf_url,
                )
                if parsed is not None:
                    results.append(parsed[1])
            except Exception as exc:
                self._log_warning(f"Skipped SerpApi flight: {exc}")

        results.sort(key=lambda r: r["price"])
        # Deduplicate repeated flights across best_flights / other_flights,
        # keeping the lowest observed fare per (flight_number, departure_date).
        seen_keys: set[tuple[str, date]] = set()
        deduped: List[Dict[str, Any]] = []
        for offer in results:
            key = (offer["flight_number"], offer["departure_date"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            deduped.append(offer)
        return deduped

    def fetch_booking_options(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        booking_token: str,
        return_date: Optional[date] = None,
        adults: int = 1,
    ) -> Dict[str, Any]:
        """
        Fetch genuine partner booking options (airlines & OTAs with real prices
        and Google Flights redirect POST requests) for a specific flight using
        SerpApi's `booking_token`. Never invents providers, prices, or URLs.
        """
        if not self.api_key:
            raise ProviderAPIError(
                "SERPAPI_API_KEY is not configured in the root .env file.",
                status_code=503,
            )
        token = (booking_token or "").strip()
        if not token:
            raise ProviderAPIError("booking_token is required.", status_code=400)

        params = self._build_params(
            origin=origin,
            destination=destination,
            departure_date=departure_date.isoformat(),
            return_date=return_date.isoformat() if return_date else None,
            adults=adults,
        )
        params["booking_token"] = token

        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            resp = client.get(self.BASE_URL, params=params, timeout=self._timeout)
        except httpx.TimeoutException as exc:
            raise ProviderAPIError(
                "SerpApi booking options request timed out.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(
                _scrub_secret(f"SerpApi network error: {exc}", self.api_key),
                status_code=502,
            ) from exc
        finally:
            if own_client:
                client.close()

        if resp.status_code in (401, 403):
            raise ProviderAPIError(
                "SerpApi authentication failed. Verify SERPAPI_API_KEY in root .env.",
                status_code=401,
            )
        if resp.status_code == 429:
            raise ProviderAPIError(
                "SerpApi rate limit or monthly search quota exceeded (HTTP 429).",
                status_code=429,
            )
        if resp.status_code in (400, 422):
            raise ProviderAPIError(
                _scrub_secret(
                    f"SerpApi rejected the booking_token query (HTTP {resp.status_code}).",
                    self.api_key,
                ),
                status_code=400,
            )
        if resp.status_code >= 400:
            raise ProviderAPIError(
                _scrub_secret(f"SerpApi upstream error (HTTP {resp.status_code}).", self.api_key),
                status_code=502,
            )

        try:
            raw = resp.json()
        except ValueError as exc:
            raise ProviderAPIError("SerpApi returned invalid JSON.", status_code=502) from exc

        if not isinstance(raw, dict):
            raise ProviderAPIError(
                "SerpApi returned an unexpected booking options response.",
                status_code=502,
            )
        if raw.get("error"):
            err_msg = _scrub_secret(str(raw["error"]), self.api_key)
            low = err_msg.lower()
            if "rate limit" in low or "run out of searches" in low:
                raise ProviderAPIError(f"SerpApi quota/rate limit error: {err_msg}", status_code=429)
            if "invalid api key" in low or "unauthorized" in low:
                raise ProviderAPIError(
                    "SerpApi authentication failed. Verify SERPAPI_API_KEY in root .env.",
                    status_code=401,
                )
            raise ProviderAPIError(f"SerpApi booking options error: {err_msg}", status_code=502)

        gf_url = self._safe_https_url(
            (raw.get("search_metadata") or {}).get("google_flights_url")
        )
        parsed_options: List[Dict[str, Any]] = []
        for bo in raw.get("booking_options") or []:
            if not isinstance(bo, dict):
                continue
            together = bo.get("together")
            if not isinstance(together, dict):
                continue
            provider_name = str(together.get("book_with") or "").strip()
            if not provider_name:
                continue
            raw_price = together.get("price")
            if isinstance(raw_price, str):
                raw_price = re.sub(r"[^\d.]", "", raw_price)
            try:
                price = round(float(raw_price), 2)
                if price <= 0:
                    continue
            except (TypeError, ValueError):
                continue

            req = together.get("booking_request") or {}
            b_url = self._safe_https_url(req.get("url")) if isinstance(req, dict) else None
            raw_post = req.get("post_data") if isinstance(req, dict) else None
            b_post = str(raw_post) if raw_post else None
            b_method = "POST" if (b_url and b_post) else ("GET" if b_url else None)

            logos = [
                u for u in (self._safe_https_url(x) for x in (together.get("airline_logos") or []))
                if u
            ]
            baggage = [str(x).strip() for x in (together.get("baggage_prices") or []) if str(x).strip()]

            parsed_options.append(
                {
                    "provider": provider_name,
                    "price": price,
                    "currency": "INR",
                    "is_airline": bool(together.get("airline")),
                    "option_title": str(together["option_title"]).strip()
                    if together.get("option_title")
                    else None,
                    "booking_url": b_url,
                    "booking_post_data": b_post,
                    "booking_method": b_method,
                    "airline_logos": logos,
                    "baggage_prices": baggage,
                }
            )

        # Compute true cheapest fare across ALL providers first, then sort
        # official operating airline options ahead of third-party OTAs.
        if parsed_options:
            min_price = min(o["price"] for o in parsed_options)
            for o in parsed_options:
                o["is_cheapest"] = o["price"] == min_price
                o["price_diff_from_cheapest"] = round(o["price"] - min_price, 2)
            parsed_options.sort(key=lambda o: (not o["is_airline"], o["price"]))

        official_with_link = next(
            (
                o for o in parsed_options
                if o["is_airline"] and o["booking_url"] and o["booking_method"] in ("POST", "GET")
            ),
            None,
        )

        return {
            "origin": origin.upper().strip(),
            "destination": destination.upper().strip(),
            "departure_date": departure_date,
            "data_source": "Google Flights (SerpApi)",
            "google_flights_url": gf_url,
            "fetched_at": datetime.now(timezone.utc).replace(tzinfo=None),
            "has_official_airline_link": official_with_link is not None,
            "official_airline_provider": (
                official_with_link["provider"] if official_with_link else None
            ),
            "options": parsed_options,
        }

    def _parse_response(self, raw: Dict[str, Any]) -> List[AirfareRecord]:
        today = date.today()
        by_key: Dict[tuple[str, date], AirfareRecord] = {}
        groups = (raw.get("best_flights") or []) + (raw.get("other_flights") or [])
        for item in groups:
            try:
                parsed = self._parse_offer_pair(
                    item=item,
                    fallback_origin="",
                    fallback_destination="",
                    fallback_dep_date=today,
                )
                if parsed is not None:
                    rec = parsed[0]
                    key = (rec.flight_number, rec.departure_date)
                    existing = by_key.get(key)
                    if existing is None or rec.price < existing.price:
                        by_key[key] = rec
            except Exception as exc:
                self._log_warning(f"Could not parse SerpApi flight: {exc}")
        return list(by_key.values())
