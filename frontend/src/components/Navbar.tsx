import { useState } from 'react'
import { NavLink, Link } from 'react-router-dom'
import {
  BarChart3,
  Compass,
  Home,
  Info,
  Menu,
  Plane,
  X,
} from 'lucide-react'

const NAV_ITEMS = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/flights', label: 'Flight Results', icon: Plane, end: false },
  { to: '/price-analysis', label: 'Price Analysis', icon: BarChart3, end: false },
  { to: '/route-insights', label: 'Route Insights', icon: Compass, end: false },
  { to: '/about', label: 'About', icon: Info, end: false },
]

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <header className="sticky top-0 z-40 bg-[#101B3D] text-white shadow-md border-b border-white/10">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between gap-4">
        {/* Brand Logo */}
        <Link
          to="/"
          className="flex items-center gap-2.5 flex-shrink-0 group"
          onClick={() => setMobileOpen(false)}
        >
          <div className="w-8 h-8 rounded-lg bg-[#2563EB] shadow-sm shadow-[#2563EB]/30 flex items-center justify-center group-hover:scale-105 transition-transform">
            <Plane className="w-4 h-4 text-white -rotate-12" />
          </div>
          <div className="leading-tight">
            <span className="block text-sm font-extrabold tracking-tight text-white">
              Airfare Index
            </span>
            <span className="block text-[9px] font-bold text-[#22D3EE] uppercase tracking-widest">
              India
            </span>
          </div>
        </Link>

        {/* Desktop Horizontal Navigation */}
        <nav
          className="hidden md:flex items-center gap-1 lg:gap-1.5"
          aria-label="Main navigation"
        >
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[13px] font-semibold transition-all whitespace-nowrap ${
                  isActive
                    ? 'bg-[#2563EB] text-white shadow-sm shadow-[#2563EB]/30'
                    : 'text-slate-200 hover:bg-white/10 hover:text-white'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    className={`w-4 h-4 flex-shrink-0 ${
                      isActive ? 'text-white' : 'text-[#22D3EE]/85'
                    }`}
                  />
                  <span>{label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {/* Mobile Menu Button */}
        <button
          type="button"
          onClick={() => setMobileOpen(o => !o)}
          className="md:hidden p-2 rounded-lg text-slate-200 hover:bg-white/10 hover:text-white transition-colors"
          aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
        >
          {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
      </div>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <nav
          aria-label="Mobile navigation"
          className="md:hidden border-t border-white/10 bg-[#0B1430] px-4 py-3 space-y-1 shadow-xl"
        >
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-colors ${
                  isActive
                    ? 'bg-[#2563EB] text-white shadow-sm'
                    : 'text-slate-200 hover:bg-white/10 hover:text-white'
                }`
              }
            >
              <Icon className="w-4 h-4" />
              {label}
            </NavLink>
          ))}
        </nav>
      )}
    </header>
  )
}
