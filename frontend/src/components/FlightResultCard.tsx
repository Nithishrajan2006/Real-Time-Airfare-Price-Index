import { useState } from 'react'
import {
  AlertCircle,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Clock,
  ExternalLink,
  Loader2,
  Tag,
  Zap,
} from 'lucide-react'
import { api } from '../api/client'
import type { BookingOption, BookingOptionsResponse } from '../types/api'
import { AIRLINE_STYLE, type FlightGroup } from '../utils/flightSchedule'

interface Props {
  group: FlightGroup
  avgRoutePrice: number
  lastFetchedAt?: string | null
  isLive?: boolean
  fallbackGoogleFlightsUrl?: string | null
}

function parsePostDataFields(postData: string): Array<[string, string]> {
  try {
    return Array.from(new URLSearchParams(postData).entries())
  } catch {
    return []
  }
}

function formatFetchedTime(ts?: string | null): string | null {
  if (!ts) return null
  const dt = new Date(ts.endsWith('Z') ? ts : `${ts}Z`)
  if (Number.isNaN(dt.getTime())) return null
  return dt.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function hasValidBookingLink(option: BookingOption): boolean {
  if (!option.booking_url?.startsWith('https://')) return false
  if (option.booking_method === 'POST') return Boolean(option.booking_post_data)
  return option.booking_method === 'GET'
}

function BookNowControl({
  option,
  labelPrefix = 'Book on',
  fullWidth = false,
}: {
  option: BookingOption
  labelPrefix?: string
  fullWidth?: boolean
}) {
  const label = `${labelPrefix} ${option.provider}`
  const widthClass = fullWidth ? 'w-full justify-center py-2 px-4 text-sm rounded-xl' : 'py-1.5 px-3.5 text-xs rounded-lg'

  if (
    option.booking_method === 'POST' &&
    option.booking_url?.startsWith('https://') &&
    option.booking_post_data
  ) {
    const fields = parsePostDataFields(option.booking_post_data)
    return (
      <form
        method="POST"
        action={option.booking_url}
        target="_blank"
        rel="noopener noreferrer"
        className={fullWidth ? 'w-full block' : 'inline-block'}
      >
        {fields.map(([k, v], i) => (
          <input key={`${k}-${i}`} type="hidden" name={k} value={v} />
        ))}
        <button
          type="submit"
          className={`inline-flex items-center gap-1.5 bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold shadow-sm transition-colors whitespace-nowrap ${widthClass}`}
          title={`Open official ${option.provider} booking page in a new tab`}
        >
          {label}
          <ExternalLink className="w-3 h-3" />
        </button>
      </form>
    )
  }

  if (option.booking_method === 'GET' && option.booking_url?.startsWith('https://')) {
    return (
      <a
        href={option.booking_url}
        target="_blank"
        rel="noopener noreferrer"
        className={`inline-flex items-center gap-1.5 bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold shadow-sm transition-colors whitespace-nowrap ${widthClass}`}
        title={`Open ${option.provider} booking page in a new tab`}
      >
        {label}
        <ExternalLink className="w-3 h-3" />
      </a>
    )
  }

  return (
    <span className="text-[11px] font-medium text-slate-400 italic whitespace-nowrap">
      {option.is_airline ? 'Official booking link unavailable' : 'Booking link unavailable'}
    </span>
  )
}

export default function FlightResultCard({
  group,
  avgRoutePrice,
  lastFetchedAt,
  isLive = false,
  fallbackGoogleFlightsUrl = null,
}: Props) {
  const offer = group.primary
  const [expanded, setExpanded] = useState(false)
  const [logoFailed, setLogoFailed] = useState(false)
  const [bookingLoading, setBookingLoading] = useState(false)
  const [bookingError, setBookingError] = useState<string | null>(null)
  const [bookingData, setBookingData] = useState<BookingOptionsResponse | null>(null)

  const style = AIRLINE_STYLE[offer.airline] ?? {
    code: offer.airline.slice(0, 2).toUpperCase(),
    bg: 'bg-slate-600',
    text: 'text-white',
  }

  const savings = avgRoutePrice > offer.price ? Math.round(avgRoutePrice - offer.price) : 0
  const stopsText =
    offer.stops === 0 ? 'Non-stop' : offer.stops === 1 ? '1 stop' : `${offer.stops} stops`
  const fetchedLabel = formatFetchedTime(lastFetchedAt)
  const googleFlightsUrl =
    bookingData?.google_flights_url || offer.google_flights_url || fallbackGoogleFlightsUrl || null
  const officialAirlineOption =
    bookingData?.options.find(opt => opt.is_airline && hasValidBookingLink(opt)) ?? null
  const directOfferBookingUrl =
    isLive && offer.booking_url?.startsWith('https://') ? offer.booking_url : null

  const badgeStyle =
    offer.badge === 'Cheapest'
      ? 'bg-[#FF8A3D] text-white border-[#FF8A3D]'
      : offer.badge === 'Fastest'
      ? 'bg-[#ECFEFF] text-[#0E7490] border-[#22D3EE]'
      : 'bg-[#EFF6FF] text-[#2563EB] border-[#2563EB]/25'

  async function handleToggleDeals() {
    const nextOpen = !expanded
    setExpanded(nextOpen)
    if (nextOpen && isLive && offer.booking_token && !bookingData && !bookingLoading) {
      setBookingLoading(true)
      setBookingError(null)
      try {
        const res = await api.bookingOptions({
          origin: offer.origin,
          destination: offer.destination,
          departure_date: offer.departure_date,
          booking_token: offer.booking_token,
        })
        setBookingData(res)
      } catch (e) {
        setBookingError(
          e instanceof Error ? e.message : 'Unable to fetch booking options right now.'
        )
      } finally {
        setBookingLoading(false)
      }
    }
  }

  return (
    <div
      className={`relative bg-white rounded-2xl border shadow-sm hover:shadow-md transition-all overflow-hidden ${
        offer.badge === 'Cheapest'
          ? 'border-[#FF8A3D]/60 hover:border-[#FF8A3D]'
          : 'border-[#E1E8F5] hover:border-[#2563EB]/50'
      }`}
    >
      {/* Top Badge Strip */}
      {(offer.badge || group.providerCount > 1) && (
        <div className="px-5 pt-2.5 flex flex-wrap items-center gap-2">
          {offer.badge && (
            <span
              className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${badgeStyle}`}
            >
              {offer.badge === 'Cheapest' ? (
                <Tag className="w-3 h-3" />
              ) : (
                <Zap className="w-3 h-3" />
              )}
              {offer.badge}
            </span>
          )}
          {group.providerCount > 1 && (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold border bg-[#F4F7FC] text-[#101B3D] border-[#E1E8F5]">
              Compare {group.providerCount} providers
            </span>
          )}
        </div>
      )}

      {/* Main Card Row */}
      <div className="px-5 py-4 flex flex-col md:flex-row md:items-center gap-4">
        {/* Airline Logo + Name + Flight Number */}
        <div className="flex items-center gap-3 md:w-[195px] flex-shrink-0">
          {offer.airline_logo && !logoFailed ? (
            <div className="w-10 h-10 rounded-xl bg-white border border-[#E1E8F5] flex items-center justify-center p-1 shadow-sm flex-shrink-0 overflow-hidden">
              <img
                src={offer.airline_logo}
                alt={offer.airline}
                onError={() => setLogoFailed(true)}
                className="w-full h-full object-contain"
              />
            </div>
          ) : (
            <div
              className={`w-10 h-10 rounded-xl ${style.bg} ${style.text} flex items-center justify-center font-extrabold text-sm shadow-sm flex-shrink-0`}
            >
              {style.code}
            </div>
          )}
          <div className="min-w-0">
            <p className="text-sm font-bold text-[#101B3D] truncate">{offer.airline}</p>
            <p className="text-xs text-slate-500 font-mono">{offer.flight_number}</p>
          </div>
        </div>

        {/* Schedule: Dep — Duration — Arr */}
        <div className="flex-1 flex items-center justify-between md:justify-center gap-4 md:gap-8">
          <div className="text-left md:text-right">
            <p className="text-xl font-extrabold text-[#101B3D] leading-none tabular-nums">
              {offer.depTimeStr}
            </p>
            <p className="text-xs font-semibold text-slate-500 mt-1">{offer.origin}</p>
          </div>

          <div className="flex-1 max-w-[140px] flex flex-col items-center">
            <span className="text-[11px] font-semibold text-slate-500 mb-1">
              {offer.durationStr}
              {offer.isEstimatedSchedule && (
                <span
                  className="ml-1 text-[9px] uppercase text-[#C25712] font-bold"
                  title="Illustrative schedule for sample data"
                >
                  Est.
                </span>
              )}
            </span>
            <div className="relative w-full h-[2px] bg-[#CBD5E1] rounded-full flex items-center justify-between">
              <span className="w-2 h-2 rounded-full bg-[#101B3D]" />
              <span className="w-2 h-2 rounded-full bg-[#2563EB]" />
            </div>
            <span className="text-[11px] font-semibold text-emerald-600 mt-1">
              {stopsText}
            </span>
          </div>

          <div className="text-right md:text-left">
            <p className="text-xl font-extrabold text-[#101B3D] leading-none tabular-nums">
              {offer.arrTimeStr}
            </p>
            <p className="text-xs font-semibold text-slate-500 mt-1">{offer.destination}</p>
          </div>
        </div>

        {/* Price + Primary Action Column */}
        <div className="flex md:flex-col lg:flex-row items-center md:items-end lg:items-center justify-between gap-3 md:gap-2 lg:gap-4 pt-3 md:pt-0 border-t md:border-t-0 border-[#E1E8F5] flex-shrink-0">
          <div className="text-left md:text-right">
            <p
              className={`text-2xl font-extrabold leading-none tabular-nums ${
                offer.badge === 'Cheapest' ? 'text-[#E0671B]' : 'text-[#101B3D]'
              }`}
            >
              ₹{offer.price.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
            </p>
            {group.providerCount > 1 ? (
              <p className="text-xs font-bold text-emerald-600 mt-1">
                from {offer.source}
              </p>
            ) : savings > 0 ? (
              <p className="text-xs font-bold text-emerald-600 mt-1">
                ₹{savings.toLocaleString('en-IN')} below search avg
              </p>
            ) : (
              <p className="text-xs font-medium text-slate-500 mt-1">
                {offer.source}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-1.5 min-w-[164px]">
            {isLive && !offer.booking_token && !directOfferBookingUrl ? (
              <span className="w-full text-center rounded-xl bg-slate-100 border border-[#E1E8F5] text-slate-500 font-semibold text-[11px] py-2 px-3 whitespace-nowrap">
                Official booking link unavailable
              </span>
            ) : (
              <button
                type="button"
                onClick={handleToggleDeals}
                aria-expanded={expanded}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold text-sm py-2 px-4 shadow-sm shadow-[#2563EB]/20 transition-colors whitespace-nowrap"
              >
                {bookingLoading ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : null}
                {expanded
                  ? isLive
                    ? 'Hide Details'
                    : 'Hide Booking Links'
                  : isLive
                  ? 'Show Details'
                  : group.providerCount > 1
                  ? 'Compare Deals'
                  : 'View Details'}
                {!bookingLoading &&
                  isLive &&
                  (expanded ? (
                    <ChevronUp className="w-4 h-4" />
                  ) : (
                    <ChevronDown className="w-4 h-4" />
                  ))}
              </button>
            )}
            {isLive && bookingData && !officialAirlineOption && !directOfferBookingUrl && (
              <span className="text-center text-[10px] font-semibold text-slate-500">
                Official booking link unavailable
              </span>
            )}
            {isLive && googleFlightsUrl && (
              <a
                href={googleFlightsUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="w-full inline-flex items-center justify-center gap-1 rounded-lg bg-[#EFF6FF] hover:bg-[#DBEAFE] text-[#2563EB] border border-[#2563EB]/20 font-semibold text-[11px] py-1 px-2.5 transition-colors whitespace-nowrap"
              >
                Google Flights
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>
        </div>
      </div>

      {/* Footer Strip: Data Source + Last Fetched + Expand toggle */}
      <div className="px-5 py-2 bg-[#F4F7FC] border-t border-[#E1E8F5] flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2 text-slate-600">
          <span
            className={`px-2 py-0.5 rounded-full border font-semibold ${
              isLive
                ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
                : 'bg-[#FFF7F1] border-[#FF8A3D]/35 text-[#C25712]'
            }`}
          >
            {isLive ? 'Google Flights' : `${offer.source} · Sample`}
          </span>
          <span className="hidden sm:inline text-slate-400">·</span>
          <span className="hidden sm:inline text-slate-500">
            {offer.booking_window_days}d advance booking
          </span>
          {fetchedLabel && (
            <>
              <span className="hidden sm:inline text-slate-400">·</span>
              <span className="inline-flex items-center gap-1 text-slate-500">
                <Clock className="w-3 h-3" />
                Fetched {fetchedLabel}
              </span>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={handleToggleDeals}
          className="inline-flex items-center gap-0.5 font-bold text-[#2563EB] hover:text-[#1D4ED8]"
        >
          {isLive && offer.booking_token ? 'Booking Providers & Details' : 'Flight Details'}
          {expanded ? (
            <ChevronDown className="w-3.5 h-3.5" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5" />
          )}
        </button>
      </div>

      {/* Expandable Details + Provider Comparison & Real Booking Links */}
      {expanded && (
        <div className="border-t border-[#E1E8F5] bg-[#EFF6FF]/40 divide-y divide-[#E1E8F5]">
          {/* Basic Itinerary Details */}
          <div className="px-5 py-3.5 grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
            <div>
              <p className="text-slate-500 font-medium">Flight</p>
              <p className="font-bold text-[#101B3D] mt-0.5">
                {offer.airline} · {offer.flight_number}
              </p>
            </div>
            <div>
              <p className="text-slate-500 font-medium">Data Source</p>
              <p className="font-bold text-[#101B3D] mt-0.5">
                {isLive ? 'Google Flights' : `${offer.source} (Sample Data)`}
              </p>
            </div>
            <div>
              <p className="text-slate-500 font-medium">Total Fare</p>
              <p className="font-bold text-[#101B3D] mt-0.5 tabular-nums">
                ₹{offer.price.toLocaleString('en-IN', { maximumFractionDigits: 0 })} ({offer.currency})
                <span className="block text-[10px] font-normal text-slate-500">
                  Tax breakdown not provided by source
                </span>
              </p>
            </div>
            <div>
              <p className="text-slate-500 font-medium">Class &amp; Stops</p>
              <p className="font-bold text-emerald-700 mt-0.5">
                Economy · {stopsText}
              </p>
            </div>
          </div>

          {/* Live Multi-Provider Booking Options (from SerpApi booking_token) */}
          {isLive && (
            <div className="px-5 py-4 space-y-3 bg-white/90">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                  Compare Booking Providers (Google Flights)
                </p>
                {bookingData && (
                  <span className="text-[11px] text-slate-500">
                    {bookingData.total_options} provider{bookingData.total_options === 1 ? '' : 's'} available
                  </span>
                )}
              </div>

              {bookingLoading ? (
                <div className="flex items-center gap-2 text-xs text-slate-600 py-3">
                  <Loader2 className="w-4 h-4 text-[#2563EB] animate-spin" />
                  Loading available booking partners from Google Flights...
                </div>
              ) : bookingError ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#FFF7F1] border border-[#FF8A3D]/35 px-3.5 py-2.5 text-xs text-[#7C3508]">
                  <span className="inline-flex items-center gap-1.5">
                    <AlertCircle className="w-4 h-4 text-[#FF8A3D] flex-shrink-0" />
                    {bookingError}
                  </span>
                  {googleFlightsUrl && (
                    <a
                      href={googleFlightsUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-bold text-[#2563EB] hover:underline whitespace-nowrap"
                    >
                      Open on Google Flights
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
              ) : bookingData && bookingData.options.length > 0 ? (
                <>
                  <div className="divide-y divide-slate-100 rounded-xl border border-[#E1E8F5] bg-white overflow-hidden">
                    {bookingData.options.map((opt, idx) => (
                      <div
                        key={`${opt.provider}-${opt.price}-${idx}`}
                        className={`px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 ${
                          opt.is_cheapest ? 'bg-[#FFF7F1]' : ''
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-sm font-bold text-[#101B3D]">
                              {opt.provider}
                            </span>
                            {opt.is_airline && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#EFF6FF] text-[#2563EB] border border-[#2563EB]/25">
                                Official Airline
                              </span>
                            )}
                            {opt.is_cheapest && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#FF8A3D] text-white border border-[#FF8A3D]">
                                Cheapest
                              </span>
                            )}
                            {opt.option_title && (
                              <span className="text-[11px] text-slate-500">
                                · {opt.option_title}
                              </span>
                            )}
                          </div>
                          {opt.baggage_prices.length > 0 && (
                            <p className="text-[11px] text-slate-500 mt-0.5">
                              {opt.baggage_prices.join(' · ')}
                            </p>
                          )}
                        </div>

                        <div className="flex items-center gap-3 flex-shrink-0">
                          <div className="text-right tabular-nums">
                            <p className={`text-sm font-extrabold ${opt.is_cheapest ? 'text-[#E0671B]' : 'text-[#101B3D]'}`}>
                              ₹{opt.price.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                            </p>
                            {opt.price_diff_from_cheapest > 0 && (
                              <p className="text-[10px] font-semibold text-slate-500">
                                +₹{Math.round(opt.price_diff_from_cheapest).toLocaleString('en-IN')} vs cheapest
                              </p>
                            )}
                          </div>
                          <BookNowControl option={opt} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <p className="text-[10px] text-slate-500">
                    Booking options and prices are shown via Google Flights. Prices may update on the airline or travel partner checkout page.
                  </p>
                </>
              ) : directOfferBookingUrl ? (
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-sm font-bold text-[#101B3D]">{offer.airline}</span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#EFF6FF] text-[#2563EB] border border-[#2563EB]/25">
                      Official Airline
                    </span>
                  </div>
                  <a
                    href={directOfferBookingUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold text-xs py-1.5 px-3.5 shadow-sm transition-colors whitespace-nowrap"
                    title={`Open official ${offer.airline} booking page in a new tab`}
                  >
                    Book on {offer.airline}
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                  <span>
                    Official booking link unavailable for this flight.
                  </span>
                  {googleFlightsUrl && (
                    <a
                      href={googleFlightsUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-bold text-[#2563EB] hover:underline"
                    >
                      Open on Google Flights
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Grouped Sample Multi-Provider Comparison (never invents booking URLs) */}
          {!isLive && (
            <div className="px-5 py-4 space-y-2.5 bg-white/90">
              <p className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                Provider Price Comparison ({group.providerCount} sample source{group.providerCount === 1 ? '' : 's'})
              </p>
              <div className="divide-y divide-slate-100 rounded-xl border border-[#E1E8F5] bg-white overflow-hidden">
                {group.offers.map((item, idx) => {
                  const diff = Math.round(item.price - group.cheapestPrice)
                  const isCheapestProvider = idx === 0 || item.price === group.cheapestPrice
                  return (
                    <div
                      key={`${item.source}-${item.price}-${idx}`}
                      className={`px-3.5 py-2 flex flex-wrap items-center justify-between gap-3 ${
                        isCheapestProvider ? 'bg-[#FFF7F1]' : ''
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-[#101B3D]">{item.source}</span>
                        {isCheapestProvider && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#FF8A3D] text-white border border-[#FF8A3D]">
                            Cheapest
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-3">
                        <div className="text-right tabular-nums">
                          <p className={`text-sm font-extrabold ${isCheapestProvider ? 'text-[#E0671B]' : 'text-[#101B3D]'}`}>
                            ₹{item.price.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                          </p>
                          {diff > 0 && (
                            <p className="text-[10px] font-semibold text-slate-500">
                              +₹{diff.toLocaleString('en-IN')} vs cheapest
                            </p>
                          )}
                        </div>
                        {item.booking_url?.startsWith('https://') ? (
                          <a
                            href={item.booking_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold text-xs py-1.5 px-3 transition-colors"
                          >
                            Book on {item.source}
                            <ExternalLink className="w-3 h-3" />
                          </a>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic whitespace-nowrap">
                            Official booking link unavailable
                          </span>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
              <p className="text-[10px] text-slate-500">
                Sample prices are illustrative and do not include live booking links.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
