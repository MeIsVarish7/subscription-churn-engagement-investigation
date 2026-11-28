import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/hooks'
import { Logo, Notice } from '../components/ui'

export default function AuthPage({ mode }) {
  const reg = mode === 'register'
  const nav = useNavigate()
  const loc = useLocation()
  const { refresh } = useAuth()
  const [f, setF] = useState({ name: '', email: '', password: '', confirm: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setErr('')
    if (reg) {
      if (f.password.length < 8) return setErr('Use a password of at least 8 characters.')
      if (f.password !== f.confirm) return setErr('The two passwords do not match.')
    }
    setBusy(true)
    try {
      await api.post(`/api/auth/${reg ? 'register' : 'login'}`, { name: f.name, email: f.email, password: f.password })
      await refresh()
      nav(loc.state?.from || '/app', { replace: true })
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="grid min-h-full lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden flex-col justify-between overflow-hidden border-r border-line bg-surface p-10 lg:flex">
        <Link to="/" aria-label="Subscope home"><Logo /></Link>
        <div className="relative z-10 max-w-md">
          <h2 className="text-3xl font-extrabold leading-tight tracking-tight">Every number traces back to a record you can inspect.</h2>
          <p className="mt-4 text-sm leading-relaxed text-muted">Upload your own subscription, billing, usage and ticket files into a private workspace. Subscope reconciles them, logs every correction, and gives you the same dashboard as the shared demo.</p>
          <ul className="mt-8 space-y-3 text-sm text-muted">
            <li className="flex gap-2.5"><span className="mt-2 h-1.5 w-1.5 rounded-full bg-accent" />Private by default: other users can never open your datasets.</li>
            <li className="flex gap-2.5"><span className="mt-2 h-1.5 w-1.5 rounded-full bg-accent" />Unmatched or invalid rows are quarantined with a reason, not deleted.</li>
            <li className="flex gap-2.5"><span className="mt-2 h-1.5 w-1.5 rounded-full bg-accent" />Review groups are explained, rule-based and never presented as certainty.</li>
          </ul>
        </div>
        <svg className="pointer-events-none absolute -bottom-24 -right-24 opacity-30" width="420" height="420" viewBox="0 0 420 420" aria-hidden><circle cx="210" cy="210" r="160" fill="none" stroke="#14B8A6" strokeWidth="26" /><circle cx="210" cy="210" r="70" fill="none" stroke="#3B82F6" strokeWidth="14" /></svg>
        <p className="relative z-10 text-xs text-muted">Just looking? <Link className="text-accent underline-offset-2 hover:underline" to="/d/demo-sample">Explore the live demo</Link> without an account.</p>
      </aside>
      <main className="flex items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm" noValidate>
          <div className="mb-8 lg:hidden"><Logo /></div>
          <h1 className="text-2xl font-extrabold tracking-tight">{reg ? 'Create your account' : 'Welcome back'}</h1>
          <p className="mt-1.5 text-sm text-muted">{reg ? 'A private workspace for your own datasets.' : 'Sign in to open your workspace.'}</p>
          <div className="mt-7 space-y-4">
            {reg && (<div><label htmlFor="name" className="mb-1.5 block text-xs font-semibold text-muted">Name</label><input id="name" className="input" autoComplete="name" value={f.name} onChange={set('name')} required /></div>)}
            <div><label htmlFor="email" className="mb-1.5 block text-xs font-semibold text-muted">Email</label><input id="email" type="email" className="input" autoComplete="email" value={f.email} onChange={set('email')} required /></div>
            <div><label htmlFor="pw" className="mb-1.5 block text-xs font-semibold text-muted">Password</label><input id="pw" type="password" className="input" autoComplete={reg ? 'new-password' : 'current-password'} value={f.password} onChange={set('password')} required />
              {reg && <p className="mt-1 text-[11px] text-muted">At least 8 characters.</p>}</div>
            {reg && (<div><label htmlFor="pw2" className="mb-1.5 block text-xs font-semibold text-muted">Confirm password</label><input id="pw2" type="password" className="input" autoComplete="new-password" value={f.confirm} onChange={set('confirm')} required /></div>)}
          </div>
          {err && <div className="mt-4"><Notice tone="danger">{err}</Notice></div>}
          <button className="btn-primary mt-6 w-full !py-3" disabled={busy}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{reg ? 'Create account' : 'Log in'}</button>
          <p className="mt-5 text-center text-sm text-muted">
            {reg ? <>Already have an account? <Link to="/login" className="font-semibold text-accent hover:underline">Log in</Link></> : <>New to Subscope? <Link to="/register" className="font-semibold text-accent hover:underline">Create an account</Link></>}
          </p>
        </form>
      </main>
    </div>
  )
}
