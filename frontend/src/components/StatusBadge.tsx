import { AlertTriangle, CheckCircle2, Clock, ShieldAlert, XCircle } from 'lucide-react'

interface StatusBadgeProps {
  status: string
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const s = (status || 'UNKNOWN').toUpperCase()
  if (['ALLOW', 'COMPLETED', 'EXECUTED', 'HEALTHY', 'LOW', 'APPROVE', 'APPROVED', 'OPTIMAL', 'RUNNING'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{s}</span>
      </span>
    )
  }
  if (['REJECT', 'REJECTED', 'FAILED', 'CRITICAL', 'DOWN'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-400/30 bg-rose-500/10 px-2.5 py-0.5 text-xs font-medium text-rose-300">
        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{s}</span>
      </span>
    )
  }
  if (['ESCALATE', 'ESCALATED', 'AWAITING_REVIEW', 'HIGH', 'DEGRADED'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-300">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{s}</span>
      </span>
    )
  }
  if (['MEDIUM', 'PENDING', 'PAUSED', 'DRY_RUN'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-0.5 text-xs font-medium text-cyan-300">
        <Clock className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{s}</span>
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-500/40 bg-slate-700/30 px-2.5 py-0.5 text-xs font-medium text-slate-300">
      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
      <span>{s}</span>
    </span>
  )
}
