import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  Activity,
  AlertOctagon,
  ArrowLeftRight,
  Bot,
  CheckSquare,
  FileSearch,
  LayoutDashboard,
  LineChart,
  LogOut,
  Menu,
  Scale,
  Server,
  ShieldCheck,
  Sliders,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const NAV_ITEMS = [
  { to: '/', label: 'Executive Overview', icon: LayoutDashboard },
  { to: '/clients', label: 'Client Portfolios', icon: Users },
  { to: '/market', label: 'Market Intelligence', icon: LineChart },
  { to: '/agents', label: 'Multi-Agent Center', icon: Bot },
  { to: '/optimization', label: 'Portfolio Optimization', icon: Sliders },
  { to: '/risk', label: 'Risk Intelligence', icon: AlertOctagon },
  { to: '/compliance', label: 'Compliance Center', icon: ShieldCheck },
  { to: '/transactions', label: 'Transaction Center', icon: ArrowLeftRight },
  { to: '/reviews', label: 'Human Review', icon: CheckSquare },
  { to: '/audit', label: 'Audit Explorer', icon: FileSearch },
  { to: '/system', label: 'System Health', icon: Server },
]

export function AppLayout() {
  const { user, logout } = useAuth()
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <div className="min-h-screen bg-[#040916] text-slate-100 flex flex-col lg:flex-row">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {/* Mobile Top Bar */}
      <header className="lg:hidden flex items-center justify-between px-4 py-3 bg-[#071126] border-b border-cyan-500/20">
        <div className="flex items-center gap-2">
          <Scale className="h-5 w-5 text-cyan-400" aria-hidden="true" />
          <span className="font-bold tracking-wider text-white">ATLAS-50</span>
        </div>
        <button
          type="button"
          aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={mobileOpen}
          onClick={() => setMobileOpen((v) => !v)}
          className="p-2 rounded-lg border border-cyan-500/30 text-cyan-300"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Sidebar Navigation */}
      <aside
        className={`${
          mobileOpen ? 'block' : 'hidden'
        } lg:block lg:w-64 lg:shrink-0 bg-[#071126] border-r border-cyan-500/15 flex flex-col`}
      >
        <div className="hidden lg:flex items-center gap-2.5 px-5 py-5 border-b border-cyan-500/15">
          <div className="h-9 w-9 rounded-lg bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center">
            <Activity className="h-5 w-5 text-cyan-300" aria-hidden="true" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-widest text-white">ATLAS-50</div>
            <div className="text-[11px] text-cyan-300/80">Zero-Breach Wealth AI</div>
          </div>
        </div>

        <nav aria-label="Primary" className="p-3 space-y-1 flex-1">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-cyan-500/15 text-cyan-200 border border-cyan-400/30'
                    : 'text-slate-300 hover:bg-navy-800/70 hover:text-white border border-transparent'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-4 border-t border-cyan-500/15 bg-[#050d1e]">
          <div className="text-xs text-slate-400">Signed in as</div>
          <div className="text-sm font-semibold text-white truncate">{user?.full_name || user?.username}</div>
          <div className="mt-1 flex items-center justify-between">
            <span className="inline-block rounded bg-blue-500/20 border border-blue-400/30 px-2 py-0.5 text-[11px] font-semibold uppercase text-blue-200">
              {user?.role}
            </span>
            <button
              type="button"
              onClick={logout}
              className="inline-flex items-center gap-1 text-xs text-slate-300 hover:text-rose-300 py-1 px-2 rounded"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main id="main-content" tabIndex={-1} className="flex-1 min-w-0 p-4 sm:p-6 lg:p-8 overflow-x-hidden">
        <Outlet />
      </main>
    </div>
  )
}
