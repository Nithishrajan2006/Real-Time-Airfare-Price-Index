# Methodology — Real-Time Airfare Price Index for India

## 1. Motivation

India's domestic aviation sector is one of the fastest-growing in the world, with DGCA recording over 150 million passengers in FY 2023–24. Despite this scale, there is no publicly available, continuous, route-level airfare price index analogous to the CPI or WPI.

This project fills that gap by constructing a **Real-Time Airfare Price Index (RAPI)** for India using data collected from airline direct channels and authorised OTA APIs.

---

## 2. Route Selection

Six key domestic routes were chosen based on:
- **Traffic volume**: DGCA OD statistics (top 10 city pairs by passengers).
- **Geographic diversity**: North–South (DEL–MAA), West–South (BOM–BLR), regional (CJB–MAA, BLR–HYD).
- **Market competition**: Routes with ≥ 2 competing airlines for meaningful price variation.

| Route | City Pair | Approx. Distance | Classification |
|-------|-----------|-----------------|----------------|
| DEL → BOM | Delhi – Mumbai | 1,148 km | Trunk route, highest traffic |
| DEL → BLR | Delhi – Bengaluru | 1,741 km | Trunk route, tech hub demand |
| BOM → BLR | Mumbai – Bengaluru | 984 km | Trunk route |
| MAA → DEL | Chennai – Delhi | 1,754 km | Trunk route |
| CJB → MAA | Coimbatore – Chennai | 499 km | Regional, thin |
| BLR → HYD | Bengaluru – Hyderabad | 499 km | Regional, tech corridor |

---

## 3. Price Collection

### 3.1 Sources

Prices are observed from five booking channels:
1. **IndiGo Direct** — airline.indigo.com
2. **Air India Direct** — airindia.com
3. **MakeMyTrip** — OTA aggregator
4. **Cleartrip** — OTA aggregator
5. **Ixigo** — meta-search / OTA

### 3.2 Booking Windows

Prices are collected at seven booking windows (days before departure):
`[1, 3, 7, 14, 30, 60, 90]`

This captures the full demand curve from last-minute surge pricing to early-bird discounts.

### 3.3 Price Simulation (Modules 1–3)

For the academic phase, prices are generated from a parametric model:

```
price = base_fare × demand_factor × airline_multiplier
      × booking_window_multiplier(days) × source_markup × noise
```

Where:
- `base_fare`: Route-level average economy fare (from DGCA tariff data)
- `demand_factor`: Relative traffic weight of the route (1.0 = baseline)
- `airline_multiplier`: Carrier-level premium/discount (IndiGo = 1.0, Air India = 1.12)
- `booking_window_multiplier`: Parametric demand curve (see below)
- `source_markup`: Aggregator convenience fee (OTAs charge 0.5–1.5% more)
- `noise`: Uniform random ±3% to simulate real price variation

### 3.4 Booking-Window Demand Curve

| Days to Departure | Multiplier Range | Interpretation |
|-------------------|-----------------|----------------|
| < 3 | 1.80 – 2.50 | Last-minute surge |
| 3 – 6 | 1.30 – 1.80 | Near-term premium |
| 7 – 21 | 1.00 – 1.30 | Standard window |
| 22 – 60 | 0.85 – 1.00 | Advance discount |
| 61+ | 0.75 – 0.90 | Early-bird discount |

This mirrors the yield-management curves documented in academic literature on airline revenue management (see Talluri & van Ryzin, 2004).

---

## 4. Data Cleaning

The pipeline applies six sequential filters (see `data_processing/cleaning.py`):

| Step | Filter | Rationale |
|------|--------|-----------|
| 0 | Load to DataFrame | Uniform representation |
| 1 | Standardise IATA codes | Prevent case/whitespace mismatches |
| 2 | Standardise airline names | Map IATA prefixes → canonical names |
| 3 | Enforce INR currency | Index is INR-denominated; foreign currencies are errors |
| 4 | Remove price ≤ 0 | Zero or negative prices indicate data errors |
| 5 | Remove exact duplicates | Same flight + date + source means a scraping retry, not a new observation |
| 6 | Route-level deduplication | Same flight on two OTAs → keep minimum price to avoid double-counting |

---

## 5. Index Construction (Module 4 — Implemented)

### 5.1 Formula

The classic **Laspeyres price index** is implemented directly in `index_calculation/calculator.py`:

```
RAPI_t = (Σ p_it × q_i0) / (Σ p_i0 × q_i0) × 100
```

Where:
- `p_it` = deduplicated mean fare on route `i` at time `t`
- `p_i0` = base-period mean fare on route `i` (earliest stored DB `index_date`)
- `q_i0` = fixed base-period passenger-volume share on route `i` (`ROUTE_WEIGHTS`)

Only basket routes with positive fares in **both** `p_it` and `p_i0` are included in the numerator and denominator so missing routes never deflate the composite index.

Base period: **Actual earliest stored `index_date` in `daily_price_index` = 100** (exposed via `base_period_date` in the API — currently **2026-11-20** in the seeded sample database, *not* January 2024).

### 5.2 Route Weights

Weights are proportional to annual passenger traffic share from DGCA OD data.

| Route | Approx. Weight |
|-------|---------------|
| DEL–BOM | 22% |
| DEL–BLR | 18% |
| BOM–BLR | 16% |
| MAA–DEL | 15% |
| BLR–HYD | 15% |
| CJB–MAA | 14% |

### 5.3 Booking-Window Index

Implemented via `compute_booking_window_summary()` in `index_calculation/calculator.py` and exposed at `GET /api/index/booking-windows?route=ALL` (visualised in the **Booking-Window Fare Curve** chart on the Price Index & Analytics tab). Fares are cross-source deduplicated on `(flight_number, departure_date)` (lowest fare kept), restricted to `source_mode="sample"` by default so live observations are never mixed with synthetic historical data, grouped across `[1, 3, 7, 14, 30, 60, 90]` days to departure, and indexed relative to the 14-day reference window (`14d = 100.0`).

---

## 6. Limitations

1. **Synthetic historical baseline**: Live flight searches use Google Flights (SerpApi) when configured, and one-way single-adult live offers are persisted separately under `source="Google Flights (SerpApi)"`. However, the multi-day historical index series and baseline comparisons currently rely on stored calibrated/sample observations until multi-day live collection accumulates.
2. **Non-stop baseline coverage**: Stored historical sample observations cover non-stop (`stops=0`) flights only; connecting (`stops > 0`) live offers honestly report `no_history` (or compare apples-to-apples using the cheapest live non-stop offer).
3. **Static weights**: DGCA traffic shares are updated annually; real-time reweighting is out of scope for this project.
4. **Direct costs only**: Baggage fees, seat selection, and ancillary revenue are not captured.
5. **Economy class only**: Business/first class fares are excluded.
6. **Single-day snapshot**: The collector runs once per day; intra-day price volatility is not captured.

---

## 7. References

- DGCA. (2024). *Domestic Air Traffic Statistics*. Ministry of Civil Aviation, GoI.
- Talluri, K. T., & van Ryzin, G. J. (2004). *The Theory and Practice of Revenue Management*. Springer.
- ILO. (2004). *Consumer Price Index Manual: Theory and Practice*. International Labour Office.
- IATA. (2023). *Worldwide Airport Slots*. IATA Publications.
