import { useEffect, useState } from 'react'
import { KpiCard } from '../components/KpiCard'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct } from '../services/api'

export function RiskPage() {
  const [overview, setOverview] = useState<any>(null)
  const [alerts, setAlerts] = useState<any[]>([])
  const [clientFilter, setClientFilter] = useState('')
  const [analyzingId, setAnalyzingId] = useState<number>(1)

  const load = async () => {
    const params: any = {}
    if (clientFilter.trim()) params.client_id = Number(clientFilter)
    const [ov, al] = await Promise.all([
      api.get('/api/v1/risk/overview', { params }),
      api.get('/api/v1/risk/alerts'),
    ])
    setOverview(ov.data)
    setAlerts(al.data.items || [])
  }

  useEffect(() => {
    load()
  }, [clientFilter])

  const runRiskAnalysis = async () => {
    await api.post('/api/v1/risk/analyze', { client_id: analyzingId })
    await load()
  }

  if (!overview) return <div className="atlas-card p-6 text-slate-300">Loading risk metrics...</div>

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Risk Intelligence Engine</h1>
        <p className="text-sm text-slate-400">Annualized volatility, Max Drawdown, Historical 95% VaR/CVaR, HHI concentration, and liquidity exposure</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <KpiCard label="Avg Volatility" value={formatPct(overview.averages.volatility)} accent="amber" />
        <KpiCard label="Avg Sharpe Ratio" value={overview.averages.sharpe_ratio.toFixed(2)} accent="emerald" />
        <KpiCard label="Avg Max Drawdown" value={formatPct(overview.averages.max_drawdown)} accent="rose" />
        <KpiCard label="Avg 95% VaR" value={formatPct(overview.averages.var_95)} accent="cyan" />
        <KpiCard label="Avg 95% CVaR" value={formatPct(overview.averages.cvar_95)} accent="blue" />
      </div>

      <div className="atlas-card p-4 flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-end gap-3">
          <div>
            <label htmlFor="risk-client-filter" className="block text-xs text-slate-400 mb-1">Filter by Client ID</label>
            <input
              id="risk-client-filter"
              type="number"
              min={1}
              max={50}
              placeholder="All (1-50)"
              value={clientFilter}
              onChange={(e) => setClientFilter(e.target.value)}
              className="w-32 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
            />
          </div>
          {clientFilter && (
            <button type="button" onClick={() => setClientFilter('')} className="text-xs text-cyan-300 pb-2.5">
              Clear
            </button>
          )}
        </div>
        <div className="flex items-end gap-2">
          <div>
            <label htmlFor="risk-analyze-id" className="block text-xs text-slate-400 mb-1">Recompute Client</label>
            <input
              id="risk-analyze-id"
              type="number"
              min={1}
              max={50}
              value={analyzingId}
              onChange={(e) => setAnalyzingId(Number(e.target.value))}
              className="w-24 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
            />
          </div>
          <button
            type="button"
            onClick={runRiskAnalysis}
            className="rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold px-4 py-2 text-sm"
          >
            Analyze Client Risk
          </button>
        </div>
      </div>

      {alerts.length > 0 && (
        <section className="atlas-card p-4 border-amber-500/30">
          <h2 className="text-sm font-semibold text-amber-300 mb-2">Active Risk Alerts ({alerts.length})</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
            {alerts.slice(0, 8).map((a) => (
              <div key={a.client_id} className="rounded bg-[#040916]/70 p-2.5 border border-amber-500/20 flex justify-between gap-2">
                <div>
                  <span className="font-semibold text-white">{a.client_code}</span>: {(a.messages || []).join(' · ')}
                </div>
                <StatusBadge status={a.alert_level} />
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="atlas-card p-4">
        <div tabIndex={0} role="region" aria-label="Client risk table" className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071126] uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2.5 px-3">Client</th>
                <th scope="col" className="py-2.5 px-3">Tier</th>
                <th scope="col" className="py-2.5 px-3 text-right">Volatility</th>
                <th scope="col" className="py-2.5 px-3 text-right">Sharpe</th>
                <th scope="col" className="py-2.5 px-3 text-right">Max DD</th>
                <th scope="col" className="py-2.5 px-3 text-right">VaR 95%</th>
                <th scope="col" className="py-2.5 px-3 text-right">CVaR 95%</th>
                <th scope="col" className="py-2.5 px-3 text-right">HHI</th>
                <th scope="col" className="py-2.5 px-3 text-right">Liquidity</th>
                <th scope="col" className="py-2.5 px-3">Alert</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {(overview.items || []).map((r: any) => (
                <tr key={r.client_id} className="hover:bg-navy-800/50">
                  <th scope="row" className="py-2 px-3 font-mono text-cyan-300">{r.client_code}</th>
                  <td className="py-2 px-3">{r.risk_category}</td>
                  <td className="py-2 px-3 text-right tabular-nums">{formatPct(r.volatility)}</td>
                  <td className="py-2 px-3 text-right tabular-nums">{Number(r.sharpe_ratio).toFixed(2)}</td>
                  <td className="py-2 px-3 text-right tabular-nums text-rose-300">{formatPct(r.max_drawdown)}</td>
                  <td className="py-2 px-3 text-right tabular-nums text-amber-300">{formatPct(r.var_95)}</td>
                  <td className="py-2 px-3 text-right tabular-nums text-amber-200">{formatPct(r.cvar_95)}</td>
                  <td className="py-2 px-3 text-right tabular-nums">{Number(r.hhi_concentration).toFixed(3)}</td>
                  <td className="py-2 px-3 text-right tabular-nums text-emerald-300">{formatPct(r.liquidity_ratio)}</td>
                  <td className="py-2 px-3"><StatusBadge status={r.alert_level} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
