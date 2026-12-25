import { FormEvent, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeftRight, Loader2, Search } from 'lucide-react'
import AirportPicker from '../components/AirportPicker'
import FlightResultsView from '../components/FlightResultsView'
import type {
  AirportInfo,
  AnalyticsSummaryResponse,
  FlightSearchResponse,
} from '../types/api'

interface Props {
  airports: AirportInfo[]
  summary: AnalyticsSummaryResponse | null
  defaultOrigin: string
  defaultDestination: string
  defaultDate: string
  searchResult: FlightSearchResponse | null
  searchError: string | null
  searchLoading: boolean
  onSearch: (origin: string, destination: string, depDate: string, liveOnly: boolean, adults: number) => void
}

export default function FlightResultsPage({
  airports,
  summary,
  defaultOrigin,
  defaultDestination,
  defaultDate,
  searchResult,
  searchError,
  searchLoading,
  onSearch,
}: Props) {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const urlFrom = (searchParams.get('from') || defaultOrigin).toUpperCase()
  const urlTo = (searchParams.get('to') || defaultDestination).toUpperCase()
  const urlDate = searchParams.get('date') || defaultDate
  const urlAdults = Math.min(9, Math.max(1, Number(searchParams.get('adults') || '1') || 1))
  const urlLiveOnly = searchParams.get('liveOnly') === '1'

  const [formFrom, setFormFrom] = useState(urlFrom)
  const [formTo, setFormTo] = useState(urlTo)
  const [formDate, setFormDate] = useState(urlDate)
  const [formAdults, setFormAdults] = useState(urlAdults)
  const [formLiveOnly, setFormLiveOnly] = useState(urlLiveOnly)

  useEffect(() => {
    setFormFrom(urlFrom)
    setFormTo(urlTo)
    setFormDate(urlDate)
    setFormAdults(urlAdults)
    setFormLiveOnly(urlLiveOnly)
  }, [urlFrom, urlTo, urlDate, urlAdults, urlLiveOnly])

  // Trigger flight search when URL query params change (avoids duplicate fetches when returning to same cached result)
  useEffect(() => {
    if (urlFrom === urlTo) return
    const matchesCurrent =
      searchResult &&
      searchResult.origin === urlFrom &&
      searchResult.destination === urlTo &&
      searchResult.departure_date === urlDate &&
      ((urlLiveOnly && searchResult.data_mode === 'live') || !urlLiveOnly)
    if (matchesCurrent) return
    onSearch(urlFrom, urlTo, urlDate, urlLiveOnly, urlAdults)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlFrom, urlTo, urlDate, urlAdults, urlLiveOnly])

  function applyParams(from: string, to: string, date: string, adults: number, liveOnly: boolean) {
    const next = new URLSearchParams({
      from,
      to,
      date,
      adults: String(adults),
      ...(liveOnly ? { liveOnly: '1' } : {}),
    })
    setSearchParams(next)
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (formFrom === formTo) return
    if (
      formFrom === urlFrom &&
      formTo === urlTo &&
      formDate === urlDate &&
      formAdults === urlAdults &&
      formLiveOnly === urlLiveOnly
    ) {
      // Explicit user re-search refreshes live fares
      onSearch(formFrom, formTo, formDate, formLiveOnly, formAdults)
      return
    }
    applyParams(formFrom, formTo, formDate, formAdults, formLiveOnly)
  }

  function handleSwap() {
    setFormFrom(formTo)
    setFormTo(formFrom)
  }

  return (
    <div className="space-y-5">
      {/* Compact Modify Search Bar */}
      <form
        onSubmit={handleSubmit}
        className="relative z-20 bg-white rounded-2xl border border-[#E1E8F5] shadow-sm p-3 sm:p-4"
      >
        <div className="grid grid-cols-1 sm:grid-cols-[1.2fr_auto_1.2fr_0.95fr_0.7fr_auto] gap-2 items-stretch">
          <AirportPicker
            label="From"
            value={formFrom}
            airports={airports}
            onChange={setFormFrom}
          />
          <button
            type="button"
            onClick={handleSwap}
            className="self-center mx-auto w-8 h-8 rounded-full bg-white border border-[#E1E8F5] hover:border-[#2563EB] hover:text-[#2563EB] flex items-center justify-center text-slate-500 transition-colors"
            title="Swap origin and destination"
          >
            <ArrowLeftRight className="w-3.5 h-3.5" />
          </button>
          <AirportPicker
            label="To"
            value={formTo}
            airports={airports}
            onChange={setFormTo}
          />
          <label className="flex flex-col justify-center bg-[#F4F7FC] hover:bg-[#EBF1FB] rounded-xl px-3 py-1.5 border border-transparent focus-within:border-[#2563EB] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2563EB]/15 transition-all">
            <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
              Departure
            </span>
            <input
              type="date"
              value={formDate}
              onChange={e => setFormDate(e.target.value)}
              className="bg-transparent text-sm font-bold text-[#101B3D] focus:outline-none w-full"
            />
          </label>
          <label className="flex flex-col justify-center bg-[#F4F7FC] hover:bg-[#EBF1FB] rounded-xl px-3 py-1.5 border border-transparent focus-within:border-[#2563EB] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2563EB]/15 transition-all">
            <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
              Travellers
            </span>
            <select
              value={formAdults}
              onChange={e => setFormAdults(Number(e.target.value))}
              className="bg-transparent text-sm font-bold text-[#101B3D] focus:outline-none w-full"
            >
              {[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => (
                <option key={n} value={n}>
                  {n} {n === 1 ? 'Adult' : 'Adults'}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            disabled={searchLoading}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-60 text-white font-bold text-sm px-5 py-2.5 shadow-sm shadow-[#2563EB]/25 transition-colors whitespace-nowrap"
          >
            {searchLoading ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Search className="w-4 h-4" />
            )}
            Search
          </button>
        </div>

        <div className="mt-2.5 pt-2.5 border-t border-[#E1E8F5] flex flex-wrap items-center justify-between gap-2 text-xs">
          <label className="inline-flex items-center gap-2 font-semibold text-slate-600 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={formLiveOnly}
              onChange={e => {
                setFormLiveOnly(e.target.checked)
                applyParams(urlFrom, urlTo, urlDate, urlAdults, e.target.checked)
              }}
              className="rounded border-slate-300 accent-[#2563EB] focus:ring-[#2563EB]"
            />
            Show live fares only
          </label>
          <span className="text-slate-500">
            Showing {urlAdults} {urlAdults === 1 ? 'adult' : 'adults'} · One-way · Economy
          </span>
        </div>
      </form>

      <FlightResultsView
        origin={urlFrom}
        originCity={airports.find(a => a.code === urlFrom)?.city}
        destination={urlTo}
        destCity={airports.find(a => a.code === urlTo)?.city}
        depDate={urlDate}
        searchResult={searchResult}
        searchError={searchError}
        liveOnly={urlLiveOnly}
        loading={searchLoading}
        summary={summary}
        onSelectDate={d => applyParams(urlFrom, urlTo, d, urlAdults, urlLiveOnly)}
        onDisableLiveOnly={() => applyParams(urlFrom, urlTo, urlDate, urlAdults, false)}
        onOpenAnalytics={() => navigate('/price-analysis')}
      />
    </div>
  )
}
