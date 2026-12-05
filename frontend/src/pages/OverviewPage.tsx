import { useEffect, useState } from 'react'
import { Activity, AlertTriangle, Bot, CheckCircle2, DollarSign, ShieldAlert, TrendingUp, Users } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { KpiCard } from '../components/KpiCard'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct, formatUSD } from '../services/api'

export function OverviewPage() {
  const [overview, setOverview] = useState<any>(null)
  const [perf, setPerf] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    try {
      const [ov, pf] = await Promise.all([
        api.get('/api/v1/analytics/overview'),
        api.get('/api/v1/analytics/performance'),
      ])
      setOverview(ov.data)
      setPerf(pf.data)
      setError(null)
    } catch {
      setError('Failed to load executive overview from backend.')
    }
  }

  useEffect(() => {
    load()
  }, [])

  if (error) {
    return <div role="alert" className="atlas-card p-6 text-rose-300">{error}</div>
  }
  if (!overview || !perf) {
    return <div className="atlas-card p-6 text-slate-300">Loading live institutional telemetry...</div>
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Executive Overview</h1>
          <p className="text-sm text-slate-400">Live simulated AUM, risk posture, compliance throughput, and multi-agent health</p>
        </div>
        <button
          type="button"
          onClick={load}
          className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3.5 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/20"
        >
          Refresh Telemetry
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <KpiCard label="Total Portfolios" value={overview.total_portfolios} sub="Isolated mandates" icon={<Users className="h-4 w-4" />} />
        <KpiCard label="Simulated AUM" value={formatUSD(overview.total_aum)} sub={`Cash: ${formatUSD(overview.total_cash)}`} accent="blue" icon={<DollarSign className="h-4 w-4" />} />
        <KpiCard label="Overall Return" value={formatPct(overview.overall_return_pct, true)} sub={`Initial: ${formatUSD(overview.total_initial_capital)}`} accent="emerald" icon={<TrendingUp className="h-4 w-4" />} />
        <KpiCard label="Avg Volatility" value={formatPct(overview.average_volatility)} sub={`High-risk portfolios: ${overview.high_risk_portfolios}`} accent="amber" icon={<AlertTriangle className="h-4 w-4" />} />
        <KpiCard label="Agent Health" value={`${overview.agent_health_summary.healthy_agents}/${overview.agent_health_summary.total_agents}`} sub="Operational agents" accent="cyan" icon={<Bot className="h-4 w-4" />} />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <KpiCard label="Pending Reviews" value={overview.pending_compliance_reviews} sub="Escalated human checkpoints" accent="amber" icon={<ShieldAlert className="h-4 w-4" />} />
        <KpiCard label="Approved Executions" value={overview.approved_transactions} sub="Executed simulated fills" accent="emerald" icon={<CheckCircle2 className="h-4 w-4" />} />
        <KpiCard label="Rejected Proposals" value={overview.rejected_transactions} sub="Zero-breach policy blocks" accent="rose" icon={<Activity className="h-4 w-4" />} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <section className="atlas-card p-5 xl:col-span-2" aria-label="Risk Tier Performance">
          <h2 className="text-base font-semibold text-white mb-4">Portfolio Return by Risk Tier (%)</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={perf.tier_summary}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e3a6d" />
                <XAxis dataKey="risk_category" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip contentStyle={{ backgroundColor: '#071126', borderColor: '#22d3ee', color: '#f8fafc' }} />
                <Bar dataKey="return_pct" name="Return (%)" fill="#22d3ee" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="atlas-card p-5" aria-label="Recent Agent Activity">
          <h2 className="text-base font-semibold text-white mb-4">Recent Multi-Agent Activity</h2>
          {overview.recent_activity.length === 0 ? (
            <p className="text-sm text-slate-400">No agent events yet. Trigger an orchestration run in Multi-Agent Center.</p>
          ) : (
            <ul className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
              {overview.recent_activity.map((ev: any, idx: number) => (
                <li key={idx} className="rounded-lg border border-cyan-500/15 bg-[#040916]/60 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-cyan-200 truncate">{ev.agent_name}</span>
                    <StatusBadge status={ev.status} />
                  </div>
                  <div className="mt-1 text-slate-400 flex justify-between">
                    <span>Client #{ev.client_id}</span>
                    <span>{ev.latency_ms} ms</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}
