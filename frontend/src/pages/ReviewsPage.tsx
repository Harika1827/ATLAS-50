import { useEffect, useState } from 'react'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatPct } from '../services/api'

export function ReviewsPage() {
  const [data, setData] = useState<{ pending_count: number; pending: any[]; history: any[] }>({
    pending_count: 0,
    pending: [],
    history: [],
  })
  const [comments, setComments] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const load = async () => {
    const res = await api.get('/api/v1/reviews/pending')
    setData(res.data)
  }

  useEffect(() => {
    load()
  }, [])

  const decide = async (proposalId: string, action: 'approve' | 'reject') => {
    setMsg(null)
    setErr(null)
    const comment = (comments[proposalId] || '').trim() || `Reviewer ${action}d via Human Review Center`
    try {
      const res = await api.post(`/api/v1/reviews/${proposalId}/${action}`, {
        comment,
        execute_immediately: action === 'approve',
      })
      setMsg(`Proposal ${proposalId} ${action}d (status: ${res.data.proposal_status}).`)
      await load()
    } catch (e: any) {
      setErr(e.response?.data?.detail?.message || e.response?.data?.detail || `Failed to ${action} proposal.`)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Human Review Center ({data.pending_count} Pending)</h1>
        <p className="text-sm text-slate-400">Human-in-the-loop governance for escalated proposals; hard policy violations remain strictly non-overridable</p>
      </div>

      {msg && <div className="atlas-card p-3 border-emerald-500/40 text-emerald-300 text-xs">{msg}</div>}
      {err && <div role="alert" className="atlas-card p-3 border-rose-500/40 text-rose-300 text-xs">{String(err)}</div>}

      <div className="space-y-4">
        {data.pending.map((item) => {
          const p = item.proposal
          return (
            <div key={p.proposal_id} className="atlas-card p-5 space-y-3 border-amber-500/30">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono text-sm font-bold text-cyan-300">{p.proposal_id}</span>
                  <span className="ml-3 text-sm text-white">
                    {item.client?.client_code} — {item.client?.name} ({item.client?.risk_category})
                  </span>
                </div>
                <StatusBadge status={p.status} />
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs bg-[#040916]/70 p-3 rounded-lg">
                <div>
                  <div className="text-slate-400">Client Restrictions</div>
                  <div className="text-white">Restricted: {(item.client?.restricted_assets || []).join(', ') || 'None'}</div>
                  <div className="text-slate-300">Max Single Asset: {formatPct(item.client?.max_single_asset_exposure)}</div>
                </div>
                <div>
                  <div className="text-slate-400">Risk Analysis</div>
                  {item.risk_assessment ? (
                    <div className="text-white">
                      Vol: {formatPct(item.risk_assessment.volatility)} · VaR95: {formatPct(item.risk_assessment.var_95)} · {item.risk_assessment.alert_level}
                    </div>
                  ) : (
                    <div className="text-slate-400">No risk snapshot linked</div>
                  )}
                </div>
                <div>
                  <div className="text-slate-400">Compliance Trigger</div>
                  <div className="text-amber-200">{item.compliance_decision?.explanation}</div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <input
                  type="text"
                  aria-label={`Reviewer comment for ${p.proposal_id}`}
                  placeholder="Enter reviewer rationale..."
                  value={comments[p.proposal_id] || ''}
                  onChange={(e) => setComments({ ...comments, [p.proposal_id]: e.target.value })}
                  className="flex-1 min-w-[220px] rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => decide(p.proposal_id, 'approve')}
                  className="rounded-lg bg-emerald-500 hover:bg-emerald-400 text-[#040916] font-semibold px-4 py-2 text-xs"
                >
                  Approve & Execute
                </button>
                <button
                  type="button"
                  onClick={() => decide(p.proposal_id, 'reject')}
                  className="rounded-lg border border-rose-400/40 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-200"
                >
                  Reject
                </button>
              </div>
            </div>
          )
        })}
        {data.pending.length === 0 && (
          <div className="atlas-card p-6 text-sm text-slate-400">No escalated proposals currently awaiting human review.</div>
        )}
      </div>

      <section className="atlas-card p-4">
        <h2 className="text-base font-semibold text-white mb-3">Historical Reviewer Decisions</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2 px-3">Review ID</th>
                <th scope="col" className="py-2 px-3">Proposal</th>
                <th scope="col" className="py-2 px-3">Action</th>
                <th scope="col" className="py-2 px-3">Comment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {data.history.map((h) => (
                <tr key={h.review_id}>
                  <td className="py-2 px-3 font-mono text-cyan-300">{h.review_id}</td>
                  <td className="py-2 px-3 font-mono">{h.proposal_id}</td>
                  <td className="py-2 px-3"><StatusBadge status={h.action} /></td>
                  <td className="py-2 px-3 text-slate-300">{h.comment}</td>
                </tr>
              ))}
              {data.history.length === 0 && (
                <tr><td colSpan={4} className="py-4 text-center text-slate-400">No historical reviews yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
