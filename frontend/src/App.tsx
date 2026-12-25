import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Loader2, Plane } from 'lucide-react'
import { api } from './api/client'
import type {
  AirportInfo,
  AnalyticsSummaryResponse,
  FlightSearchResponse,
} from './types/api'
import Navbar from './components/Navbar'
import ToastContainer from './components/ToastContainer'
import { useToast } from './hooks/useToast'
import HomePage from './pages/HomePage'
import FlightResultsPage from './pages/FlightResultsPage'
import PriceAnalysisPage from './pages/PriceAnalysisPage'
import RouteInsightsPage from './pages/RouteInsightsPage'
import AboutPage from './pages/AboutPage'

function defaultDate(): string {
  const d = new Date()
  d.setDate(d.getDate() + 14)
  return d.toISOString().split('T')[0]
}

export default function App() {
  const location = useLocation()
  const { toasts, addToast, removeToast } = useToast()

  const [summary, setSummary] = useState<AnalyticsSummaryResponse | null>(null)
  const [airports, setAirports] = useState<AirportInfo[]>([])
  const [initLoading, setInitLoading] = useState(true)

  // Shared flight search state (persists across page navigation without extra API calls)
  const [initialDate] = useState(defaultDate)
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchResult, setSearchResult] = useState<FlightSearchResponse | null>(null)
  const [searchError, setSearchError] = useState<string | null>(null)

  const loadData = useCallback(async () => {
    try {
      const [s, a] = await Promise.all([
        api.analyticsSummary(),
        api.airports(),
      ])
      setSummary(s)
      setAirports(a.airports)
    } catch (e) {
      addToast(
        e instanceof Error ? e.message : 'Unable to load airfare insights right now.',
        'error'
      )
    } finally {
      setInitLoading(false)
    }
  }, [addToast])

  useEffect(() => {
    loadData()
    const id = setInterval(loadData, 60_000)
    return () => clearInterval(id)
  }, [loadData])

  // Always start at the top when changing pages
  useEffect(() => {
    window.scrollTo({ top: 0 })
  }, [location.pathname])

  const executeSearch = useCallback(
    async (
      orig: string,
      dest: string,
      dateIso: string,
      strictLive: boolean = false,
      adults: number = 1
    ) => {
      if (orig === dest) {
        addToast('Origin and destination must differ.', 'error')
        return
      }
      setSearchLoading(true)
      setSearchError(null)
      try {
        const data = await api.searchFlights(orig, dest, dateIso, strictLive, adults)
        setSearchResult(data)
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'Flight search failed. Please try again.'
        setSearchResult(null)
        setSearchError(msg)
        if (!strictLive) addToast(msg, 'error')
      } finally {
        setSearchLoading(false)
      }
    },
    [addToast]
  )

  const onHomePage = location.pathname === '/'
  const onFlightsPage = location.pathname === '/flights'
  const showingLiveFlights =
    onFlightsPage &&
    searchResult?.data_mode === 'live' &&
    searchResult.offers.length > 0

  return (
    <div className="min-h-screen bg-[#F4F7FC] font-sans text-[#101B3D] flex flex-col">
      <Navbar />

      <main
        className={`flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 ${
          onHomePage ? 'py-4 sm:py-5 lg:py-4' : 'py-6 sm:py-8'
        }`}
      >
        {initLoading ? (
          <div className="flex items-center justify-center py-24">
            <Loader2 className="w-10 h-10 text-[#2563EB] animate-spin" />
          </div>
        ) : (
          <Routes>
            <Route
              path="/"
              element={
                <HomePage
                  airports={airports}
                  summary={summary}
                  defaultOrigin="DEL"
                  defaultDestination="BOM"
                  defaultDate={initialDate}
                  defaultAdults={1}
                  loading={initLoading}
                />
              }
            />
            <Route
              path="/flights"
              element={
                <FlightResultsPage
                  airports={airports}
                  summary={summary}
                  defaultOrigin="MAA"
                  defaultDestination="DEL"
                  defaultDate={initialDate}
                  searchResult={searchResult}
                  searchError={searchError}
                  searchLoading={searchLoading}
                  onSearch={executeSearch}
                />
              }
            />
            <Route
              path="/price-analysis"
              element={
                <PriceAnalysisPage
                  airports={airports}
                  summary={summary}
                  lastSearchResult={searchResult}
                  onRefresh={loadData}
                  onError={msg => addToast(msg, 'error')}
                />
              }
            />
            <Route
              path="/route-insights"
              element={
                <RouteInsightsPage
                  airports={airports}
                  summary={summary}
                  defaultDate={initialDate}
                  onError={msg => addToast(msg, 'error')}
                />
              }
            />
            <Route
              path="/about"
              element={<AboutPage summary={summary} />}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        )}
      </main>

      <footer className="border-t border-[#E1E8F5] bg-white py-3.5 px-4 sm:px-6 lg:px-8">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2.5 text-xs text-slate-500">
          <div className="flex items-center gap-2 text-[#101B3D] font-bold">
            <span className="w-6 h-6 rounded-lg bg-[#101B3D] text-[#22D3EE] inline-flex items-center justify-center">
              <Plane className="w-3.5 h-3.5 -rotate-12" />
            </span>
            <span>Airfare Price Index – India</span>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-1.5 font-medium text-slate-600">
            <Link to="/" className="hover:text-[#2563EB] transition-colors">Home</Link>
            <Link to="/flights" className="hover:text-[#2563EB] transition-colors">Flight Results</Link>
            <Link to="/price-analysis" className="hover:text-[#2563EB] transition-colors">Price Analysis</Link>
            <Link to="/route-insights" className="hover:text-[#2563EB] transition-colors">Route Insights</Link>
            <Link to="/about" className="hover:text-[#2563EB] transition-colors">About</Link>
          </div>

          <p className="text-center sm:text-right text-[11px] text-slate-500 max-w-sm">
            {showingLiveFlights
              ? 'Current flight offers are live via Google Flights. Price trends use historical data.'
              : 'Live offers and historical trend data are always clearly labelled.'}
          </p>
        </div>
      </footer>

      <ToastContainer toasts={toasts} onRemove={removeToast} />
    </div>
  )
}
