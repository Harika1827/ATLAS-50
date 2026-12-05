import { useEffect, useState } from 'react'
import { KpiCard } from '../components/KpiCard'
import { StatusBadge } from '../components/StatusBadge'
import { api } from '../services/api'

export function CompliancePage() {
  const [decisions, setDecisions] = useState<any[]>([])
  const [summary, setSummary] = useState<any>(null)
  const [outcomeFilter, setOutcomeFilter] = useState('')

  const load = async () => {
    const params: any = { limit: 100 }
    if (outcomeFilter) params.outcome = outcomeFilter
    const [dRes, aRes] = await Promise.all([
      api.get('/api/v1/compliance/decisions', { params }),
      api.get('/api/v1/analytics/compliance'),
    ])
    setDecisions(dRes.data.items || [])
    setSummary(aRes.data)
  }

  useEffect(() => {
    load()
  }, [outcomeFilter])

  const counts = summary?.outcome_counts || { ALLOW: 0, REJECT: 0, ESCALATE: 0, PENDING: 0 }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Deterministic Compliance Center</h1>
        <p className="text-sm text-slate-400">12-check pre-trade policy gateway verdicts, policy versioning, and hard constraint violations</p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard label="Allowed (ALLOW)" value={counts.ALLOW} accent="emerald" />
        <KpiCard label="Rejected (REJECT)" value={counts.REJECT} accent="rose" />
        <KpiCard label="Escalated (ESCALATE)" value={counts.ESCALATE} accent="amber" />
        <KpiCard label="Pending (PENDING)" value={counts.PENDING} accent="cyan" />
      </div>

      <div className="atlas-card p-4 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <label htmlFor="comp-filter" className="text-xs text-slate-400">Filter Outcome:</label>
          <select
            id="comp-filter"
            value={outcomeFilter}
            onChange={(e) => setOutcomeFilter(e.target.value)}
            className="rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-1.5 text-sm text-white"
          >
            <option value="">All Outcomes</option>
            <option value="ALLOW">ALLOW</option>
            <option value="REJECT">REJECT</option>
            <option value="ESCALATE">ESCALATE</option>
            <option value="PENDING">PENDING</option>
          </select>
        </div>
        <button type="button" onClick={load} className="text-xs text-cyan-300 hover:underline">
          Refresh
        </button>
      </div>

      <div className="atlas-card p-4">
        <div tabIndex={0} role="region" aria-label="Compliance decisions" className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071126] uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2.5 px-3">Decision ID</th>
                <th scope="col" className="py-2.5 px-3">Proposal</th>
                <th scope="col" className="py-2.5 px-3">Client</th>
                <th scope="col" className="py-2.5 px-3">Policy</th>
                <th scope="col" className="py-2.5 px-3">Outcome</th>
                <th scope="col" className="py-2.5 px-3">Checks Passed</th>
                <th scope="col" className="py-2.5 px-3">Violations / Evidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {decisions.map((d) => (
                <tr key={d.decision_id} className="hover:bg-navy-800/40">
                  <td className="py-2.5 px-3 font-mono text-cyan-300">{d.decision_id}</td>
                  <td className="py-2.5 px-3 font-mono">{d.proposal_id}</td>
                  <td className="py-2.5 px-3">#{d.client_id}</td>
                  <td className="py-2.5 px-3 text-slate-300">{d.policy_version}</td>
                  <td className="py-2.5 px-3"><StatusBadge status={d.outcome} /></td>
                  <td className="py-2.5 px-3 text-emerald-300">{(d.checks_passed || []).length} checks</td>
                  <td className="py-2.5 px-3 text-slate-300 max-w-md">
                    {d.violations?.length > 0
                      ? d.violations.map((v: any) => `${v.check}: ${v.detail}`).join(' | ')
                      : d.explanation}
                  </td>
                </tr>
              ))}
              {decisions.length === 0 && (
                <tr><td colSpan={7} className="py-6 text-center text-slate-400">No compliance decisions recorded yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
