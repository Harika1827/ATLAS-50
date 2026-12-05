import { useEffect, useState } from 'react'
import { Search, X } from 'lucide-react'
import { Line, LineChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, PieChart, Pie, Cell } from 'recharts'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct, formatUSD } from '../services/api'
import type { ClientSummary } from '../types'

const PIE_COLORS = ['#22d3ee', '#3b82f6', '#10b981', '#f59e0b', '#a855f7', '#64748b']

export function ClientsPage() {
  const [clients, setClients] = useState<ClientSummary[]>([])
  const [search, setSearch] = useState('')
  const [riskFilter, setRiskFilter] = useState('')
  const [perfFilter, setPerfFilter] = useState('ALL')
  const [sortBy, setSortBy] = useState('id')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc')
  const [selectedDetail, setSelectedDetail] = useState<any>(null)
  const [selectedPerf, setSelectedPerf] = useState<any[]>([])
  const [selectedRisk, setSelectedRisk] = useState<any>(null)

  const loadClients = async () => {
    const params: any = { limit: 100, sort_by: sortBy, sort_dir: sortDir }
    if (riskFilter) params.risk_category = riskFilter
    if (search.trim()) params.search = search.trim()
    const res = await api.get('/api/v1/clients', { params })
    let list: ClientSummary[] = res.data.items
    if (perfFilter === 'POSITIVE') list = list.filter((c) => (c.return_pct ?? 0) >= 0)
    if (perfFilter === 'NEGATIVE') list = list.filter((c) => (c.return_pct ?? 0) < 0)
    setClients(list)
  }

  useEffect(() => {
    loadClients()
  }, [riskFilter, perfFilter, sortBy, sortDir])

  const inspectClient = async (clientId: number) => {
    const [pRes, perfRes, rRes] = await Promise.all([
      api.get(`/api/v1/portfolios/${clientId}`),
      api.get(`/api/v1/portfolios/${clientId}/performance`),
      api.get('/api/v1/risk/overview', { params: { client_id: clientId } }),
    ])
    setSelectedDetail(pRes.data)
    setSelectedPerf(perfRes.data.series || [])
    setSelectedRisk(rRes.data.items?.[0] || null)
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Client Portfolios (50 Mandates)</h1>
        <p className="text-sm text-slate-400">Isolated synthetic client mandates with independent exposure, liquidity, and drawdown constraints</p>
      </div>

      {/* Filters */}
      <div className="atlas-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="lg:col-span-2">
          <label htmlFor="client-search" className="block text-xs text-slate-400 mb-1">Search client name or code</label>
          <div className="flex gap-2">
            <input
              id="client-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && loadClients()}
              placeholder="e.g. CL-001 or Meridian"
              className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
            />
            <button
              type="button"
              onClick={loadClients}
              aria-label="Search clients"
              className="rounded-lg bg-cyan-500/20 border border-cyan-400/40 px-3 text-cyan-200 hover:bg-cyan-500/30"
            >
              <Search className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div>
          <label htmlFor="risk-filter" className="block text-xs text-slate-400 mb-1">Risk Profile</label>
          <select
            id="risk-filter"
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          >
            <option value="">All Profiles</option>
            <option value="CONSERVATIVE">CONSERVATIVE</option>
            <option value="MODERATE">MODERATE</option>
            <option value="AGGRESSIVE">AGGRESSIVE</option>
          </select>
        </div>

        <div>
          <label htmlFor="perf-filter" className="block text-xs text-slate-400 mb-1">Performance</label>
          <select
            id="perf-filter"
            value={perfFilter}
            onChange={(e) => setPerfFilter(e.target.value)}
            className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          >
            <option value="ALL">All Performance</option>
            <option value="POSITIVE">Positive Return</option>
            <option value="NEGATIVE">Negative Return</option>
          </select>
        </div>

        <div>
          <label htmlFor="sort-select" className="block text-xs text-slate-400 mb-1">Sort By</label>
          <div className="flex gap-1.5">
            <select
              id="sort-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-2 py-2 text-sm text-white"
            >
              <option value="id">Client ID</option>
              <option value="portfolio_value">Portfolio Value</option>
              <option value="return_pct">Return %</option>
            </select>
            <button
              type="button"
              onClick={() => setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))}
              className="rounded-lg border border-cyan-500/30 px-2.5 text-xs text-cyan-200"
            >
              {sortDir.toUpperCase()}
            </button>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="atlas-card p-4">
        <div tabIndex={0} role="region" aria-labelledby="clients-table-caption" className="table-wrapper">
          <table className="w-full text-left text-sm border-collapse">
            <caption id="clients-table-caption" className="sr-only">50 Synthetic Client Portfolios</caption>
            <thead className="sticky top-0 bg-[#071126] text-xs uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-3 px-3">Code</th>
                <th scope="col" className="py-3 px-3">Client Name</th>
                <th scope="col" className="py-3 px-3">Risk Tier</th>
                <th scope="col" className="py-3 px-3 text-right">Portfolio Value</th>
                <th scope="col" className="py-3 px-3 text-right">Cash Balance</th>
                <th scope="col" className="py-3 px-3 text-right">Return</th>
                <th scope="col" className="py-3 px-3">Restricted</th>
                <th scope="col" className="py-3 px-3 text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {clients.map((c) => (
                <tr key={c.id} className="hover:bg-navy-800/50">
                  <th scope="row" className="py-2.5 px-3 font-mono text-xs text-cyan-300">{c.client_code}</th>
                  <td className="py-2.5 px-3 font-medium text-white">{c.name}</td>
                  <td className="py-2.5 px-3"><StatusBadge status={c.risk_category} /></td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-white">{formatUSD(c.portfolio_value)}</td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">{formatUSD(c.cash_balance)}</td>
                  <td className={`py-2.5 px-3 text-right tabular-nums font-medium ${(c.return_pct ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                    {formatPct(c.return_pct, true)}
                  </td>
                  <td className="py-2.5 px-3 text-xs text-slate-400">
                    {(c.constraints?.restricted_assets || []).join(', ') || 'None'}
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    <button
                      type="button"
                      onClick={() => inspectClient(c.id)}
                      className="rounded border border-cyan-400/40 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
                    >
                      View Profile
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Client Profile Detail Panel */}
      {selectedDetail && (
        <section className="atlas-card p-6 space-y-6 border-cyan-400/40" aria-label="Selected Client Profile">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold text-white">
                {selectedDetail.portfolio.client_code} — {selectedDetail.portfolio.client_name}
              </h2>
              <p className="text-xs text-slate-400">
                Value: {formatUSD(selectedDetail.portfolio.total_value)} · Cash: {formatUSD(selectedDetail.portfolio.cash_balance)} · Reconciled: {selectedDetail.reconciliation?.reconciled ? 'YES' : 'NO'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedDetail(null)}
              aria-label="Close client profile"
              className="rounded-lg border border-slate-600 p-1.5 text-slate-300 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div>
              <h3 className="text-sm font-semibold text-white mb-2">Current Asset Allocation</h3>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={selectedDetail.portfolio.holdings.map((h: any) => ({ name: h.symbol, value: Number(h.market_value) }))}
                      dataKey="value"
                      nameKey="name"
                      outerRadius={80}
                      label
                    >
                      {selectedDetail.portfolio.holdings.map((_: any, i: number) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={{ backgroundColor: '#071126', borderColor: '#22d3ee', color: '#f8fafc' }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-2">
              <h3 className="text-sm font-semibold text-white mb-2">Simulated 24-Month Value Curve</h3>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={selectedPerf}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e3a6d" />
                    <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} hide />
                    <YAxis stroke="#94a3b8" fontSize={11} domain={['auto', 'auto']} />
                    <Tooltip contentStyle={{ backgroundColor: '#071126', borderColor: '#22d3ee', color: '#f8fafc' }} />
                    <Line type="monotone" dataKey="portfolio_value" name="Portfolio" stroke="#22d3ee" dot={false} strokeWidth={2} />
                    <Line type="monotone" dataKey="benchmark_value" name="Equal-Weight Benchmark" stroke="#64748b" dot={false} strokeDasharray="4 4" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {selectedRisk && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
              <div className="rounded-lg bg-[#040916]/80 p-3 border border-cyan-500/15">
                <div className="text-slate-400">Volatility</div>
                <div className="text-sm font-semibold text-white">{formatPct(selectedRisk.volatility)}</div>
              </div>
              <div className="rounded-lg bg-[#040916]/80 p-3 border border-cyan-500/15">
                <div className="text-slate-400">Sharpe Ratio</div>
                <div className="text-sm font-semibold text-white">{Number(selectedRisk.sharpe_ratio).toFixed(2)}</div>
              </div>
              <div className="rounded-lg bg-[#040916]/80 p-3 border border-cyan-500/15">
                <div className="text-slate-400">Max Drawdown</div>
                <div className="text-sm font-semibold text-rose-300">{formatPct(selectedRisk.max_drawdown)}</div>
              </div>
              <div className="rounded-lg bg-[#040916]/80 p-3 border border-cyan-500/15">
                <div className="text-slate-400">95% VaR</div>
                <div className="text-sm font-semibold text-amber-300">{formatPct(selectedRisk.var_95)}</div>
              </div>
              <div className="rounded-lg bg-[#040916]/80 p-3 border border-cyan-500/15">
                <div className="text-slate-400">Liquidity Ratio</div>
                <div className="text-sm font-semibold text-emerald-300">{formatPct(selectedRisk.liquidity_ratio)}</div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
            <div>
              <h3 className="text-sm font-semibold text-white mb-2">Open & Recent Proposals</h3>
              <div className="space-y-2 max-h-40 overflow-y-auto">
                {(selectedDetail.proposals || []).map((p: any) => (
                  <div key={p.proposal_id} className="flex items-center justify-between rounded bg-[#040916]/70 p-2 border border-cyan-500/10">
                    <span className="font-mono text-cyan-300">{p.proposal_id} ({p.objective})</span>
                    <StatusBadge status={p.status} />
                  </div>
                ))}
                {selectedDetail.proposals?.length === 0 && <div className="text-slate-400">No proposals recorded yet.</div>}
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-white mb-2">Transaction History</h3>
              <div className="space-y-2 max-h-40 overflow-y-auto">
                {(selectedDetail.transactions || []).map((t: any) => (
                  <div key={t.transaction_id} className="flex items-center justify-between rounded bg-[#040916]/70 p-2 border border-cyan-500/10">
                    <span>{t.side} {Number(t.quantity).toFixed(2)} {t.symbol} @ {formatUSD(t.execution_price)}</span>
                    <StatusBadge status={t.status} />
                  </div>
                ))}
                {selectedDetail.transactions?.length === 0 && <div className="text-slate-400">No executed transactions yet.</div>}
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
