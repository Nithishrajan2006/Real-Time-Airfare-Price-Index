import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, MapPin, Search, X } from 'lucide-react'
import type { AirportInfo } from '../types/api'

interface Props {
  label: string
  value: string
  airports: AirportInfo[]
  onChange: (code: string) => void
  className?: string
  paddingClass?: string
}

export default function AirportPicker({
  label,
  value,
  airports,
  onChange,
  className = '',
  paddingClass = 'px-3',
}: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [region, setRegion] = useState('ALL')
  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const selected = useMemo(
    () => airports.find(a => a.code === value),
    [airports, value]
  )

  const regions = useMemo(() => {
    const set = new Set<string>()
    airports.forEach(a => set.add(a.region))
    return ['ALL', ...Array.from(set)]
  }, [airports])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    const list = airports.filter(a => {
      if (region !== 'ALL' && a.region !== region) return false
      if (!q) return true
      return (
        a.code.toLowerCase().includes(q) ||
        a.city.toLowerCase().includes(q) ||
        a.name.toLowerCase().includes(q) ||
        a.state.toLowerCase().includes(q)
      )
    })
    if (q) {
      list.sort((a, b) => {
        const ra = a.code.toLowerCase() === q ? 0 : a.code.toLowerCase().startsWith(q) ? 1 : 2
        const rb = b.code.toLowerCase() === q ? 0 : b.code.toLowerCase().startsWith(q) ? 1 : 2
        if (ra !== rb) return ra - rb
        const ca = a.city.toLowerCase().startsWith(q) ? 0 : 1
        const cb = b.city.toLowerCase().startsWith(q) ? 0 : 1
        if (ca !== cb) return ca - cb
        return a.city.localeCompare(b.city)
      })
    }
    return list
  }, [airports, query, region])

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 0)
    } else {
      setQuery('')
      setRegion('ALL')
    }
  }, [open])

  function choose(code: string) {
    onChange(code)
    setOpen(false)
  }

  return (
    <div ref={rootRef} className={`relative ${className}`}>
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className={`w-full h-full flex flex-col justify-center text-left bg-[#F4F7FC] hover:bg-[#EBF1FB] rounded-xl ${paddingClass} py-1.5 border transition-all ${
          open ? 'border-[#2563EB] bg-white ring-2 ring-[#2563EB]/15' : 'border-transparent'
        }`}
      >
        <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
          {label}
        </span>
        <div className="flex items-center justify-between gap-1 min-w-0">
          <span className="text-sm font-bold text-[#101B3D] truncate">
            {selected ? `${selected.code} - ${selected.city}` : value}
          </span>
          <ChevronDown className="w-3.5 h-3.5 text-slate-500 flex-shrink-0" />
        </div>
      </button>

      {open && (
        <div className="absolute left-0 top-full mt-1.5 w-[340px] sm:w-[390px] max-w-[92vw] rounded-2xl bg-white border border-[#E1E8F5] shadow-2xl z-50 overflow-hidden">
          {/* Search input */}
          <div className="p-2.5 border-b border-[#E1E8F5]">
            <div className="relative flex items-center">
              <Search className="w-4 h-4 text-slate-400 absolute left-2.5 pointer-events-none" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={e => setQuery(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Escape') setOpen(false)
                  if (e.key === 'Enter' && filtered.length) {
                    e.preventDefault()
                    choose(filtered[0].code)
                  }
                }}
                placeholder="Search city, IATA code, airport, or state..."
                className="w-full pl-8 pr-7 py-2 rounded-lg bg-[#F4F7FC] text-xs font-medium text-[#101B3D] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#2563EB] focus:bg-white"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery('')}
                  className="absolute right-2 text-slate-400 hover:text-slate-700"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {/* Region chips */}
            <div className="flex items-center gap-1 mt-2 overflow-x-auto pb-0.5">
              {regions.map(r => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setRegion(r)}
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold whitespace-nowrap border transition-colors ${
                    region === r
                      ? 'bg-[#2563EB] border-[#2563EB] text-white'
                      : 'bg-white border-[#E1E8F5] text-slate-600 hover:border-[#2563EB]/50'
                  }`}
                >
                  {r === 'ALL' ? `All (${airports.length})` : r}
                </button>
              ))}
            </div>
          </div>

          {/* Results list */}
          <div className="max-h-72 overflow-y-auto divide-y divide-slate-100">
            {filtered.length === 0 ? (
              <div className="py-8 px-4 text-center text-xs text-slate-500">
                No verified Indian airports match &ldquo;{query}&rdquo;.
              </div>
            ) : (
              filtered.map(a => {
                const isActive = a.code === value
                return (
                  <button
                    key={a.code}
                    type="button"
                    onClick={() => choose(a.code)}
                    className={`w-full px-3 py-2.5 flex items-start gap-2.5 text-left transition-colors ${
                      isActive ? 'bg-[#EFF6FF]' : 'hover:bg-[#F4F7FC]'
                    }`}
                  >
                    <span
                      className={`mt-0.5 w-10 py-0.5 rounded text-center font-mono text-[11px] font-extrabold flex-shrink-0 ${
                        isActive
                          ? 'bg-[#2563EB] text-white'
                          : 'bg-[#F4F7FC] text-[#101B3D]'
                      }`}
                    >
                      {a.code}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-bold text-[#101B3D] truncate">
                          {a.city}
                        </span>
                        {a.category === 'international' && (
                          <span className="px-1.5 py-0.2 rounded text-[9px] font-bold uppercase bg-[#EFF6FF] text-[#2563EB] border border-[#2563EB]/25">
                            Intl
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 truncate">{a.name}</p>
                      <p className="text-[10px] text-slate-400 flex items-center gap-1 mt-0.5">
                        <MapPin className="w-2.5 h-2.5" />
                        {a.state} · {a.region}
                      </p>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
