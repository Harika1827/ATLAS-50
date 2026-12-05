import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { AppLayout } from './layouts/AppLayout'
import { AgentsPage } from './pages/AgentsPage'
import { AuditPage } from './pages/AuditPage'
import { ClientsPage } from './pages/ClientsPage'
import { CompliancePage } from './pages/CompliancePage'
import { LoginPage } from './pages/LoginPage'
import { MarketPage } from './pages/MarketPage'
import { OptimizationPage } from './pages/OptimizationPage'
import { OverviewPage } from './pages/OverviewPage'
import { ReviewsPage } from './pages/ReviewsPage'
import { RiskPage } from './pages/RiskPage'
import { SystemHealthPage } from './pages/SystemHealthPage'
import { TransactionsPage } from './pages/TransactionsPage'

function AppRoutes() {
  const { user, loading } = useAuth()

  if (loading) {
    return (
      <div className="min-h-screen bg-[#040916] text-slate-300 flex items-center justify-center">
        Verifying session...
      </div>
    )
  }

  if (!user) {
    return <LoginPage />
  }

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/clients" element={<ClientsPage />} />
        <Route path="/market" element={<MarketPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/optimization" element={<OptimizationPage />} />
        <Route path="/risk" element={<RiskPage />} />
        <Route path="/compliance" element={<CompliancePage />} />
        <Route path="/transactions" element={<TransactionsPage />} />
        <Route path="/reviews" element={<ReviewsPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="/system" element={<SystemHealthPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  )
}
