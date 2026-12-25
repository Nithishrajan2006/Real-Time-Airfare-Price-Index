import { Moon, RotateCcw, Sparkles, Sun, Sunrise, Sunset } from 'lucide-react'
import { AIRPORT_CITY, type EnrichedFlightOffer } from '../utils/flightSchedule'

type TimeBucket = EnrichedFlightOffer['depBucket']

export interface FilterState {
  nonStopOnly: boolean
  airlines: string[]
  sources: string[]
  depBuckets: TimeBucket[]
  arrBuckets: TimeBucket[]
  maxPrice: number | null
}

interface Props {
  origin: string
  originCity?: string
  destination: string
  destCity?: string
  allOffers: EnrichedFlightOffer[]
  filters: FilterState
  smartText: string
  smartSummary: string | null
  availableAirlines: string[]
  availableSources: string[]
  priceMin: number
  priceMax: number
  onSmartTextChange: (val: string) => void
  onApplySmartFilter: () => void
  onChange: (next: FilterState) => void
  onReset: () => void
}

const TIME_SLOTS: Array<{ id: TimeBucket; label: string; Icon: typeof Sun }> = [
  { id: 'early',     label: 'Before 6AM',   Icon: Sunrise },
  { id: 'morning',   label: '6AM - 12PM',   Icon: Sun },
  { id: 'afternoon', label: '12PM - 6PM',   Icon: Sunset },
  { id: 'evening',   label: 'After 6PM',    Icon: Moon },
]

function cheapestByBucket(
  offers: EnrichedFlightOffer[],
  field: 'depBucket' | 'arrBucket'
): Record<TimeBucket, number | null> {
  const result: Record<TimeBucket, number | null> = {
    early: null,
    morning: null,
    afternoon: null,
    evening: null,
  }
  for (const o of offers) {
    const b = o[field]
    if (result[b] === null || o.price < result[b]!) {
      result[b] = o.price
    }
  }
  return result
}

