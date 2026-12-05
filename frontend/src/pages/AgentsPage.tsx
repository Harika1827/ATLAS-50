import { useEffect, useState } from 'react'
import { Bot, Play } from 'lucide-react'
import { StatusBadge } from '../components/StatusBadge'
import { api } from '../services/api'

export function AgentsPage() {
  const [statuses, setStatuses] = useState<any[]>([])
  const [activity, setActivity] = useState<{ runs: any[]; events: any[] }>({ runs: [], events: [] })
  const [clientId, setClientId] = useState<number>(1)
  const [objective, setObjective] = useState('risk_constrained')
  const [dryRun, setDryRun] = useState(false)
  const [running, setRunning] = useState(false)
  const [lastResult, setLastResult] = useState<any>(null)

  const load = async () => {
    const [st, act] = await Promise.all([
      api.get('/api/v1/agents/status'),
      api.get('/api/v1/agents/activity', { params: { limit: 30 } }),
    ])
    setStatuses(st.data.agents || [])
    setActivity(act.data)
  }

  useEffect(() => {
    load()
  }, [])

  const runSingle = async () => {
    setRunning(true)
    try {
      const res = await api.post('/api/v1/agents/run', {
        client_id: clientId,
        objective,
        dry_run: dryRun,
        auto_execute: !dryRun,
      })
      setLastResult(res.data)
      await load()
    } finally {
      setRunning(false)
    }
  }

  const runBatch50 = async () => {
    setRunning(true)
    try {
      const res = await api.post('/api/v1/agents/run', {
        objective,
        dry_run: true,
        auto_execute: false,
      })
      setLastResult(res.data)
      await load()
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Multi-Agent Control Center (LangGraph)</h1>
        <p className="text-sm text-slate-400">6 scoped agents orchestrated via explicit LangGraph state machine with compliance gate</p>
      </div>

      {/* Controls */}
      <div className="atlas-card p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="agent-client-id" className="block text-xs text-slate-400 mb-1">Client ID (1-50)</label>
          <input
            id="agent-client-id"
            type="number"
            min={1}
            max={50}
            value={clientId}
            onChange={(e) => setClientId(Number(e.target.value))}
            className="w-24 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label htmlFor="agent-objective" className="block text-xs text-slate-400 mb-1">Objective</label>
          <select
            id="agent-objective"
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            className="rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          >
            <option value="risk_constrained">Risk-Constrained</option>
            <option value="min_variance">Minimum Variance</option>
            <option value="max_sharpe">Maximum Risk-Adjusted</option>
            <option value="target_rebalance">Target Rebalance</option>
          </select>
        </div>
        <label className="inline-flex items-center gap-2 text-sm text-slate-300 py-2">
          <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
          <span>Dry Run</span>
        </label>
        <button
          type="button"
          disabled={running}
          onClick={runSingle}
          className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold px-4 py-2 text-sm disabled:opacity-50"
        >
          <Play className="h-4 w-4" aria-hidden="true" />
          <span>{running ? 'Running Workflow...' : 'Run Single Client'}</span>
        </button>
        <button
          type="button"
          disabled={running}
          onClick={runBatch50}
          className="inline-flex items-center gap-1.5 rounded-lg border border-blue-400/40 bg-blue-500/15 px-4 py-2 text-sm text-blue-200 hover:bg-blue-500/25 disabled:opacity-50"
        >
          <Bot className="h-4 w-4" aria-hidden="true" />
          <span>Run Concurrent 50-Client Dry Run</span>
        </button>
      </div>

      {lastResult && (
        <div className="atlas-card p-4 text-xs text-cyan-200">
          Latest Run Result: <code className="text-white">{JSON.stringify(lastResult.mode === 'single' ? lastResult.result : { processed_clients: lastResult.processed_clients })}</code>
        </div>
      )}

      {/* 6 Agent Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {statuses.map((ag) => (
          <div key={ag.name} className="atlas-card p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-white">{ag.title}</h2>
              <StatusBadge status={ag.health} />
            </div>
            <p className="text-xs text-slate-400">{ag.role}</p>
            <div className="pt-2 border-t border-cyan-500/10 grid grid-cols-3 gap-2 text-xs">
              <div>
                <div className="text-slate-400">Runs</div>
                <div className="font-semibold text-white">{ag.total_invocations}</div>
              </div>
              <div>
                <div className="text-slate-400">Avg Latency</div>
                <div className="font-semibold text-cyan-300">{ag.avg_latency_ms} ms</div>
              </div>
              <div>
                <div className="text-slate-400">Failures</div>
                <div className="font-semibold text-rose-300">{ag.failure_count}</div>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Execution History */}
      <section className="atlas-card p-4">
        <h2 className="text-base font-semibold text-white mb-3">Workflow Runs & Step Events</h2>
        <div tabIndex={0} role="region" aria-label="Agent workflow runs" className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071126] uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2 px-3">Run ID</th>
                <th scope="col" className="py-2 px-3">Client</th>
                <th scope="col" className="py-2 px-3">Agent</th>
                <th scope="col" className="py-2 px-3">Status</th>
                <th scope="col" className="py-2 px-3 text-right">Latency</th>
                <th scope="col" className="py-2 px-3">Output Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {activity.events.map((ev) => (
                <tr key={ev.id}>
                  <td className="py-2 px-3 font-mono text-cyan-300">{ev.run_id}</td>
                  <td className="py-2 px-3">#{ev.client_id}</td>
                  <td className="py-2 px-3 text-white">{ev.agent_name}</td>
                  <td className="py-2 px-3"><StatusBadge status={ev.status} /></td>
                  <td className="py-2 px-3 text-right tabular-nums">{ev.latency_ms} ms</td>
                  <td className="py-2 px-3 text-slate-300 truncate max-w-md">{JSON.stringify(ev.output_payload)}</td>
                </tr>
              ))}
              {activity.events.length === 0 && (
                <tr><td colSpan={6} className="py-6 text-center text-slate-400">No workflow events yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
