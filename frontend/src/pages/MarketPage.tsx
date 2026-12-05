import { useEffect, useState } from 'react'
import { AlertTriangle, Pause, Play, RefreshCw, RotateCcw } from 'lucide-react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct } from '../services/api'

const ASSET_COLORS: Record<string, string> = {
  EQ_IDX: '#22d3ee',
  GOV_BOND: '#10b981',
  CORP_BOND: '#3b82f6',
  GOLD: '#f59e0b',
  CASH_EQ: '#94a3b8',
  BROAD_ETF: '#a855f7',
}

export function MarketPage() {
  const [data, setData] = useState<any>(null)
  const [scenario, setScenario] = useState('bull')
  const [seed, setSeed] = useState(42)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  const load = async () => {
    const res = await api.get('/api/v1/market/prices')
    setData(res.data)
    setScenario(res.data.simulation_state.scenario)
    setSeed(res.data.simulation_state.seed)
  }

  useEffect(() => {
    load()
  }, [])

  const applyScenario = async () => {
    setBusy(true)
    try {
      const res = await api.post('/api/v1/market/simulation/scenario', { scenario, seed, horizon_days: 504 })
      setMsg(res.data.message)
      await load()
    } finally {
      setBusy(false)
    }
  }

  const toggleSim = async (action: 'start' | 'pause' | 'reset') => {
    setBusy(true)
    try {
      const payload = action === 'start' ? { steps: 1 } : undefined
      const res = await api.post(`/api/v1/market/simulation/${action}`, payload)
      setMsg(res.data.message)
      await load()
    } finally {
      setBusy(false)
    }
  }

  if (!data) return <div className="atlas-card p-6 text-slate-300">Loading simulated market series...</div>

  // Build downsampled chart points
  const dates: string[] = data.dates || []
  const step = Math.max(1, Math.floor(dates.length / 90))
  const chartRows = dates
    .map((d, idx) => {
      if (idx % step !== 0 && idx !== dates.length - 1) return null
      const row: any = { date: d }
      for (const sym of Object.keys(data.prices)) {
        row[sym] = data.prices[sym][idx]
      }
      return row
    })
    .filter(Boolean)

  const symbols = Object.keys(data.correlation_matrix || {})

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Market Intelligence & Simulation</h1>
          <p className="text-sm text-slate-400">Correlated 6-asset stochastic simulator (504 trading days / 24 months)</p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={data.simulation_state.status} />
          <StatusBadge status={data.simulation_state.regime} />
        </div>
      </div>

      {/* Controls */}
      <div className="atlas-card p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="scenario-select" className="block text-xs text-slate-400 mb-1">Market Scenario</label>
          <select
            id="scenario-select"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            className="rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          >
            {(data.available_scenarios || []).map((s: any) => (
              <option key={s.name} value={s.name}>{s.label}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="sim-seed" className="block text-xs text-slate-400 mb-1">Random Seed</label>
          <input
            id="sim-seed"
            type="number"
            value={seed}
            onChange={(e) => setSeed(Number(e.target.value))}
            className="w-28 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          />
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={applyScenario}
          className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold px-4 py-2 text-sm disabled:opacity-50"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          <span>Run Scenario</span>
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => toggleSim('start')}
          className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-400/40 bg-emerald-500/15 px-3 py-2 text-sm text-emerald-200"
        >
          <Play className="h-4 w-4" aria-hidden="true" />
          <span>Step</span>
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => toggleSim('pause')}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/15 px-3 py-2 text-sm text-amber-200"
        >
          <Pause className="h-4 w-4" aria-hidden="true" />
          <span>Pause</span>
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => toggleSim('reset')}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-400/40 bg-slate-500/15 px-3 py-2 text-sm text-slate-200 hover:bg-slate-500/25 disabled:opacity-50"
        >
          <RotateCcw className="h-4 w-4" aria-hidden="true" />
          <span>Reset</span>
        </button>
        <div aria-live="polite" className="text-xs text-cyan-300">
          {msg}
        </div>
      </div>

      {/* Market Alerts & Regime Signals */}
      {data.market_alerts && (
        <section className="atlas-card p-4 border-cyan-500/25" aria-label="Market Alerts and Regime Signals">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-300" aria-hidden="true" />
              <span>Market Alerts &amp; ML Regime Intelligence</span>
            </h2>
            <span className="text-xs text-cyan-300">
              ML Regime: <strong>{data.market_alerts.ml_predicted_regime}</strong> (confidence{' '}
              {(Number(data.market_alerts.ml_confidence || 0) * 100).toFixed(1)}%)
            </span>
          </div>
          <ul className="space-y-1 text-xs text-slate-300">
            {(data.market_alerts.risk_signals || []).map((sig: string, idx: number) => (
              <li key={idx} className="rounded bg-[#040916]/70 px-3 py-1.5 border border-cyan-500/10">
                {sig}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Price Chart */}
      <section className="atlas-card p-5" aria-label="Asset Price Trajectories">
        <h2 className="text-base font-semibold text-white mb-4">24-Month Simulated Asset Price Paths</h2>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartRows}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a6d" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} hide />
              <YAxis stroke="#94a3b8" fontSize={12} domain={['auto', 'auto']} />
              <Tooltip contentStyle={{ backgroundColor: '#071126', borderColor: '#22d3ee', color: '#f8fafc' }} />
              <Legend />
              {Object.keys(data.prices).map((sym) => (
                <Line key={sym} type="monotone" dataKey={sym} stroke={ASSET_COLORS[sym] || '#22d3ee'} dot={false} strokeWidth={2} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* Asset Metrics */}
        <section className="atlas-card p-5">
          <h2 className="text-base font-semibold text-white mb-3">Asset Volatility & Drawdown Snapshot</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-xs uppercase text-slate-400 border-b border-cyan-500/20">
                <tr>
                  <th scope="col" className="py-2 px-2">Symbol</th>
                  <th scope="col" className="py-2 px-2 text-right">Price</th>
                  <th scope="col" className="py-2 px-2 text-right">2Y Return</th>
                  <th scope="col" className="py-2 px-2 text-right">Ann. Vol</th>
                  <th scope="col" className="py-2 px-2 text-right">Max DD</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cyan-500/10">
                {(data.latest_snapshot || []).map((a: any) => (
                  <tr key={a.symbol}>
                    <th scope="row" className="py-2 px-2 font-mono text-cyan-300">{a.symbol}</th>
                    <td className="py-2 px-2 text-right tabular-nums">${a.latest_price.toFixed(2)}</td>
                    <td className={`py-2 px-2 text-right tabular-nums ${a.total_return_pct >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                      {formatPct(a.total_return_pct, true)}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums">{a.annualized_volatility_pct.toFixed(2)}%</td>
                    <td className="py-2 px-2 text-right tabular-nums text-amber-300">{a.max_drawdown_pct.toFixed(2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* Correlation Matrix */}
        <section className="atlas-card p-5">
          <h2 className="text-base font-semibold text-white mb-3">Empirical Return Correlation Matrix</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-center">
              <thead className="text-slate-400 border-b border-cyan-500/20">
                <tr>
                  <th scope="col" className="py-2 px-2 text-left">Asset</th>
                  {symbols.map((s) => (
                    <th scope="col" key={s} className="py-2 px-2 font-mono">{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-cyan-500/10">
                {symbols.map((rowSym) => (
                  <tr key={rowSym}>
                    <th scope="row" className="py-2 px-2 text-left font-mono text-cyan-300">{rowSym}</th>
                    {symbols.map((colSym) => {
                      const val = data.correlation_matrix[rowSym]?.[colSym] ?? 0
                      return (
                        <td
                          key={colSym}
                          className={`py-2 px-2 tabular-nums ${
                            val > 0.6 ? 'text-cyan-200 font-semibold' : val < -0.1 ? 'text-emerald-300' : 'text-slate-300'
                          }`}
                        >
                          {Number(val).toFixed(2)}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  )
}
