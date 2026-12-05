import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct, formatUSD } from '../services/api'

export function OptimizationPage() {
  const [clientId, setClientId] = useState(1)
  const [objective, setObjective] = useState('risk_constrained')
  const [riskAversion, setRiskAversion] = useState(2.5)
  const [result, setResult] = useState<any>(null)
  const [complianceRes, setComplianceRes] = useState<any>(null)
  const [execRes, setExecRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const runOptimize = async () => {
    setBusy(true)
    setErr(null)
    setComplianceRes(null)
    setExecRes(null)
    try {
      const res = await api.post(`/api/v1/portfolios/${clientId}/optimize`, {
        objective,
        risk_aversion: riskAversion,
      })
      setResult(res.data)
    } catch (e: any) {
      setErr(e.response?.data?.detail || 'Optimization failed.')
    } finally {
      setBusy(false)
    }
  }

  const verifyCompliance = async () => {
    if (!result?.proposal?.proposal_id) return
    const res = await api.post('/api/v1/compliance/verify', { proposal_id: result.proposal.proposal_id })
    setComplianceRes(res.data)
  }

  const executeProposal = async () => {
    if (!result?.proposal?.proposal_id) return
    try {
      const res = await api.post('/api/v1/transactions/execute', { proposal_id: result.proposal.proposal_id })
      setExecRes(res.data)
    } catch (e: any) {
      setErr(e.response?.data?.detail?.message || e.response?.data?.detail || 'Execution blocked by gateway.')
    }
  }

  const chartData = result?.proposal
    ? Object.keys(result.proposal.proposed_weights || {}).map((sym) => ({
        asset: sym,
        current: Number(((result.proposal.current_weights?.[sym] ?? 0) * 100).toFixed(2)),
        proposed: Number(((result.proposal.proposed_weights?.[sym] ?? 0) * 100).toFixed(2)),
      }))
    : []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">CVXPY Portfolio Optimization</h1>
        <p className="text-sm text-slate-400">Convex mean-variance & transaction-cost-aware allocation subject to client constraints</p>
      </div>

      <div className="atlas-card p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="opt-client" className="block text-xs text-slate-400 mb-1">Client ID</label>
          <input
            id="opt-client"
            type="number"
            min={1}
            max={50}
            value={clientId}
            onChange={(e) => setClientId(Number(e.target.value))}
            className="w-24 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label htmlFor="opt-obj" className="block text-xs text-slate-400 mb-1">Optimization Objective</label>
          <select
            id="opt-obj"
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            className="rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          >
            <option value="min_variance">Minimum Variance</option>
            <option value="max_sharpe">Maximum Risk-Adjusted Return</option>
            <option value="risk_constrained">Risk-Constrained Allocation</option>
            <option value="target_rebalance">Target Allocation Rebalancing</option>
          </select>
        </div>
        <div>
          <label htmlFor="opt-ra" className="block text-xs text-slate-400 mb-1">Risk Aversion</label>
          <input
            id="opt-ra"
            type="number"
            step="0.5"
            min={0.5}
            max={20}
            value={riskAversion}
            onChange={(e) => setRiskAversion(Number(e.target.value))}
            className="w-24 rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
          />
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={runOptimize}
          className="rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold px-4 py-2 text-sm disabled:opacity-50"
        >
          {busy ? 'Solving CVXPY...' : 'Run Optimization'}
        </button>
      </div>

      {err && <div role="alert" className="atlas-card p-4 border-rose-500/40 text-rose-300 text-sm">{String(err)}</div>}

      {result && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
            <div className="atlas-card p-4">
              <div className="text-xs text-slate-400">Solver Status</div>
              <div className="mt-1"><StatusBadge status={result.proposal.solver_status} /></div>
            </div>
            <div className="atlas-card p-4">
              <div className="text-xs text-slate-400">Max Allocation Drift</div>
              <div className="mt-1 text-lg font-semibold text-white">{formatPct(result.drift?.max_abs_drift)}</div>
            </div>
            <div className="atlas-card p-4">
              <div className="text-xs text-slate-400">Expected Return (Est.)</div>
              <div className="mt-1 text-lg font-semibold text-emerald-300">{formatPct(result.proposal.expected_return)}</div>
            </div>
            <div className="atlas-card p-4">
              <div className="text-xs text-slate-400">Expected Volatility</div>
              <div className="mt-1 text-lg font-semibold text-amber-300">{formatPct(result.proposal.expected_volatility)}</div>
            </div>
            <div className="atlas-card p-4">
              <div className="text-xs text-slate-400">Est. Transaction Cost</div>
              <div className="mt-1 text-lg font-semibold text-cyan-300">{formatUSD(result.proposal.estimated_tx_cost)}</div>
            </div>
          </div>

          <section className="atlas-card p-5">
            <h2 className="text-base font-semibold text-white mb-4">Before vs. After Asset Allocation (%)</h2>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a6d" />
                  <XAxis dataKey="asset" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: '#071126', borderColor: '#22d3ee', color: '#f8fafc' }} />
                  <Legend />
                  <Bar dataKey="current" name="Current (%)" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="proposed" name="Proposed (%)" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="mt-3 text-xs text-slate-300">{result.proposal.explanation}</p>
          </section>

          <div className="atlas-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-white">Proposed Trades ({result.proposal.proposed_trades?.length || 0})</h2>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={verifyCompliance}
                  className="rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-200"
                >
                  Verify with Compliance Gateway
                </button>
                <button
                  type="button"
                  onClick={executeProposal}
                  className="rounded-lg border border-emerald-400/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-semibold text-emerald-200"
                >
                  Execute Approved Proposal
                </button>
              </div>
            </div>

            {complianceRes && (
              <div className="rounded-lg border border-cyan-500/30 bg-[#040916]/70 p-3 text-xs space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-slate-400">Compliance Verdict:</span>
                  <StatusBadge status={complianceRes.outcome} />
                  <span className="text-slate-400">Policy {complianceRes.policy_version}</span>
                </div>
                <div className="text-slate-300">{complianceRes.explanation}</div>
              </div>
            )}

            {execRes && (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                Executed {execRes.transactions?.length || 0} trade(s) · Reconciled: {String(execRes.reconciliation?.reconciled)}
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-slate-400 border-b border-cyan-500/20">
                  <tr>
                    <th scope="col" className="py-2 px-2">Symbol</th>
                    <th scope="col" className="py-2 px-2">Side</th>
                    <th scope="col" className="py-2 px-2 text-right">Quantity</th>
                    <th scope="col" className="py-2 px-2 text-right">Est. Price</th>
                    <th scope="col" className="py-2 px-2 text-right">Gross Amount</th>
                    <th scope="col" className="py-2 px-2 text-right">Est. Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-cyan-500/10">
                  {(result.proposal.proposed_trades || []).map((t: any, i: number) => (
                    <tr key={i}>
                      <td className="py-2 px-2 font-mono text-cyan-300">{t.symbol}</td>
                      <td className={`py-2 px-2 font-semibold ${t.side === 'BUY' ? 'text-emerald-300' : 'text-amber-300'}`}>{t.side}</td>
                      <td className="py-2 px-2 text-right tabular-nums">{t.quantity}</td>
                      <td className="py-2 px-2 text-right tabular-nums">{formatUSD(t.estimated_price)}</td>
                      <td className="py-2 px-2 text-right tabular-nums">{formatUSD(t.gross_amount)}</td>
                      <td className="py-2 px-2 text-right tabular-nums">{formatUSD(t.estimated_cost)}</td>
                    </tr>
                  ))}
                  {result.proposal.proposed_trades?.length === 0 && (
                    <tr><td colSpan={6} className="py-4 text-center text-slate-400">Portfolio already aligned within minimum trade threshold.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
