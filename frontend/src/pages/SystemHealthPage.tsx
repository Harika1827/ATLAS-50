import { useEffect, useState } from 'react'
import { KpiCard } from '../components/KpiCard'
import { StatusBadge } from '../components/StatusBadge'
import { api } from '../services/api'

export function SystemHealthPage() {
  const [health, setHealth] = useState<any>(null)
  const [metrics, setMetrics] = useState<any>(null)
  const [agentAnalytics, setAgentAnalytics] = useState<any[]>([])

  const load = async () => {
    const [h, m, ag] = await Promise.all([
      api.get('/health'),
      api.get('/metrics'),
      api.get('/api/v1/analytics/agents'),
    ])
    setHealth(h.data)
    setMetrics(m.data)
    setAgentAnalytics(ag.data.agents || [])
  }

  useEffect(() => {
    load()
  }, [])

  if (!health || !metrics) return <div className="atlas-card p-6 text-slate-300">Loading system diagnostics...</div>

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">System Health & Telemetry</h1>
          <p className="text-sm text-slate-400">Live backend API latency, worker queue depth, database status, and Redis/bus health</p>
        </div>
        <button
          type="button"
          onClick={load}
          className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3.5 py-2 text-xs font-semibold text-cyan-200"
        >
          Refresh Probes
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard label="API p50 Latency" value={`${metrics.api.p50_latency_ms} ms`} sub={`p95: ${metrics.api.p95_latency_ms} ms | p99: ${metrics.api.p99_latency_ms} ms`} accent="cyan" />
        <KpiCard label="Total Requests" value={metrics.api.request_count} sub={`Errors: ${metrics.api.error_count} | Uptime: ${metrics.api.uptime_seconds}s`} accent="blue" />
        <KpiCard label="Queue Depth" value={metrics.queue.queue_depth} sub={`Completed: ${metrics.queue.completed_runs} | Failed: ${metrics.queue.failed_runs}`} accent="emerald" />
        <KpiCard label="Event Bus Mode" value={health.event_bus_mode} sub={`Awaiting Review: ${metrics.queue.awaiting_review}`} accent="amber" />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="atlas-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs text-slate-400">Database Connectivity</div>
            <div className="text-lg font-bold text-white mt-1">Latency: {health.database.latency_ms} ms</div>
          </div>
          <StatusBadge status={health.database.status} />
        </div>
        <div className="atlas-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs text-slate-400">Redis Distributed Cache / Lock</div>
            <div className="text-sm text-slate-300 mt-1">{health.redis.detail || `Mode: ${health.redis.mode}`}</div>
          </div>
          <StatusBadge status={health.redis.status} />
        </div>
      </div>

      <section className="atlas-card p-4">
        <h2 className="text-base font-semibold text-white mb-3">Per-Agent Availability & Latency</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2 px-3">Agent</th>
                <th scope="col" className="py-2 px-3 text-right">Total Runs</th>
                <th scope="col" className="py-2 px-3 text-right">Success Rate</th>
                <th scope="col" className="py-2 px-3 text-right">p50 Latency</th>
                <th scope="col" className="py-2 px-3 text-right">p95 Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {agentAnalytics.map((a) => (
                <tr key={a.agent_name}>
                  <td className="py-2 px-3 font-medium text-white">{a.title}</td>
                  <td className="py-2 px-3 text-right tabular-nums">{a.total_runs}</td>
                  <td className="py-2 px-3 text-right tabular-nums text-emerald-300">{a.success_rate}%</td>
                  <td className="py-2 px-3 text-right tabular-nums">{a.p50_latency_ms} ms</td>
                  <td className="py-2 px-3 text-right tabular-nums">{a.p95_latency_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
