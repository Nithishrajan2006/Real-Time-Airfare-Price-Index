"""
scraper/collectors/apify_google_flights.py
==========================================
Collector integration for the Apify **Google Flights Prices API** actor
(`insights_data/google-flights-prices-api`).

Security
--------
- Reads `APIFY_API_TOKEN` exclusively from the root `.env` / environment.
- Never hardcodes, prints, logs, or returns the API token.
- Scrubs the token from any unexpected exception text before raising/returning.

Honesty & Data Integrity
------------------------
- Never fabricates or substitutes simulated data for live results.
- Strictly enforces INR when converting to `AirfareRecord`; non-INR items are
  counted and reported in diagnostics rather than silently converted or saved.
- Reads the actor's `RUN_SUMMARY` key-value record on every run so empty or
  failed runs (e.g. `"could not reach Google"`, invalid route format, proxy
  blocks) are accurately diagnosed and surfaced.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

from scraper.collectors.base import BaseCollector
from scraper.models import AirfareRecord, CANONICAL_AIRLINES, VALID_IATA_CODES

# Load root `.env` safely (without printing values)
_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_ROOT / ".env")

APIFY_API_BASE = "https://api.apify.com/v2"
DEFAULT_ACTOR_ID = "insights_data~google-flights-prices-api"
SOURCE_LABEL = "Google Flights (Apify)"

_TERMINAL_STATUSES = frozenset({"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"})


# ── Custom exceptions ────────────────────────────────────────────────────────

class ApifyIntegrationError(RuntimeError):
    """Base error for Apify integration failures (token-scrubbed)."""


class ApifyConfigError(ApifyIntegrationError):
    """Raised when required Apify configuration (e.g. APIFY_API_TOKEN) is missing."""


class ApifyAPIError(ApifyIntegrationError):
    """Raised when Apify REST API returns an HTTP error (e.g. 401/403/402/404)."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ApifyRunError(ApifyIntegrationError):
    """Raised when the actor run itself ends in FAILED / ABORTED / TIMED-OUT."""

    def __init__(
        self,
        message: str,
        run_id: Optional[str] = None,
        run_status: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.run_id = run_id
        self.run_status = run_status


# ── Diagnostics & result containers ──────────────────────────────────────────

@dataclass
class ApifyRunDiagnostics:
    run_id: Optional[str] = None
    run_status: Optional[str] = None
    status_message: Optional[str] = None
    actor_error: Optional[str] = None
    proxy_tier: Optional[str] = None
    searches_ok: int = 0
    searches_failed: int = 0
    dataset_items_count: int = 0
    skipped_non_inr: int = 0
    skipped_invalid: int = 0
    non_inr_currencies: List[str] = field(default_factory=list)


@dataclass
class ApifyCollectionResult:
    records: List[AirfareRecord]
    rich_offers: List[Dict[str, Any]]
    diagnostics: ApifyRunDiagnostics
    duration_seconds: float


# ── Helpers ──────────────────────────────────────────────────────────────────

def _scrub_secret(text: str, secret: str) -> str:
    """Remove any accidental occurrence of the token from text."""
    if not text or not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _normalise_actor_id(actor_id: str) -> str:
    """Apify REST API uses `username~actor-name` instead of `username/actor-name`."""
    return actor_id.strip().replace("/", "~")


def _normalise_flight_number(item: Dict[str, Any]) -> str:
    """
    Convert Apify's `flightNumbers` list (e.g. `['6E 588', '6E 5008']`) into a
    compact `AirfareRecord`-compatible flight number (e.g. `'6E-588'`).
    """
    fns = item.get("flightNumbers")
    if isinstance(fns, list) and fns:
        raw = str(fns[0]).strip()
    else:
        legs = item.get("legs")
        if isinstance(legs, list) and legs and legs[0].get("flightNumber"):
            raw = str(legs[0]["flightNumber"]).strip()
        else:
            code = ""
            codes = item.get("airlineCodes")
            if isinstance(codes, list) and codes:
                code = str(codes[0]).strip()
            raw = f"{code or 'XX'}-000"
    cleaned = re.sub(r"\s+", "-", raw.upper())
    return cleaned[:16] if len(cleaned) >= 3 else f"{cleaned}-00"


def _normalise_airline(item: Dict[str, Any]) -> str:
    airline = str(item.get("airline") or "").strip()
    if airline:
        return CANONICAL_AIRLINES.get(airline.lower(), airline)
    codes = item.get("airlineCodes")
    if isinstance(codes, list) and codes:
        c = str(codes[0]).strip().lower()
        return CANONICAL_AIRLINES.get(c, c.upper())
    return "Unknown"


def _extract_hhmm(ts: Any) -> Optional[str]:
    """Extract 'HH:MM' from strings like '2027-01-19 18:55' or ISO timestamps."""
    if not isinstance(ts, str):
        return None
    m = re.search(r"(\d{2}:\d{2})", ts)
    return m.group(1) if m else None


def validate_route_inputs(
    origin: str,
    destination: str,
    departure_date: date,
    return_date: Optional[date] = None,
) -> Tuple[str, str]:
    orig = origin.strip().upper()
    dest = destination.strip().upper()
    if orig not in VALID_IATA_CODES:
        raise ValueError(
            f"Unsupported origin airport '{orig}'. Valid IATA codes: {sorted(VALID_IATA_CODES)}"
        )
    if dest not in VALID_IATA_CODES:
        raise ValueError(
            f"Unsupported destination airport '{dest}'. Valid IATA codes: {sorted(VALID_IATA_CODES)}"
        )
    if orig == dest:
        raise ValueError("Origin and destination airports must differ.")
    if return_date is not None and return_date < departure_date:
        raise ValueError("return_date must be on or after departure_date.")
    return orig, dest


# ── Collector Class ──────────────────────────────────────────────────────────

class ApifyGoogleFlightsCollector(BaseCollector):
    """
    Runs the Apify `insights_data/google-flights-prices-api` actor for one or
    more Indian domestic routes, retrieves dataset results & RUN_SUMMARY
    diagnostics, and converts valid INR flight items into `AirfareRecord`.
    """

    SOURCE_NAME = SOURCE_LABEL

    def __init__(
        self,
        api_token: Optional[str] = None,
        actor_id: Optional[str] = None,
        timeout_seconds: Optional[int] = None,
        use_apify_proxy: Optional[bool] = None,
        routes: Optional[List[Tuple[str, str]]] = None,
        departure_date: Optional[date] = None,
        return_date: Optional[date] = None,
        poll_interval_seconds: float = 2.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__()
        self._token = (
            api_token if api_token is not None else os.getenv("APIFY_API_TOKEN", "")
        ).strip()
        self.actor_id = _normalise_actor_id(
            actor_id or os.getenv("APIFY_GOOGLE_FLIGHTS_ACTOR", DEFAULT_ACTOR_ID)
        )
        self.timeout_seconds = int(
            timeout_seconds
            if timeout_seconds is not None
            else os.getenv("APIFY_TIMEOUT_SECONDS", "120")
        )
        env_proxy = os.getenv("APIFY_USE_PROXY", "false").lower() == "true"
        self.use_apify_proxy = env_proxy if use_apify_proxy is None else use_apify_proxy
        self.poll_interval_seconds = max(0.05, float(poll_interval_seconds))
        self._client = http_client

        # Defaults when invoked as a standalone BaseCollector via `.collect()`
        self._routes = routes
        self._departure_date = departure_date or (date.today() + timedelta(days=14))
        self._return_date = return_date
        self._attempted_routes_count = 0

    def _headers(self) -> Dict[str, str]:
        if not self._token:
            raise ApifyConfigError(
                "APIFY_API_TOKEN is not configured in the root .env file."
            )
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    def _build_actor_input(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
        travel_class: str = "economy",
        max_items: int = 20,
        currency: str = "INR",
        country: str = "in",
        use_apify_proxy: Optional[bool] = None,
    ) -> Dict[str, Any]:
        proxy_flag = self.use_apify_proxy if use_apify_proxy is None else use_apify_proxy
        payload: Dict[str, Any] = {
            "routes": [f"{origin}-{destination}"],
            "departureDate": departure_date.isoformat(),
            "adults": max(1, int(adults)),
            "children": 0,
            "infantsOnLap": 0,
            "travelClass": travel_class,
            "sortBy": "best",
            "maxStops": "any",
            "currency": currency.upper(),
            "country": country.lower(),
            "language": "en-US",
            "maxItems": max(1, min(int(max_items), 100)),
            "excludeBasic": False,
            "fetchBookingOptions": False,
            "resolveReturnFlights": False,
            "concurrency": 1,
            "proxyConfiguration": {"useApifyProxy": bool(proxy_flag)},
        }
        if return_date is not None:
            payload["returnDate"] = return_date.isoformat()
        return payload

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=30.0), True

    def _raise_for_apify_status(self, resp: httpx.Response, context: str) -> None:
        if resp.status_code < 400:
            return
        detail = _scrub_secret(resp.text[:300], self._token)
        if resp.status_code == 401:
            msg = "Apify authentication failed (HTTP 401). Check APIFY_API_TOKEN in .env."
        elif resp.status_code == 402:
            msg = "Apify account limit or payment required (HTTP 402)."
        elif resp.status_code == 403:
            msg = f"Apify access forbidden (HTTP 403) while {context}: {detail}"
        elif resp.status_code == 404:
            msg = f"Apify resource not found (HTTP 404) while {context}. Verify actor ID '{self.actor_id}'."
        else:
            msg = f"Apify API error (HTTP {resp.status_code}) while {context}: {detail}"
        raise ApifyAPIError(msg, status_code=resp.status_code)

    def _poll_run(self, client: httpx.Client, run_id: str) -> Dict[str, Any]:
        deadline = time.monotonic() + self.timeout_seconds
        url = f"{APIFY_API_BASE}/actor-runs/{run_id}"
        while True:
            resp = client.get(url, headers=self._headers())
            self._raise_for_apify_status(resp, f"polling run {run_id}")
            data = resp.json().get("data", {})
            status = data.get("status")
            if status in _TERMINAL_STATUSES:
                return data
            if time.monotonic() >= deadline:
                raise ApifyRunError(
                    f"Apify run {run_id} timed out after {self.timeout_seconds}s (last status: {status}).",
                    run_id=run_id,
                    run_status=status,
                )
            time.sleep(self.poll_interval_seconds)

    def _fetch_run_summary(
        self, client: httpx.Client, kv_store_id: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if not kv_store_id:
            return None
        try:
            resp = client.get(
                f"{APIFY_API_BASE}/key-value-stores/{kv_store_id}/records/RUN_SUMMARY",
                headers=self._headers(),
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            return None
        return None

    def _convert_items(
        self,
        items: List[Dict[str, Any]],
        fallback_origin: str,
        fallback_destination: str,
        fallback_dep_date: date,
        diagnostics: ApifyRunDiagnostics,
    ) -> Tuple[List[AirfareRecord], List[Dict[str, Any]]]:
        """Convert Apify dataset items into validated INR `AirfareRecord`s."""
        records: List[AirfareRecord] = []
        rich_offers: List[Dict[str, Any]] = []
        today = date.today()
        non_inr_set: set[str] = set()

        for item in items:
            if not isinstance(item, dict):
                diagnostics.skipped_invalid += 1
                continue

            item_type = str(item.get("type") or "flight").lower()
            if item_type != "flight":
                continue

            currency = str(item.get("currency") or "").strip().upper()
            if currency != "INR":
                diagnostics.skipped_non_inr += 1
                if currency:
                    non_inr_set.add(currency)
                continue

            raw_price = item.get("price")
            try:
                price = round(float(raw_price), 2)
                if price <= 0:
                    raise ValueError("non-positive price")
            except (TypeError, ValueError):
                diagnostics.skipped_invalid += 1
                continue

            origin = str(item.get("origin") or item.get("departAirport") or fallback_origin).strip().upper()
            dest = str(item.get("destination") or item.get("arriveAirport") or fallback_destination).strip().upper()

            dep_str = str(item.get("departureDate") or fallback_dep_date.isoformat())[:10]
            try:
                dep_date = date.fromisoformat(dep_str)
            except ValueError:
                dep_date = fallback_dep_date

            collected_at = datetime.utcnow()
            scraped_at = item.get("scrapedAt")
            if isinstance(scraped_at, str):
                try:
                    collected_at = datetime.fromisoformat(
                        scraped_at.replace("Z", "+00:00")
                    ).replace(tzinfo=None)
                except ValueError:
                    pass

            stops = max(0, int(item.get("stops") or 0))
            flight_number = _normalise_flight_number(item)
            airline = _normalise_airline(item)
            booking_window = max(0, (dep_date - today).days)

            try:
                rec = AirfareRecord(
                    airline=airline,
                    flight_number=flight_number,
                    source=self.SOURCE_NAME,
                    origin=origin,
                    destination=dest,
                    departure_date=dep_date,
                    price=price,
                    currency="INR",
                    collected_at=collected_at,
                    stops=stops,
                    booking_window_days=booking_window,
                )
            except Exception as exc:
                self._log_warning(f"Skipped invalid Apify flight record: {exc}")
                diagnostics.skipped_invalid += 1
                continue

            records.append(rec)
            rich_offers.append(
                {
                    **rec.model_dump(),
                    "departure_time": _extract_hhmm(item.get("departAt")),
                    "arrival_time": _extract_hhmm(item.get("arriveAt")),
                    "duration_minutes": item.get("totalDurationMinutes"),
                }
            )

        diagnostics.non_inr_currencies = sorted(non_inr_set)
        rich_offers.sort(key=lambda o: o["price"])
        return records, rich_offers

    def fetch_route(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: Optional[date] = None,
        adults: int = 1,
        travel_class: str = "economy",
        max_items: int = 20,
        currency: str = "INR",
        country: str = "in",
        use_apify_proxy: Optional[bool] = None,
    ) -> ApifyCollectionResult:
        """
        Execute the Apify Google Flights Prices API actor for a single route,
        inspect `RUN_SUMMARY` diagnostics, and return validated `AirfareRecord`s.
        """
        orig, dest = validate_route_inputs(origin, destination, departure_date, return_date)
        self._attempted_routes_count += 1
        t0 = time.perf_counter()

        actor_input = self._build_actor_input(
            origin=orig,
            destination=dest,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
            travel_class=travel_class,
            max_items=max_items,
            currency=currency,
            country=country,
            use_apify_proxy=use_apify_proxy,
        )
        headers = self._headers()
        diagnostics = ApifyRunDiagnostics()

        client, should_close = self._get_client()
        try:
            try:
                start_resp = client.post(
                    f"{APIFY_API_BASE}/acts/{self.actor_id}/runs",
                    headers=headers,
                    json=actor_input,
                )
            except httpx.HTTPError as exc:
                raise ApifyAPIError(
                    _scrub_secret(f"Network error starting Apify actor: {exc}", self._token)
                ) from exc

            self._raise_for_apify_status(start_resp, f"starting actor '{self.actor_id}'")
            run_data = start_resp.json().get("data", {})
            run_id = run_data.get("id")
            diagnostics.run_id = run_id

            if run_data.get("status") not in _TERMINAL_STATUSES:
                if not run_id:
                    raise ApifyAPIError("Apify did not return a run ID.")
                run_data = self._poll_run(client, run_id)

            diagnostics.run_status = run_data.get("status")
            diagnostics.status_message = _scrub_secret(
                str(run_data.get("statusMessage") or ""), self._token
            ) or None

            summary = self._fetch_run_summary(client, run_data.get("defaultKeyValueStoreId"))
            if isinstance(summary, dict):
                totals = summary.get("totals") or {}
                diagnostics.proxy_tier = totals.get("proxyTier")
                diagnostics.searches_ok = int(totals.get("searchesOk") or 0)
                diagnostics.searches_failed = int(totals.get("searchesFailed") or 0)
                inputs_info = summary.get("inputs") or []
                if inputs_info and isinstance(inputs_info[0], dict):
                    err_txt = inputs_info[0].get("error")
                    if err_txt:
                        diagnostics.actor_error = _scrub_secret(str(err_txt), self._token)

            if diagnostics.run_status != "SUCCEEDED":
                msg = (
                    diagnostics.actor_error
                    or diagnostics.status_message
                    or f"Actor run ended with status {diagnostics.run_status}"
                )
                raise ApifyRunError(
                    f"Apify actor failed ({diagnostics.run_status}): {msg}",
                    run_id=diagnostics.run_id,
                    run_status=diagnostics.run_status,
                )

            dataset_id = run_data.get("defaultDatasetId")
            items: List[Dict[str, Any]] = []
            if dataset_id:
                ds_resp = client.get(
                    f"{APIFY_API_BASE}/datasets/{dataset_id}/items",
                    headers=headers,
                )
                self._raise_for_apify_status(ds_resp, f"reading dataset {dataset_id}")
                raw_items = ds_resp.json()
                if isinstance(raw_items, list):
                    items = raw_items

            diagnostics.dataset_items_count = len(items)
            records, rich_offers = self._convert_items(
                items=items,
                fallback_origin=orig,
                fallback_destination=dest,
                fallback_dep_date=departure_date,
                diagnostics=diagnostics,
            )

            return ApifyCollectionResult(
                records=records,
                rich_offers=rich_offers,
                diagnostics=diagnostics,
                duration_seconds=round(time.perf_counter() - t0, 3),
            )
        finally:
            if should_close:
                client.close()

    # ── BaseCollector interface ──────────────────────────────────────────────

    def collect(self) -> List[AirfareRecord]:
        from scraper.collectors.india_airlines import ROUTES

        target_routes = self._routes if self._routes is not None else list(ROUTES.keys())
        all_records: List[AirfareRecord] = []
        for origin, dest in target_routes:
            try:
                res = self.fetch_route(
                    origin=origin,
                    destination=dest,
                    departure_date=self._departure_date,
                    return_date=self._return_date,
                )
                all_records.extend(res.records)
                if res.records:
                    self._log_success(
                        f"Collected {len(res.records)} live INR flights for {origin}→{dest}"
                    )
                else:
                    reason = (
                        res.diagnostics.actor_error
                        or res.diagnostics.status_message
                        or "0 flight records returned"
                    )
                    self._log_warning(f"No live INR flights for {origin}→{dest}: {reason}")
            except ApifyIntegrationError as exc:
                self._log_error(f"Apify failed for {origin}→{dest}: {exc}")
        self._records = all_records
        return all_records

    def _routes_attempted(self) -> int:
        return self._attempted_routes_count
