import React, { useState } from 'react'
import { Lock, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const DEMO_ACCOUNTS = [
  { label: 'Admin', user: 'admin', pass: 'AtlasAdmin!2026', desc: 'Full simulation, client CRUD & execution' },
  { label: 'Reviewer', user: 'reviewer', pass: 'AtlasReview!2026', desc: 'Approve/reject escalated proposals' },
  { label: 'Analyst', user: 'analyst', pass: 'AtlasAnalyst!2026', desc: 'Run optimization, risk & multi-agent' },
  { label: 'Viewer', user: 'viewer', pass: 'AtlasViewer!2026', desc: 'Read-only audit & executive view' },
]

export function LoginPage() {
  const { login } = useAuth()
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('AtlasAdmin!2026')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(username, password)
    } catch {
      setError('Invalid credentials or backend unreachable.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="min-h-screen bg-[#040916] flex items-center justify-center p-4">
      <div className="w-full max-w-md atlas-card p-6 sm:p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="h-11 w-11 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center">
            <ShieldCheck className="h-6 w-6 text-cyan-300" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white tracking-wide">ATLAS-50</h1>
            <p className="text-xs text-slate-400">Institutional Portfolio & Compliance Platform</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-username" className="block text-xs font-medium text-slate-300 mb-1">
              Username
            </label>
            <input
              id="login-username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label htmlFor="login-password" className="block text-xs font-medium text-slate-300 mb-1">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg bg-[#040916] border border-cyan-500/30 px-3 py-2 text-sm text-white"
            />
          </div>

          {error && (
            <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-[#040916] font-semibold py-2.5 text-sm transition-colors disabled:opacity-50"
          >
            <Lock className="h-4 w-4" aria-hidden="true" />
            <span>{submitting ? 'Authenticating...' : 'Sign In to Control Plane'}</span>
          </button>
        </form>

        <div className="mt-6 pt-5 border-t border-cyan-500/15">
          <div className="text-xs font-medium text-slate-400 mb-2">Local Seeded RBAC Profiles</div>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.user}
                type="button"
                onClick={() => {
                  setUsername(acc.user)
                  setPassword(acc.pass)
                }}
                className="text-left rounded-lg border border-cyan-500/20 bg-[#040916]/70 hover:border-cyan-400/50 p-2 transition-colors"
              >
                <div className="text-xs font-semibold text-cyan-300">{acc.label}</div>
                <div className="text-[11px] text-slate-400 truncate">{acc.desc}</div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </main>
  )
}
