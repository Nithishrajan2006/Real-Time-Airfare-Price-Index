import type { FlightOffer } from '../types/api'

export const AIRPORTS = ['DEL', 'BOM', 'BLR', 'MAA', 'CJB', 'HYD'] as const

export const AIRPORT_CITY: Record<string, string> = {
  DEL: 'New Delhi',
  BOM: 'Mumbai',
  BLR: 'Bengaluru',
  MAA: 'Chennai',
  CJB: 'Coimbatore',
  HYD: 'Hyderabad',
}

export const AIRPORT_LABELS: Record<string, string> = {
  DEL: 'DEL - New Delhi',
  BOM: 'BOM - Mumbai',
  BLR: 'BLR - Bengaluru',
  MAA: 'MAA - Chennai',
  CJB: 'CJB - Coimbatore',
  HYD: 'HYD - Hyderabad',
}

// Approximate domestic non-stop flight duration in minutes per city pair
const ROUTE_DURATION_MIN: Record<string, number> = {
  'DEL-BOM': 135,
  'DEL-BLR': 165,
  'BOM-BLR': 105,
  'MAA-DEL': 170,
  'CJB-MAA': 60,
  'BLR-HYD': 75,
  'DEL-HYD': 140,
  'DEL-CJB': 185,
  'BOM-MAA': 115,
  'BOM-HYD': 90,
  'BOM-CJB': 115,
  'BLR-MAA': 60,
  'BLR-CJB': 55,
  'MAA-HYD': 75,
  'CJB-HYD': 90,
}

export function getRouteDurationMinutes(origin: string, destination: string): number {
  const k1 = `${origin}-${destination}`
  const k2 = `${destination}-${origin}`
  return ROUTE_DURATION_MIN[k1] ?? ROUTE_DURATION_MIN[k2] ?? 100
}

export function formatDuration(mins: number): string {
  const h = Math.floor(mins / 60)
  const m = mins % 60
  if (m === 0) return `${h}h`
  return `${h}h ${m}m`
}

function hashString(str: string): number {
  let h = 0
  for (let i = 0; i < str.length; i++) {
    h = (Math.imul(31, h) + str.charCodeAt(i)) | 0
  }
  return Math.abs(h)
}

export interface EnrichedFlightOffer extends FlightOffer {
  id: string
  depMinutes: number       // minutes since midnight (0..1439)
  arrMinutes: number
  durationMinutes: number
  depTimeStr: string       // "07:30"
  arrTimeStr: string       // "09:00"
  durationStr: string      // "1h 30m"
  depBucket: 'early' | 'morning' | 'afternoon' | 'evening'
  arrBucket: 'early' | 'morning' | 'afternoon' | 'evening'
  isEstimatedSchedule?: boolean
  badge?: 'Cheapest' | 'Fastest' | '2nd Fastest' | 'Best Value'
}

function fmtTime(totalMins: number): string {
  const m = ((totalMins % 1440) + 1440) % 1440
  const hh = String(Math.floor(m / 60)).padStart(2, '0')
  const mm = String(m % 60).padStart(2, '0')
  return `${hh}:${mm}`
}

function getBucket(totalMins: number): EnrichedFlightOffer['depBucket'] {
  const h = (((totalMins % 1440) + 1440) % 1440) / 60
  if (h < 6) return 'early'
  if (h < 12) return 'morning'
  if (h < 18) return 'afternoon'
  return 'evening'
}

// Airline visual styling — Modern Aviation Pro crisp brand badges
export const AIRLINE_STYLE: Record<string, { code: string; bg: string; text: string }> = {
  IndiGo:      { code: '6E', bg: 'bg-[#2563EB]', text: 'text-white' },
  'Air India': { code: 'AI', bg: 'bg-red-600',    text: 'text-white' },
  SpiceJet:    { code: 'SG', bg: 'bg-[#FF8A3D]',  text: 'text-white' },
  'Akasa Air': { code: 'QP', bg: 'bg-[#101B3D]',  text: 'text-white' },
}

function parseHHMM(hhmm: string | null | undefined): number | null {
  if (!hhmm || !/^\d{2}:\d{2}$/.test(hhmm)) return null
  const [hh, mm] = hhmm.split(':').map(Number)
  return hh * 60 + mm
}

