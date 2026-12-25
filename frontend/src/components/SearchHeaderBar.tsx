import {
  Activity,
  ArrowLeftRight,
  BarChart3,
  ChevronRight,
  Loader2,
  Plane,
  Play,
  RefreshCw,
} from 'lucide-react'
import { formatShortDay } from '../utils/flightSchedule'
import type { AirportInfo, HealthResponse } from '../types/api'
import AirportPicker from './AirportPicker'

export type ActiveTab = 'flights' | 'analytics'

interface Props {
  origin: string
  destination: string
  airports: AirportInfo[]
  depDate: string
  loading: boolean
  activeTab: ActiveTab
  liveOnly: boolean
  health: HealthResponse | null
  pipelineRunning: boolean
  onOriginChange: (v: string) => void
  onDestinationChange: (v: string) => void
  onDepDateChange: (v: string) => void
  onSwap: () => void
  onSearch: () => void
  onTabChange: (tab: ActiveTab) => void
  onToggleLiveOnly: () => void
  onRefresh: () => void
  onRunPipeline: () => void
  onQuickRoute: (orig: string, dest: string) => void
}

const QUICK_ROUTES: Array<[string, string]> = [
  ['DEL', 'BOM'],
  ['CJB', 'MAA'],
  ['HYD', 'CJB'],
  ['BLR', 'HYD'],
  ['MAA', 'DEL'],
  ['DEL', 'BLR'],
]

