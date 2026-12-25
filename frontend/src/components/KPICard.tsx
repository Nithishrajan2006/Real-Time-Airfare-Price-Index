import type { ReactNode } from 'react'

interface Props {
  title: string
  value: string
  subtitle?: string
  icon: ReactNode
  accentClass: string   // e.g. "bg-[#2563EB]" or "from-blue-600 to-blue-400"
  badgeText?: string
  badgeClass?: string
  trend?: number | null  // positive = up (red for price increase), negative = down (green for price decrease)
}

export default function KPICard({
  title,
  value,
  subtitle,
  icon,
  accentClass,
  badgeText,
  badgeClass,
  trend,
}: Props) {
  const trendColor =
    trend === null || trend === undefined
      ? ''
      : trend > 0
      ? 'text-red-600'
      : 'text-emerald-600'

  const trendIcon = trend === null || trend === undefined ? '' : trend > 0 ? '▲' : '▼'
  const isSolid = accentClass.startsWith('bg-')
  const stripeCls = isSolid ? accentClass : `bg-gradient-to-r ${accentClass}`
  const iconCls = isSolid ? accentClass : `bg-gradient-to-br ${accentClass}`

  return (
    <div className="relative overflow-hidden rounded-2xl bg-white border border-[#E1E8F5] p-5 shadow-sm hover:shadow-md transition-all">
      {/* Crisp accent stripe */}
      <div className={`absolute inset-x-0 top-0 h-1 ${stripeCls}`} />

      <div className="flex items-start justify-between gap-2.5">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-bold tracking-wider text-slate-500 uppercase mb-1.5 leading-tight">
            {title}
          </p>
          <p className="text-lg xl:text-[20px] 2xl:text-[24px] font-extrabold text-[#101B3D] leading-tight mb-1 whitespace-nowrap tabular-nums">
            {value}
          </p>
          {subtitle && (
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">{subtitle}</p>
          )}
          {trend !== null && trend !== undefined && (
            <p className={`text-sm font-bold mt-2 ${trendColor}`}>
              {trendIcon} {Math.abs(trend).toFixed(2)}% 7-day
            </p>
          )}
        </div>

        <div className={`flex-shrink-0 p-2.5 rounded-xl ${iconCls} shadow-sm`}>
          {icon}
        </div>
      </div>

      {badgeText && (
        <span
          className={`inline-block mt-3 px-2.5 py-0.5 rounded-full text-xs font-bold ${badgeClass}`}
        >
          {badgeText}
        </span>
      )}
    </div>
  )
}
