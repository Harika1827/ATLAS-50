import axios from 'axios'

const baseURL = import.meta.env.VITE_API_URL || ''

export const api = axios.create({
  baseURL,
  timeout: 30000,
})

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('atlas50_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

export function formatUSD(val: number | string | null | undefined): string {
  const num = Number(val ?? 0)
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 2,
  }).format(num)
}

export function formatPct(val: number | string | null | undefined, isAlreadyPct = false): string {
  const num = Number(val ?? 0)
  const pct = isAlreadyPct ? num : num * 100
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`
}
