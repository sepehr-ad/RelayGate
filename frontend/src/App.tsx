import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import Shell from './components/Shell'
import AuditPage from './pages/AuditPage'
import ClientsPage from './pages/ClientsPage'
import DashboardPage from './pages/DashboardPage'
import LoginPage from './pages/LoginPage'
import ProvidersPage from './pages/ProvidersPage'
import RequestsPage from './pages/RequestsPage'
import RoutesPage from './pages/RoutesPage'
import SecurityPage from './pages/SecurityPage'
import { User } from './types'

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const location = useLocation()
  useEffect(() => {
    api<User>('/api/auth/me').then(setUser).catch(() => setUser(null))
  }, [location.pathname === '/login'])

  if (user === undefined) return <div className="boot-screen"><div className="boot-mark">RG</div><span>Opening secure console…</span></div>
  if (!user && location.pathname !== '/login') return <Navigate to="/login" replace/>
  if (location.pathname === '/login') return user ? <Navigate to="/" replace/> : <LoginPage onLogin={setUser}/>
  if (!user) return null

  return <Shell user={user}>
    <Routes>
      <Route path="/" element={<DashboardPage/>}/>
      <Route path="/providers" element={<ProvidersPage/>}/>
      <Route path="/clients" element={<ClientsPage/>}/>
      <Route path="/routes" element={<RoutesPage/>}/>
      <Route path="/requests" element={<RequestsPage/>}/>
      <Route path="/audit" element={<AuditPage/>}/>
      <Route path="/security" element={<SecurityPage user={user} onUser={setUser}/>}/>
      <Route path="*" element={<Navigate to="/" replace/>}/>
    </Routes>
  </Shell>
}
