import React from 'react'

interface KpiCardProps {
  label: string
  value: string | number
  sub?: string
  accent?: 'cyan' | 'emerald' | 'amber' | 'rose' | 'blue'
  icon?: React.ReactNode
}

const ACCENT_MAP = {
  cyan: 'border-cyan-500/25 text-cyan-300',
  emerald: 'border-emerald-500/25 text-emerald-300',
  amber: 'border-amber-500/25 text-amber-300',
  rose: 'border-rose-500/25 text-rose-300',
  blue: 'border-blue-500/25 text-blue-300',
}

export function KpiCard({ label, value, sub, accent = 'cyan', icon }: KpiCardProps) {
  return (
    <div className={`atlas-card p-4 border ${ACCENT_MAP[accent]}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</span>
        {icon && <span className="opacity-80" aria-hidden="true">{icon}</span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-white tabular-nums">{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-400">{sub}</div>}
    </div>
  )
}
