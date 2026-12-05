import React, { createContext, useContext, useEffect, useState } from 'react'
import { api } from '../services/api'
import type { UserInfo } from '../types'

interface AuthContextValue {
  user: UserInfo | null
  token: string | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('atlas50_token'))
  const [user, setUser] = useState<UserInfo | null>(null)
  const [loading, setLoading] = useState<boolean>(true)

  useEffect(() => {
    async function hydrate() {
      if (!token) {
        setLoading(false)
        return
      }
      try {
        const res = await api.get<UserInfo>('/api/v1/auth/me')
        setUser(res.data)
      } catch {
        localStorage.removeItem('atlas50_token')
        setToken(null)
        setUser(null)
      } finally {
        setLoading(false)
      }
    }
    hydrate()
  }, [token])

  const login = async (username: string, password: string) => {
    const res = await api.post('/api/v1/auth/login', { username, password })
    localStorage.setItem('atlas50_token', res.data.access_token)
    setToken(res.data.access_token)
    setUser(res.data.user)
  }

  const logout = () => {
    localStorage.removeItem('atlas50_token')
    setToken(null)
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, token, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
