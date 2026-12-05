import { useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { StatusBadge } from '../components/StatusBadge'
import { api } from '../services/api'

export function AuditPage() {
  const [logs, setLogs] = useState<any[]>([])
  const [verifyRes, setVerifyRes] = useState<any>(null)

  const load = async () => {
    const res = await api.get('/api/v1/audit', { params: { limit: 150 } })
    setLogs(res.data.items || [])
  }

  useEffect(() => {
    load()
  }, [])

  const verifyChain = async () => {
    const res = await api.post('/api/v1/audit/verify')
    setVerifyRes(res.data)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Tamper-Evident Audit Explorer</h1>
          <p className="text-sm text-slate-400">Append-only SHA-256 hash-chained ledger of every signal, proposal, compliance check, and execution</p>
        </div>
        <button
          type="button"
          onClick={verifyChain}
          className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold px-4 py-2 text-sm"
        >
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          <span>Verify SHA-256 Hash Chain</span>
        </button>
      </div>

      {verifyRes && (
        <div className={`atlas-card p-4 text-sm ${verifyRes.valid ? 'border-emerald-500/40 text-emerald-200' : 'border-rose-500/40 text-rose-200'}`}>
          Chain Verification: <strong>{verifyRes.valid ? 'VALID INTEGRITY' : 'TAMPERING DETECTED'}</strong> · Checked {verifyRes.checked_records} record(s)
          {verifyRes.reason && ` · ${verifyRes.reason}`}
        </div>
      )}

      <div className="atlas-card p-4">
        <div tabIndex={0} role="region" aria-label="SHA-256 Audit Ledger" className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071126] uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2.5 px-3">Seq</th>
                <th scope="col" className="py-2.5 px-3">Event Type</th>
                <th scope="col" className="py-2.5 px-3">Actor</th>
                <th scope="col" className="py-2.5 px-3">Decision</th>
                <th scope="col" className="py-2.5 px-3">Client / Proposal</th>
                <th scope="col" className="py-2.5 px-3">Policy</th>
                <th scope="col" className="py-2.5 px-3">SHA-256 Hash (Prefix)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {logs.map((l) => (
                <tr key={l.record_id} className="hover:bg-navy-800/40">
                  <td className="py-2 px-3 font-mono text-cyan-300">#{l.sequence_number}</td>
                  <td className="py-2 px-3 font-semibold text-white">{l.event_type}</td>
                  <td className="py-2 px-3 text-slate-300">{l.actor}</td>
                  <td className="py-2 px-3"><StatusBadge status={l.decision} /></td>
                  <td className="py-2 px-3 font-mono text-slate-300">
                    {l.client_id ? `CL#${l.client_id}` : '-'} {l.proposal_id ? `/ ${l.proposal_id}` : ''}
                  </td>
                  <td className="py-2 px-3 text-slate-400">{l.policy_version}</td>
                  <td className="py-2 px-3 font-mono text-cyan-200">{l.current_hash.slice(0, 18)}...</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
