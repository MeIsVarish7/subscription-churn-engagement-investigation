import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './lib/api'
import { AuthContext, useAuth } from './lib/hooks'
import Landing from './pages/Landing'
import AuthPage from './pages/AuthPage'
import Workspace from './pages/Workspace'
import DashboardLayout from './pages/DashboardLayout'
import { Loader2 } from 'lucide-react'

function Protected({ children }) {
  const { user, ready } = useAuth()
  const loc = useLocation()
  if (!ready) return <div className="flex h-full items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-accent" aria-label="Loading" /></div>
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  return children
}

export default function App() {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const refresh = useCallback(() => api.get('/api/auth/me').then((r) => setUser(r.user)).catch(() => setUser(null)).finally(() => setReady(true)), [])
  useEffect(() => { refresh() }, [refresh])
  return (
    <AuthContext.Provider value={{ user, ready, refresh, setUser }}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/register" element={<AuthPage mode="register" />} />
        <Route path="/app" element={<Protected><Workspace /></Protected>} />
        <Route path="/d/:dsId/*" element={ready ? <DashboardLayout /> : null} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthContext.Provider>
  )
}
