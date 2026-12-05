import { useEffect, useState } from 'react'
import { StatusBadge } from '../components/StatusBadge'
import { api, formatUSD } from '../services/api'

export function TransactionsPage() {
  const [txs, setTxs] = useState<any[]>([])
  const [side, setSide] = useState('')

  const load = async () => {
    const params: any = { limit: 100 }
    if (side) params.side = side
    const res = await api.get('/api/v1/transactions', { params })
    setTxs(res.data.items || [])
  }

  useEffect(() => {
    load()
  }, [side])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Simulated Transaction Center</h1>
          <p className="text-sm text-slate-400">Atomic execution ledger with authorization linkage and idempotency keys</p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="tx-side" className="text-xs text-slate-400">Side:</label>
          <select
            id="tx-side"
            value={side}
            onChange={(e) => setSide(e.target.value)}
            className="rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-1.5 text-sm text-white"
          >
            <option value="">All</option>
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
          </select>
        </div>
      </div>

      <div className="atlas-card p-4">
        <div tabIndex={0} role="region" aria-label="Transaction ledger" className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#071126] uppercase text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th scope="col" className="py-2.5 px-3">Transaction ID</th>
                <th scope="col" className="py-2.5 px-3">Client</th>
                <th scope="col" className="py-2.5 px-3">Asset</th>
                <th scope="col" className="py-2.5 px-3">Side</th>
                <th scope="col" className="py-2.5 px-3 text-right">Qty</th>
                <th scope="col" className="py-2.5 px-3 text-right">Exec Price</th>
                <th scope="col" className="py-2.5 px-3 text-right">Tx Cost</th>
                <th scope="col" className="py-2.5 px-3">Authorization</th>
                <th scope="col" className="py-2.5 px-3">Idempotency</th>
                <th scope="col" className="py-2.5 px-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cyan-500/10">
              {txs.map((t) => (
                <tr key={t.transaction_id} className="hover:bg-navy-800/40">
                  <td className="py-2.5 px-3 font-mono text-cyan-300">{t.transaction_id}</td>
                  <td className="py-2.5 px-3">#{t.client_id}</td>
                  <td className="py-2.5 px-3 font-mono text-white">{t.asset_symbol || t.asset_id}</td>
                  <td className={`py-2.5 px-3 font-semibold ${t.side === 'BUY' ? 'text-emerald-300' : 'text-amber-300'}`}>{t.side}</td>
                  <td className="py-2.5 px-3 text-right tabular-nums">{Number(t.quantity).toFixed(4)}</td>
                  <td className="py-2.5 px-3 text-right tabular-nums">{formatUSD(t.execution_price)}</td>
                  <td className="py-2.5 px-3 text-right tabular-nums">{formatUSD(t.transaction_cost)}</td>
                  <td className="py-2.5 px-3 font-mono text-slate-300">{t.authorization_id}</td>
                  <td className="py-2.5 px-3 font-mono text-slate-400">{t.idempotency_key}</td>
                  <td className="py-2.5 px-3"><StatusBadge status={t.status} /></td>
                </tr>
              ))}
              {txs.length === 0 && (
                <tr><td colSpan={10} className="py-6 text-center text-slate-400">No simulated transactions executed yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