export function enrichOffers(offers: FlightOffer[], isLive: boolean = false): EnrichedFlightOffer[] {
  if (!offers.length) return []

  const enriched: EnrichedFlightOffer[] = offers.map((o, idx) => {
    const h = hashString(`${o.flight_number}-${o.origin}-${o.destination}-${o.source}-${idx}`)
    const baseDur = getRouteDurationMinutes(o.origin, o.destination)
    // Prefer REAL schedule fields from live APIs whenever present.
    // Never fabricate departure/arrival times or durations for live offers.
    const realDep = parseHHMM(o.departure_time)
    const realArr = parseHHMM(o.arrival_time)
    const hasRealDur = Boolean(o.duration_minutes && o.duration_minutes > 0)
    const durJitter = ((h % 5) - 2) * 5
    const durationMinutes = hasRealDur
      ? (o.duration_minutes as number)
      : isLive
      ? 0
      : Math.max(45, baseDur + durJitter)
    const slotCount = 34
    const slot = h % slotCount
    const depMinutes = realDep !== null ? realDep : isLive ? 0 : 315 + slot * 30 + ((h % 3) * 5)
    const arrMinutes = realArr !== null ? realArr : isLive ? 0 : depMinutes + durationMinutes
    const isEstimated = !isLive && (realDep === null || realArr === null || !hasRealDur)

    return {
      ...o,
      id: `${o.flight_number}-${o.source}-${idx}`,
      depMinutes,
      arrMinutes,
      durationMinutes,
      depTimeStr: o.departure_time || (isLive ? '—' : fmtTime(depMinutes)),
      arrTimeStr: o.arrival_time || (isLive ? '—' : fmtTime(arrMinutes)),
      durationStr: hasRealDur
        ? formatDuration(o.duration_minutes as number)
        : isLive
        ? '—'
        : `~${formatDuration(durationMinutes)}`,
      depBucket: getBucket(depMinutes),
      arrBucket: getBucket(arrMinutes),
      isEstimatedSchedule: isEstimated,
    }
  })

  // Tag Cheapest, Fastest, 2nd Fastest
  const cheapestId = enriched.reduce((best, cur) => (cur.price < best.price ? cur : best), enriched[0]).id
  const withDur = enriched.filter(e => e.durationMinutes > 0)
  const bySpeed = [...withDur].sort((a, b) => a.durationMinutes - b.durationMinutes || a.price - b.price)
  const fastestId = bySpeed[0]?.id
  const secondFastestId = bySpeed[1]?.id

  return enriched.map(e => {
    let badge: EnrichedFlightOffer['badge']
    if (e.id === cheapestId) badge = 'Cheapest'
    else if (e.id === fastestId) badge = 'Fastest'
    else if (e.id === secondFastestId && bySpeed.length > 3) badge = '2nd Fastest'
    return { ...e, badge }
  })
}

export interface FlightGroup {
  key: string
  primary: EnrichedFlightOffer
  offers: EnrichedFlightOffer[]
  cheapestPrice: number
  providerCount: number
}

/**
 * Group strictly equivalent flight offers (same flight_number, departure_date,
 * origin, and destination) so multiple providers listing the same flight are
 * compared side-by-side without ever mixing different flights.
 */
export function groupEquivalentOffers(offers: EnrichedFlightOffer[]): FlightGroup[] {
  const map = new Map<string, EnrichedFlightOffer[]>()
  for (const o of offers) {
    const key = `${o.flight_number}|${o.departure_date}|${o.origin}|${o.destination}`
    const list = map.get(key)
    if (list) list.push(o)
    else map.set(key, [o])
  }
  const groups: FlightGroup[] = []
  for (const [key, list] of map.entries()) {
    const sorted = [...list].sort((a, b) => a.price - b.price)
    groups.push({
      key,
      primary: sorted[0],
      offers: sorted,
      cheapestPrice: sorted[0].price,
      providerCount: sorted.length,
    })
  }
  return groups
}

export interface ParsedSmartFilter {
  airlines?: string[]
  nonStopOnly?: boolean
  maxPrice?: number
  depBucket?: EnrichedFlightOffer['depBucket']
  sources?: string[]
  summary?: string
}

export function parseSmartFilter(query: string): ParsedSmartFilter {
  const q = query.toLowerCase().trim()
  if (!q) return {}
  const res: ParsedSmartFilter = {}
  const notes: string[] = []

  // Price threshold: "under 6000", "below ₹7,500", "< 5500"
  const priceMatch = q.match(/(?:under|below|less than|<|max|upto|up to)\s*₹?\s*([\d,]+)/i)
  if (priceMatch) {
    const val = Number(priceMatch[1].replace(/,/g, ''))
    if (!Number.isNaN(val) && val > 0) {
      res.maxPrice = val
      notes.push(`≤ ₹${val.toLocaleString('en-IN')}`)
    }
  }

  // Non-stop
  if (/non[\s-]?stop|direct|no\s+stops?/.test(q)) {
    res.nonStopOnly = true
    notes.push('Non-stop')
  }

  // Airlines
  const airlines: string[] = []
  if (/indigo/.test(q)) airlines.push('IndiGo')
  if (/air\s*india/.test(q)) airlines.push('Air India')
  if (/spice\s*jet/.test(q)) airlines.push('SpiceJet')
  if (/akasa/.test(q)) airlines.push('Akasa Air')
  if (airlines.length) {
    res.airlines = airlines
    notes.push(airlines.join(', '))
  }

  // Sources
  const sources: string[] = []
  if (/ixigo/.test(q)) sources.push('Ixigo')
  if (/makemytrip|mmt/.test(q)) sources.push('MakeMyTrip')
  if (/cleartrip/.test(q)) sources.push('Cleartrip')
  if (sources.length) {
    res.sources = sources
    notes.push(sources.join(', '))
  }

  // Time of day
  if (/early|before\s*6/.test(q)) {
    res.depBucket = 'early'
    notes.push('Before 6 AM')
  } else if (/morning/.test(q)) {
    res.depBucket = 'morning'
    notes.push('Morning')
  } else if (/afternoon/.test(q)) {
    res.depBucket = 'afternoon'
    notes.push('Afternoon')
  } else if (/evening|night/.test(q)) {
    res.depBucket = 'evening'
    notes.push('Evening')
  }

  if (notes.length) res.summary = notes.join(' · ')
  return res
}

export function addDaysISO(isoDate: string, delta: number): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d + delta))
  return dt.toISOString().split('T')[0]
}

export function formatShortDay(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d))
  return dt.toLocaleDateString('en-IN', {
    weekday: 'short',
    day: '2-digit',
    month: 'short',
    timeZone: 'UTC',
  })
}
