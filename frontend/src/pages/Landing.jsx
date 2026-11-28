import { ArrowRight, BarChart3, Database, GitMerge, ShieldCheck, Users } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../components/charts'
import { Logo, Skeleton } from '../components/ui'
import { fmtInt, fmtPct } from '../lib/format'
import { useAuth, useFetch } from '../lib/hooks'

function Preview() {
  const { data, loading, error } = useFetch('/api/d/demo-sample/overview')
  const health = useFetch('/api/health')
  if (loading) return <Skeleton h={340} />
  if (error || !data?.kpis) {
    const building = health.data?.demo?.building || health.data?.demo?.status === 'processing'
    return (
      <div className="panel flex h-[340px] flex-col items-center justify-center gap-2 px-8 text-center">
        <p className="text-sm font-semibold">{building ? 'Preparing the demo dataset…' : 'The demo preview is not available yet'}</p>
        <p className="text-xs text-muted">{building ? 'First start processes the sample data (about 30 seconds). Reload this page shortly.' : error?.message}</p>
      </div>
    )
  }
  const k = data.kpis
  const trend = data.trend.map((t) => ({ month: t.month, cancel: t.cancel_rate }))
  return (
    <div className="panel overflow-hidden" aria-label="Live preview of the demo dataset">
      <div className="flex items-center justify-between border-b border-line px-5 py-3 text-xs">
        <span className="font-semibold">Subscription sample (demo)</span>
        <span className="chip border-accent/40 bg-accent/10 text-accent">Live from the demo dataset</span>
      </div>
      <div className="grid grid-cols-2 gap-px bg-line sm:grid-cols-4">
        {[['Customers', fmtInt(k.customers)], ['Billing periods', fmtInt(k.periods)], ['Renewal rate', fmtPct(k.renewal.rate)], ['Review queue', fmtInt(k.review_queue)]].map(([l, v]) => (
          <div key={l} className="bg-surface px-4 py-3"><div className="text-[11px] text-muted">{l}</div><div className="text-xl font-extrabold">{v}</div></div>
        ))}
      </div>
      <div className="px-3 pb-3 pt-4">
        <div className="mb-1 px-2 text-xs text-muted">Share of billing periods ending in cancellation, by month</div>
        <div className="h-[200px]" role="img" aria-label="Line chart of monthly cancellation rate">
          <ResponsiveContainer>
            <AreaChart data={trend} margin={{ left: -10, right: 8, top: 6 }}>
              <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#14B8A6" stopOpacity=".45" /><stop offset="100%" stopColor="#14B8A6" stopOpacity="0" /></linearGradient></defs>
              <CartesianGrid stroke="#22314A" vertical={false} />
              <XAxis dataKey="month" tickLine={false} axisLine={false} interval={5} />
              <YAxis tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} tickLine={false} axisLine={false} width={44} />
              <Tooltip content={<ChartTip fmt={(v) => fmtPct(v)} />} />
              <Area type="monotone" dataKey="cancel" name="Cancellation rate" stroke="#14B8A6" strokeWidth={2} fill="url(#g)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}

function Reality() {
  const { data } = useFetch('/api/d/demo-sample/quality')
  const t = data?.report?.tables
  if (!t) return null
  const items = [
    [fmtInt(t.customers?.duplicate_records_merged), 'duplicate customer records merged into the earliest ID'],
    [fmtInt(t.contracts?.exact_duplicates_merged), 'duplicate subscription rows merged'],
    [fmtInt(data.report.quarantine_total), 'records quarantined with a reason instead of being silently dropped'],
    [fmtInt(data.report.corrections?.length), 'distinct corrections logged with before / after examples'],
  ]
  return (
    <div className="mt-10 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
      {items.map(([n, l]) => (
        <div key={l} className="bg-surface px-5 py-4"><div className="text-2xl font-extrabold text-accent">{n}</div><p className="mt-1 text-xs leading-relaxed text-muted">{l}</p></div>
      ))}
    </div>
  )
}

export default function Landing() {
  const { user } = useAuth()
  const nav = useNavigate()
  const features = [
    [GitMerge, 'Reconcile messy records', 'Duplicate customers, inconsistent IDs, mixed date formats and orphaned invoices are corrected and logged, never silently dropped.'],
    [BarChart3, 'Compare renewal cohorts', 'Retention by start quarter and plan, with sample sizes and confidence intervals so small groups are never over-read.'],
    [Users, 'Engagement and support signals', 'Usage, activity recency and ticket patterns for renewed versus cancelled subscriptions, with careful wording about association.'],
    [ShieldCheck, 'Transparent review groups', 'Rule-based groups with plain-language reasons, measured only on information available before each decision date. Never presented as certainty.'],
  ]
  return (
    <div className="min-h-full">
      <header className="mx-auto flex max-w-7xl items-center justify-between px-5 py-5">
        <Logo />
        <nav className="flex items-center gap-1.5 text-sm" aria-label="Primary">
          <a href="#capabilities" className="btn-ghost hidden sm:inline-flex">Capabilities</a>
          <a href="#how" className="btn-ghost hidden sm:inline-flex">How it works</a>
          {user ? <Link to="/app" className="btn-secondary">My workspace</Link> : (<><Link to="/login" className="btn-ghost">Log in</Link><Link to="/register" className="btn-secondary">Create account</Link></>)}
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-7xl items-center gap-10 px-5 pb-16 pt-8 lg:grid-cols-[1.02fr_1fr] lg:pt-14">
          <div>
            <h1 className="max-w-xl text-4xl font-extrabold leading-[1.08] tracking-tight sm:text-5xl">Understand engagement. Investigate churn. Improve retention.</h1>
            <p className="mt-5 max-w-lg text-base leading-relaxed text-muted">
              Subscope reconciles subscription, billing, usage and support records into one trustworthy view of who renews and who cancels, then explains the patterns
              behind it without pretending to predict the future.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <button className="btn-primary !px-6 !py-3 text-[15px]" onClick={() => nav('/d/demo-sample')}>Explore Live Demo <ArrowRight className="h-4 w-4" /></button>
              {!user && <Link to="/login" className="btn-secondary !px-5 !py-3">Log in</Link>}
              {!user && <Link to="/register" className="btn-ghost !px-4 !py-3">Create account</Link>}
            </div>
            <p className="mt-4 text-xs text-muted">No sign-up needed for the demo. Sign in only to upload your own CSV files into a private workspace.</p>
          </div>
          <Preview />
        </section>

        <section id="capabilities" className="mx-auto max-w-7xl px-5 py-14">
          <h2 className="max-w-2xl text-2xl font-extrabold tracking-tight">Built to answer one question honestly: what separates renewals from cancellations?</h2>
          <div className="mt-8 grid gap-4 md:grid-cols-2">
            {features.map(([I, t, d]) => (
              <div key={t} className="panel flex gap-4 p-5">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent"><I className="h-5 w-5" aria-hidden /></div>
                <div><h3 className="font-bold">{t}</h3><p className="mt-1 text-sm leading-relaxed text-muted">{d}</p></div>
              </div>
            ))}
          </div>
        </section>

        <section id="how" className="mx-auto max-w-7xl px-5 pb-20">
          <div className="panel p-6 sm:p-8">
            <div className="flex items-start gap-3"><Database className="mt-1 h-5 w-5 text-blue" aria-hidden />
              <div>
                <h2 className="text-xl font-extrabold tracking-tight">What the demo dataset needed before it could be trusted</h2>
                <p className="mt-1 max-w-2xl text-sm text-muted">The numbers below are read live from the data-quality log of the bundled sample, not written by hand.</p>
              </div>
            </div>
            <Reality />
          </div>
        </section>
      </main>
      <footer className="border-t border-line py-6 text-center text-xs text-muted">Subscope · Subscription churn and engagement investigation</footer>
    </div>
  )
}