export default function FlightFiltersSidebar({
  origin,
  originCity: originCityProp,
  destination,
  destCity: destCityProp,
  allOffers,
  filters,
  smartText,
  smartSummary,
  availableAirlines,
  availableSources,
  priceMin,
  priceMax,
  onSmartTextChange,
  onApplySmartFilter,
  onChange,
  onReset,
}: Props) {
  function toggleItem<T extends string>(arr: T[], item: T): T[] {
    return arr.includes(item) ? arr.filter(x => x !== item) : [...arr, item]
  }

  const sliderMax = Math.max(priceMax, priceMin + 500)
  const currentMax = filters.maxPrice ?? sliderMax

  const depMinPrices = cheapestByBucket(allOffers, 'depBucket')
  const arrMinPrices = cheapestByBucket(allOffers, 'arrBucket')

  const hasActive =
    filters.nonStopOnly ||
    filters.airlines.length > 0 ||
    filters.sources.length > 0 ||
    filters.depBuckets.length > 0 ||
    filters.arrBuckets.length > 0 ||
    (filters.maxPrice !== null && filters.maxPrice < sliderMax) ||
    Boolean(smartSummary)

  const originCity = originCityProp || AIRPORT_CITY[origin] || origin
  const destCity = destCityProp || AIRPORT_CITY[destination] || destination

  return (
    <aside className="w-full lg:w-[276px] flex-shrink-0">
      <div className="bg-white rounded-2xl border border-[#E1E8F5] shadow-sm p-5 space-y-5 lg:sticky lg:top-[84px] lg:max-h-[calc(100vh-100px)] lg:overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between">
          <h2 className="text-base font-extrabold text-[#101B3D]">Filters</h2>
          {hasActive && (
            <button
              onClick={onReset}
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#2563EB] hover:text-[#1D4ED8]"
            >
              <RotateCcw className="w-3 h-3" />
              Reset All
            </button>
          )}
        </div>

        {/* Smart Filters Box */}
        <div className="rounded-xl border border-[#2563EB]/25 bg-[#F4F7FC] p-3.5">
          <div className="flex items-center gap-2 mb-2">
            <div className="w-6 h-6 rounded-md bg-[#101B3D] flex items-center justify-center">
              <Sparkles className="w-3.5 h-3.5 text-[#22D3EE]" />
            </div>
            <span className="text-sm font-bold text-[#101B3D]">Smart Filters</span>
          </div>
          <textarea
            value={smartText}
            onChange={e => onSmartTextChange(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                onApplySmartFilter()
              }
            }}
            rows={2}
            placeholder="Try: non-stop IndiGo under ₹6000"
            className="w-full resize-none rounded-lg border border-[#E1E8F5] bg-white px-2.5 py-2 text-xs text-[#101B3D] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
          />
          <button
            type="button"
            onClick={onApplySmartFilter}
            className="mt-2 w-full rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-semibold text-xs py-2 shadow-sm transition-colors"
          >
            Filter Flights
          </button>
          {smartSummary && (
            <p className="mt-2 text-[11px] font-semibold text-[#2563EB] bg-[#EFF6FF] rounded px-2 py-1">
              Active: {smartSummary}
            </p>
          )}
        </div>

        {/* Recommended Filters */}
        <div className="space-y-2.5 pt-1 border-t border-[#E1E8F5]">
          <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
            Recommended Filters
          </h3>
          <label className="flex items-center justify-between cursor-pointer py-0.5 text-sm text-slate-700 hover:text-[#101B3D]">
            <span>Non-Stop</span>
            <input
              type="checkbox"
              checked={filters.nonStopOnly}
              onChange={e => onChange({ ...filters, nonStopOnly: e.target.checked })}
              className="w-4 h-4 accent-[#2563EB] rounded cursor-pointer"
            />
          </label>
          {availableAirlines.slice(0, 2).map(airline => (
            <label
              key={`rec-${airline}`}
              className="flex items-center justify-between cursor-pointer py-0.5 text-sm text-slate-700 hover:text-[#101B3D]"
            >
              <span>{airline}</span>
              <input
                type="checkbox"
                checked={filters.airlines.includes(airline)}
                onChange={() =>
                  onChange({ ...filters, airlines: toggleItem(filters.airlines, airline) })
                }
                className="w-4 h-4 accent-[#2563EB] rounded cursor-pointer"
              />
            </label>
          ))}
        </div>

        {/* Price Slider */}
        {priceMax > priceMin && (
          <div className="space-y-2 pt-3 border-t border-[#E1E8F5]">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                One-Way Price
              </h3>
              <span className="text-xs font-bold text-[#2563EB]">
                Up to ₹{Math.round(currentMax).toLocaleString('en-IN')}
              </span>
            </div>
            <input
              type="range"
              min={Math.floor(priceMin)}
              max={Math.ceil(sliderMax)}
              step={50}
              value={Math.min(currentMax, sliderMax)}
              onChange={e => onChange({ ...filters, maxPrice: Number(e.target.value) })}
              className="w-full accent-[#2563EB] cursor-pointer"
            />
            <div className="flex justify-between text-[11px] text-slate-500 font-medium">
              <span>₹{Math.floor(priceMin).toLocaleString('en-IN')}</span>
              <span>₹{Math.ceil(sliderMax).toLocaleString('en-IN')}</span>
            </div>
          </div>
        )}

        {/* Departure from {Origin City} — 2x2 icon cards with lowest fare */}
        <div className="space-y-2.5 pt-3 border-t border-[#E1E8F5]">
          <h3 className="text-sm font-bold text-[#101B3D]">
            Departure from {originCity}
          </h3>
          <div className="grid grid-cols-2 gap-2.5">
            {TIME_SLOTS.map(({ id, label, Icon }) => {
              const minFare = depMinPrices[id]
              const disabled = minFare === null && !filters.depBuckets.includes(id)
              const active = filters.depBuckets.includes(id)
              return (
                <button
                  key={`dep-${id}`}
                  type="button"
                  disabled={disabled}
                  onClick={() =>
                    onChange({
                      ...filters,
                      depBuckets: toggleItem(filters.depBuckets, id),
                    })
                  }
                  className={`flex flex-col items-center justify-center rounded-xl border px-2 py-3 text-center transition-all ${
                    active
                      ? 'bg-[#EFF6FF] border-[#2563EB] text-[#2563EB] shadow-sm'
                      : disabled
                      ? 'bg-[#F4F7FC] border-[#E1E8F5]/70 text-slate-300 cursor-not-allowed'
                      : 'bg-white border-[#E1E8F5] text-[#101B3D] hover:border-[#2563EB] hover:bg-[#EFF6FF]/60 cursor-pointer'
                  }`}
                >
                  <Icon
                    className={`w-5 h-5 mb-1.5 ${
                      active ? 'text-[#2563EB]' : disabled ? 'text-slate-300' : 'text-slate-600'
                    }`}
                  />
                  <span className="text-xs font-semibold leading-tight">{label}</span>
                  <span
                    className={`text-xs mt-1 tabular-nums ${
                      active
                        ? 'font-bold text-[#2563EB]'
                        : disabled
                        ? 'text-slate-300'
                        : 'font-medium text-slate-500'
                    }`}
                  >
                    {minFare !== null
                      ? `₹${Math.round(minFare).toLocaleString('en-IN')}`
                      : '--'}
                  </span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Arrival at {Destination City} — 2x2 icon cards with lowest fare */}
        <div className="space-y-2.5 pt-3 border-t border-[#E1E8F5]">
          <h3 className="text-sm font-bold text-[#101B3D]">
            Arrival at {destCity}
          </h3>
          <div className="grid grid-cols-2 gap-2.5">
            {TIME_SLOTS.map(({ id, label, Icon }) => {
              const minFare = arrMinPrices[id]
              const disabled = minFare === null && !filters.arrBuckets.includes(id)
              const active = filters.arrBuckets.includes(id)
              return (
                <button
                  key={`arr-${id}`}
                  type="button"
                  disabled={disabled}
                  onClick={() =>
                    onChange({
                      ...filters,
                      arrBuckets: toggleItem(filters.arrBuckets, id),
                    })
                  }
                  className={`flex flex-col items-center justify-center rounded-xl border px-2 py-3 text-center transition-all ${
                    active
                      ? 'bg-[#EFF6FF] border-[#2563EB] text-[#2563EB] shadow-sm'
                      : disabled
                      ? 'bg-[#F4F7FC] border-[#E1E8F5]/70 text-slate-300 cursor-not-allowed'
                      : 'bg-white border-[#E1E8F5] text-[#101B3D] hover:border-[#2563EB] hover:bg-[#EFF6FF]/60 cursor-pointer'
                  }`}
                >
                  <Icon
                    className={`w-5 h-5 mb-1.5 ${
                      active ? 'text-[#2563EB]' : disabled ? 'text-slate-300' : 'text-slate-600'
                    }`}
                  />
                  <span className="text-xs font-semibold leading-tight">{label}</span>
                  <span
                    className={`text-xs mt-1 tabular-nums ${
                      active
                        ? 'font-bold text-[#2563EB]'
                        : disabled
                        ? 'text-slate-300'
                        : 'font-medium text-slate-500'
                    }`}
                  >
                    {minFare !== null
                      ? `₹${Math.round(minFare).toLocaleString('en-IN')}`
                      : '--'}
                  </span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Airlines */}
        <div className="space-y-2 pt-3 border-t border-[#E1E8F5]">
          <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
            Airlines
          </h3>
          {availableAirlines.map(airline => (
            <label
              key={airline}
              className="flex items-center justify-between cursor-pointer py-0.5 text-sm text-slate-700 hover:text-[#101B3D]"
            >
              <span>{airline}</span>
              <input
                type="checkbox"
                checked={filters.airlines.includes(airline)}
                onChange={() =>
                  onChange({ ...filters, airlines: toggleItem(filters.airlines, airline) })
                }
                className="w-4 h-4 accent-[#2563EB] rounded cursor-pointer"
              />
            </label>
          ))}
        </div>

        {/* Booking Sources */}
        <div className="space-y-2 pt-3 border-t border-[#E1E8F5]">
          <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
            Sources
          </h3>
          {availableSources.map(source => (
            <label
              key={source}
              className="flex items-center justify-between cursor-pointer py-0.5 text-sm text-slate-700 hover:text-[#101B3D]"
            >
              <span>{source}</span>
              <input
                type="checkbox"
                checked={filters.sources.includes(source)}
                onChange={() =>
                  onChange({ ...filters, sources: toggleItem(filters.sources, source) })
                }
                className="w-4 h-4 accent-[#2563EB] rounded cursor-pointer"
              />
            </label>
          ))}
        </div>
      </div>
    </aside>
  )
}
