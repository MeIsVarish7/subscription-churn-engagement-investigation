import { Activity, Database, DatabaseZap, Download, Grid3x3, LayoutDashboard, LifeBuoy, LogOut, Menu, ShieldAlert, Users, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import FilterBar from '../components/FilterBar'
import { Badge, ErrorState, Loading, Logo } from '../components/ui'
import { api, filterQuery } from '../lib/api'
import { DashContext, useAuth, useFetch } from '../lib/hooks'
import Overview from './dash/Overview'
import Cohorts from './dash/Cohorts'
import Engagement from './dash/Engagement'
import Support from './dash/Support'
import Risk from './dash/Risk'
import Explorer from './dash/Explorer'
import Quality from './dash/Quality'
import Exports from './dash/Exports'

const NAV = [
  ['', 'Overview', LayoutDashboard], ['cohorts', 'Cohort Analysis', Grid3x3], ['engagement', 'Engagement Analysis', Activity],
  ['support', 'Support Analysis', LifeBuoy], ['risk', 'Risk Review', ShieldAlert], ['explorer', 'Customer Explorer', Users],
  ['quality', 'Data Quality', DatabaseZap], ['exports', 'Exports', Download],
]

export function ModeBadge({ mode }) {
  if (!mode) return null
  const m = mode.mode
  const color = m === 'mongodb' ? '#22C55E' : m === 'sqlite-fallback' ? '#F59E0B' : '#3B82F6'
  const short = m === 'mongodb' ? 'MongoDB (primary)' : m === 'sqlite-fallback' ? 'Verified local fallback' : 'Local SQLite mode'
  return <Badge color={color} title={mode.label}>{short}</Badge>
}

export default function DashboardLayout() {
  const { dsId } = useParams()
  const { user, setUser } = useAuth()
  const nav = useNavigate()
  const storageKey = `subscope.filters.${dsId}`
  const [filters, setFiltersState] = useState(() => { try { return JSON.parse(sessionStorage.getItem(storageKey) || '{}') } catch { return {} } })
  const [menu, setMenu] = useState(false)
  const setFilters = (f) => { setFiltersState(f); try { sessionStorage.setItem(storageKey, JSON.stringify(f)) } catch { /* ignore */ } }
  const ds = useFetch(`/api/datasets/${dsId}`)
  const opts = useFetch(`/api/d/${dsId}/filters`)
  const [counts, setCounts] = useState({})
  const qs = useMemo(() => filterQuery(filters), [filters])
  useEffect(() => setMenu(false), [dsId])

  const logout = async () => { await api.post('/api/auth/logout'); setUser(null); nav('/') }
  const ctx = { dsId, filters, setFilters, qs, ds: ds.data, mode: opts.data?.mode, options: opts.data, setCounts }

  if (ds.loading) return <div className="p-8"><Loading rows={1} /></div>
  if (ds.error) return (
    <div className="mx-auto max-w-lg p-8"><ErrorState error={{ message: ds.error.status === 404 ? 'This dataset does not exist or you do not have access to it.' : ds.error.message }} />
      <div className="mt-4 text-center"><Link className="btn-secondary" to="/">Back to start</Link></div></div>
  )
  const d = ds.data
  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="px-5 py-5"><Link to="/" aria-label="Subscope home"><Logo /></Link></div>
      <div className="mx-3 rounded-lg border border-line bg-raised/60 p-3">
        <div className="flex items-center gap-2 text-[11px] font-semibold text-muted"><Database className="h-3.5 w-3.5" /> Active dataset</div>
        <div className="mt-1 truncate text-sm font-bold" title={d.name}>{d.name}</div>
        <div className="mt-1 text-[11px] text-muted">{d.read_only ? 'Shared demo · read-only' : 'Private dataset'}{d.as_of ? ` · data to ${d.as_of}` : ''}</div>
        <div className="mt-2.5"><ModeBadge mode={opts.data?.mode} /></div>
        {opts.data?.mode?.degraded && <p className="mt-2 text-[11px] leading-snug text-warn">{opts.data.mode.label}</p>}
      </div>
      <nav className="mt-4 flex-1 space-y-0.5 overflow-y-auto px-3" aria-label="Dashboard sections">
        {NAV.map(([to, text, I]) => (
          <NavLink key={to} to={to ? `/d/${dsId}/${to}` : `/d/${dsId}`} end={!to}
            className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-semibold transition-colors ${isActive ? 'bg-accent/12 text-accent' : 'text-muted hover:bg-raised hover:text-ink'}`}>
            <I className="h-[18px] w-[18px]" aria-hidden /> {text}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-line p-3">
        {user ? (
          <div className="space-y-1">
            <div className="px-3 py-1 text-xs"><div className="font-bold">{user.name}</div><div className="truncate text-muted">{user.email}</div></div>
            <Link to="/app" className="btn-ghost w-full !justify-start"><Database className="h-4 w-4" /> My workspace</Link>
            <button className="btn-ghost w-full !justify-start" onClick={logout}><LogOut className="h-4 w-4" /> Log out</button>
          </div>
        ) : (
          <div className="space-y-1.5"><Link to="/login" className="btn-secondary w-full">Log in</Link><Link to="/register" className="btn-ghost w-full">Create account</Link></div>
        )}
      </div>
    </div>
  )
  return (
    <DashContext.Provider value={ctx}>
      <div className="flex h-full">
        <aside className="hidden w-[264px] shrink-0 border-r border-line bg-surface lg:block">{sidebar}</aside>
        {menu && (<div className="fixed inset-0 z-40 lg:hidden"><button className="absolute inset-0 bg-black/60" aria-label="Close menu" onClick={() => setMenu(false)} /><aside className="enter relative h-full w-[280px] border-r border-line bg-surface">{sidebar}</aside></div>)}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center gap-3 border-b border-line px-4 py-3 lg:hidden">
            <button className="btn-ghost !p-2" onClick={() => setMenu(!menu)} aria-label="Open navigation">{menu ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</button>
            <Logo size={24} /><span className="ml-auto"><ModeBadge mode={opts.data?.mode} /></span>
          </div>
          <FilterBar filters={filters} setFilters={setFilters} options={opts.data} total={counts.total} shown={counts.shown} />
          <main className="min-h-0 flex-1 overflow-y-auto px-5 py-6 lg:px-8" id="main">
            <div className="mx-auto max-w-[1280px]">
              <Routes>
                <Route index element={<Overview />} />
                <Route path="cohorts" element={<Cohorts />} />
                <Route path="engagement" element={<Engagement />} />
                <Route path="support" element={<Support />} />
                <Route path="risk" element={<Risk />} />
                <Route path="explorer" element={<Explorer />} />
                <Route path="quality" element={<Quality />} />
                <Route path="exports" element={<Exports />} />
              </Routes>
            </div>
          </main>
        </div>
      </div>
    </DashContext.Provider>
  )
}
