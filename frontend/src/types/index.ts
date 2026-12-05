export type RoleName = 'admin' | 'reviewer' | 'analyst' | 'viewer'

export interface UserInfo {
  id: number
  username: string
  email: string
  full_name: string
  role: RoleName
  is_active: boolean
}

export interface ClientConstraints {
  max_single_asset_exposure: number
  min_liquidity_ratio: number
  max_permitted_drawdown: number
  restricted_assets: string[]
  permitted_assets: string[]
  transaction_cost_preference: string
  tx_cost_bps: number
  rebalancing_threshold: number
  max_transaction_value: number
  target_weights: Record<string, number>
}

export interface ClientSummary {
  id: number
  client_code: string
  name: string
  risk_category: 'CONSERVATIVE' | 'MODERATE' | 'AGGRESSIVE'
  investment_objective: string
  investment_horizon_months: number
  is_active: boolean
  created_at: string
  constraints?: ClientConstraints
  portfolio_value?: number
  cash_balance?: number
  return_pct?: number
}

export interface HoldingItem {
  asset_id: number
  symbol: string
  name: string
  category: string
  quantity: number
  average_cost: number
  market_value: number
  weight: number
  liquidity_score: number
}

export interface ProposalItem {
  proposal_id: string
  client_id: number
  run_id?: string
  objective: string
  solver_status: string
  current_weights: Record<string, number>
  proposed_weights: Record<string, number>
  proposed_trades: Array<{
    symbol: string
    side: string
    quantity: number
    estimated_price: number
    gross_amount: number
    estimated_cost: number
  }>
  expected_return: number
  expected_volatility: number
  estimated_tx_cost: number
  explanation: string
  status: string
  idempotency_key: string
  expires_at: string
  created_at: string
}