export default function SearchHeaderBar({
  origin,
  destination,
  airports,
  depDate,
  loading,
  activeTab,
  liveOnly,
  health,
  pipelineRunning,
  onOriginChange,
  onDestinationChange,
  onDepDateChange,
  onSwap,
  onSearch,
  onTabChange,
  onToggleLiveOnly,
  onRefresh,
  onRunPipeline,
  onQuickRoute,
}: Props) {
  return (
    <header className="sticky top-0 z-30 bg-white border-b border-slate-200 shadow-sm">
      <div className="max-w-7xl mx-auto px-4 sm:px-6">
        {/* ── Row 1: ixigo-style horizontal search bar ───────────────────── */}
        <div className="py-3 flex flex-col lg:flex-row items-stretch lg:items-center gap-2.5">
          {/* Compact Brand Mark */}
          <div className="flex items-center justify-between lg:justify-start gap-2.5 lg:pr-2 flex-shrink-0">
            <button
              onClick={() => onTabChange('flights')}
              className="flex items-center gap-2 text-left"
              title="India Airfare Price Index"
            >
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-orange-500 to-orange-600 flex items-center justify-center shadow-sm">
                <Activity className="w-5 h-5 text-white" />
              </div>
              <div className="leading-tight hidden xl:block">
                <span className="block text-sm font-extrabold text-slate-900 tracking-tight">
                  Airfare Index
                </span>
                <span className="block text-[10px] font-semibold text-orange-600 uppercase tracking-wider">
                  India · RAPI
                </span>
              </div>
            </button>

            {/* Mobile right actions */}
            <div className="flex lg:hidden items-center gap-2">
              {health && (
                <span
                  title={
                    health.data_mode === 'live'
                      ? `Live search API configured (${health.data_provider ?? 'SerpApi'}). Database holds ${health.record_counts.fare_observations.toLocaleString()} stored historical/sample observations.`
                      : `Sample / historical database (${health.record_counts.fare_observations.toLocaleString()} observations)`
                  }
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
                    health.data_mode === 'live'
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-300'
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      health.data_mode === 'live' ? 'bg-emerald-500' : 'bg-amber-500'
                    }`}
                  />
                  {health.data_mode === 'live'
                    ? 'Live API'
                    : `Sample · ${health.record_counts.fare_observations.toLocaleString()}`}
                </span>
              )}
              <button
                onClick={onRunPipeline}
                disabled={pipelineRunning}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-orange-600 text-white text-xs font-semibold"
              >
                {pipelineRunning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                Run
              </button>
            </div>
          </div>

          {/* Joined Search Fields */}
          <div className="flex-1 grid grid-cols-1 sm:grid-cols-[1.1fr_auto_1.1fr_0.95fr_0.75fr_0.95fr_auto] items-stretch gap-1.5">
            {/* From (Searchable across ALL verified Indian airports) */}
            <AirportPicker
              label="From"
              value={origin}
              airports={airports}
              onChange={onOriginChange}
            />

            {/* Swap button */}
            <div className="hidden sm:flex items-center justify-center -mx-3 z-10">
              <button
                type="button"
                onClick={onSwap}
                title="Swap origin and destination"
                className="w-8 h-8 rounded-full bg-white border border-slate-300 shadow-sm flex items-center justify-center text-slate-600 hover:text-orange-600 hover:border-orange-400 transition-colors"
              >
                <ArrowLeftRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {/* To (Searchable across ALL verified Indian airports) */}
            <AirportPicker
              label="To"
              value={destination}
              airports={airports}
              onChange={onDestinationChange}
              paddingClass="px-3 sm:pl-5"
            />

            {/* Departure */}
            <label className="flex flex-col justify-center bg-[#f4f5f7] hover:bg-slate-100 rounded-lg px-3 py-1.5 border border-transparent focus-within:border-orange-400 focus-within:bg-white transition-colors cursor-pointer">
              <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
                Departure
              </span>
              <div className="relative flex items-center">
                <input
                  type="date"
                  value={depDate}
                  onChange={e => onDepDateChange(e.target.value)}
                  className="bg-transparent text-sm font-bold text-slate-900 focus:outline-none w-full cursor-pointer"
                  aria-label={formatShortDay(depDate)}
                />
              </div>
            </label>

            {/* Return (placeholder like ixigo) */}
            <div className="hidden md:flex flex-col justify-center bg-[#f4f5f7] rounded-lg px-3 py-1.5 text-slate-400">
              <span className="text-[10px] font-semibold uppercase tracking-wider">Return</span>
              <span className="text-xs font-medium">One-way</span>
            </div>

            {/* Travellers & Class */}
            <div className="hidden md:flex flex-col justify-center bg-[#f4f5f7] rounded-lg px-3 py-1.5">
              <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
                Travellers & Class
              </span>
              <span className="text-sm font-bold text-slate-900 truncate">
                1 Traveller, Economy
              </span>
            </div>

            {/* Search Button */}
            <button
              type="button"
              onClick={onSearch}
              disabled={loading}
              className="flex items-center justify-center gap-1.5 bg-orange-500 hover:bg-orange-600 disabled:opacity-60 disabled:cursor-not-allowed text-white font-bold text-base px-6 py-3 rounded-lg shadow-sm transition-colors whitespace-nowrap"
            >
              {loading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  <span>Search</span>
                  <ChevronRight className="w-4 h-4" />
                </>
              )}
            </button>
          </div>
        </div>

        {/* ── Row 2: Quick route chips + View switcher + Live controls ──── */}
        <div className="py-2.5 border-t border-slate-100 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {/* Page Tabs */}
            <div className="inline-flex rounded-lg bg-[#f4f5f7] p-0.5 border border-slate-200">
              <button
                onClick={() => onTabChange('flights')}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-bold transition-colors ${
                  activeTab === 'flights'
                    ? 'bg-white text-orange-600 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Plane className="w-3.5 h-3.5" />
                Flight Results
              </button>
              <button
                onClick={() => onTabChange('analytics')}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-bold transition-colors ${
                  activeTab === 'analytics'
                    ? 'bg-white text-orange-600 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <BarChart3 className="w-3.5 h-3.5" />
                Price Index & Analytics
              </button>
            </div>

            <button
              type="button"
              onClick={onToggleLiveOnly}
              title="Toggle strict live-only mode (shows unavailable notice if no live provider is active)"
              className={`px-2.5 py-1 rounded-full text-[11px] font-bold border transition-colors whitespace-nowrap ${
                liveOnly
                  ? 'bg-emerald-600 border-emerald-600 text-white'
                  : 'bg-white border-slate-300 text-slate-600 hover:border-emerald-400 hover:text-emerald-700'
              }`}
            >
              {liveOnly ? 'Live Only: ON' : 'Live Only'}
            </button>

            <span className="hidden sm:inline text-slate-300">|</span>

            <span className="hidden sm:inline text-xs font-semibold text-slate-500">
              {airports.length ? `${airports.length} Airports:` : 'Routes:'}
            </span>
            <div className="flex flex-wrap items-center gap-1">
              {QUICK_ROUTES.map(([o, d]) => {
                const isActive = origin === o && destination === d
                return (
                  <button
                    key={`${o}-${d}`}
                    onClick={() => onQuickRoute(o, d)}
                    className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border transition-colors ${
                      isActive
                        ? 'bg-orange-50 border-orange-400 text-orange-700'
                        : 'bg-white border-slate-300 text-slate-600 hover:border-orange-300 hover:text-orange-600'
                    }`}
                  >
                    {o}→{d}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Desktop status & pipeline trigger */}
          <div className="hidden lg:flex items-center gap-2 flex-shrink-0">
            {health && (
              health.data_mode === 'live' ? (
                <div className="flex items-center gap-1.5">
                  <div
                    title={`Live flight search provider configured: ${health.data_provider ?? 'Google Flights (SerpApi)'}`}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border whitespace-nowrap border-emerald-200 bg-emerald-50 text-emerald-700"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                    Live Search API
                  </div>
                  <div
                    title="Stored historical / sample database observations used for the Price Index & Analytics charts (not live flight prices)"
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[11px] font-medium border whitespace-nowrap border-slate-200 bg-slate-50 text-slate-600"
                  >
                    DB: {health.record_counts.fare_observations.toLocaleString()} hist.
                  </div>
                </div>
              ) : (
                <div
                  title={health.data_provider ?? 'Calibrated Sample Data (Development)'}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border whitespace-nowrap border-amber-300 bg-amber-50 text-amber-800"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
                  Sample Data · {health.record_counts.fare_observations.toLocaleString()} obs
                </div>
              )
            )}
            <button
              onClick={onRefresh}
              className="p-1.5 rounded-lg text-slate-500 hover:text-orange-600 hover:bg-orange-50 transition-colors"
              title="Refresh data"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={onRunPipeline}
              disabled={pipelineRunning}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-slate-900 hover:bg-orange-600 disabled:opacity-60 text-white text-xs font-semibold transition-colors whitespace-nowrap"
              title="Run Collect → Clean → Store → Index pipeline"
            >
              {pipelineRunning ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Play className="w-3.5 h-3.5" />
              )}
              {pipelineRunning ? 'Running…' : 'Run Pipeline'}
            </button>
          </div>
        </div>
      </div>
    </header>
  )
}
