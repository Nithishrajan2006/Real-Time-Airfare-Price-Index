import { useEffect, useRef, useState } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts'
import { CalendarClock } from 'lucide-react'
import { api } from '../api/client'
import type { BookingWindowPoint, BookingWindowResponse } from '../types/api'

const ROUTES = [
  { value: 'ALL', label: 'All Major Routes' },
  { value: 'DEL-BOM', label: 'DEL → BOM' },
  { value: 'DEL-BLR', label: 'DEL → BLR' },
  { value: 'BOM-BLR', label: 'BOM → BLR' },
  { value: 'MAA-DEL', label: 'MAA → DEL' },
  { value: 'BLR-HYD', label: 'BLR → HYD' },
  { value: 'CJB-MAA', label: 'CJB → MAA' },
]

interface TooltipPayloadItem {
  payload: BookingWindowPoint & { label: string }
}

function CustomTooltip({ active, payload }: { active?: boolean; payload?: TooltipPayloadItem[] }) {
  if (!active || !payload?.length) return null
  const pt = payload[0].payload
  return (
    <div className="bg-white border border-[#E1E8F5] rounded-xl px-4 py-3 shadow-lg text-xs">
      <p className="font-bold text-[#101B3D] mb-1.5">{pt.label} before departure</p>
      <p className="font-bold text-[#2563EB]">
        Avg Fare: ₹{pt.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
      </p>
      <p className="text-slate-600">
        Range: ₹{pt.min_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })} – ₹
        {pt.max_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
      </p>
      <p className="text-slate-600 mt-1">
        vs 14-day avg: <span className="font-bold text-[#101B3D]">{pt.index_vs_14d.toFixed(1)}</span>
      </p>
    </div>
  )
}

interface Props {
  onError: (msg: string) => void
}

export default function BookingWindowChart({ onError }: Props) {
  const [route, setRoute] = useState('ALL')
  const [data, setData] = useState<BookingWindowResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const onErrorRef = useRef(onError)
  onErrorRef.current = onError

  useEffect(() => {
    setLoading(true)
    api
      .bookingWindows(route)
      .then(setData)
      .catch(e => onErrorRef.current(e instanceof Error ? e.message : 'Failed to load booking windows'))
      .finally(() => setLoading(false))
  }, [route])

  const points = (data?.windows ?? []).map(w => ({
    ...w,
    label: w.booking_window_days === 1 ? '1 day' : `${w.booking_window_days} days`,
  }))

  return (
    <div className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-[#EFF6FF] border border-[#2563EB]/20">
            <CalendarClock className="w-5 h-5 text-[#2563EB]" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-[#101B3D]">Booking-Window Fare Curve</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Average fare by advance purchase window · Reference: 14 days = 100 ·{' '}
              {data?.data_mode === 'live' ? 'Live Collected Data' : 'Historical / Sample Data'}
            </p>
          </div>
        </div>

        <select
          value={route}
          onChange={e => setRoute(e.target.value)}
          className="bg-white border border-[#E1E8F5] text-[#101B3D] font-semibold rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
        >
          {ROUTES.map(r => (
            <option key={r.value} value={r.value}>{r.label}</option>
          ))}
        </select>
      </div>

      {loading ? (
        <div className="flex items-center justify-center h-56">
          <span className="w-8 h-8 border-2 border-[#2563EB] border-t-transparent rounded-full animate-spin" />
        </div>
      ) : points.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-56 text-slate-400 text-sm">
          No booking-window observations available yet.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={points} margin={{ top: 10, right: 16, left: 0, bottom: 0 }} barCategoryGap="22%">
            <CartesianGrid strokeDasharray="3 3" stroke="#E1E8F5" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: '#64748b', fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: '#CBD5E1' }}
            />
            <YAxis
              tick={{ fill: '#64748b', fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              tickFormatter={v => `₹${(v / 1000).toFixed(0)}k`}
              width={48}
            />
            <Tooltip content={<CustomTooltip />} cursor={{ fill: '#EFF6FF', opacity: 0.7 }} />
            <Bar dataKey="avg_fare" radius={[8, 8, 0, 0]} maxBarSize={64} isAnimationActive={false}>
              {points.map(pt => (
                <Cell
                  key={pt.booking_window_days}
                  fill={
                    pt.booking_window_days <= 3
                      ? '#DC2626'
                      : pt.booking_window_days === 14
                      ? '#2563EB'
                      : pt.booking_window_days >= 30
                      ? '#059669'
                      : '#22D3EE'
                  }
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
