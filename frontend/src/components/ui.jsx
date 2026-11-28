import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Info, Inbox, Loader2, RefreshCw, X } from 'lucide-react'
import { useEffect } from 'react'
import { fmtInt, label, OUTCOME_COLOR, RISK_COLOR } from '../lib/format'

export function Card({ title, subtitle, action, children, className = '', pad = true }) {
  return (
    <section className={`panel ${className}`}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 px-5 pt-4">
          <div>
            {title && <h3 className="text-[15px] font-bold tracking-tight">{title}</h3>}
            {subtitle && <p className="mt-0.5 text-xs leading-relaxed text-muted">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={pad ? 'px-5 pb-5 pt-3' : ''}>{children}</div>
    </section>
  )
}

export function Kpi({ label: l, value, sub, tone, hint }) {
  const t = tone === 'danger' ? 'text-danger' : tone === 'warn' ? 'text-warn' : tone === 'accent' ? 'text-accent' : 'text-ink'
  return (
    <div className="panel px-5 py-4" title={hint}>
      <div className="text-xs font-semibold text-muted">{l}</div>
      <div className={`mt-1.5 text-[28px] font-extrabold leading-none tracking-tight ${t}`}>{value}</div>
      {sub && <div className="mt-2 text-xs leading-snug text-muted">{sub}</div>}
    </div>
  )
}

export function Badge({ children, color = '#94A3B8', title }) {
  return (
    <span title={title} className="chip" style={{ borderColor: color + '66', color, background: color + '14' }}>
      {children}
    </span>
  )
}
export const RiskBadge = ({ g }) => <Badge color={RISK_COLOR[g] || '#94A3B8'}>{label(g)}</Badge>
export const OutcomeBadge = ({ o }) => <Badge color={OUTCOME_COLOR[o] || '#94A3B8'}>{label(o)}</Badge>

export function NFlag({ flag, n }) {
  if (flag === 'insufficient') return <Badge color="#F59E0B" title="Fewer than 30 records: rate is not reliable">n={fmtInt(n)} · too few</Badge>
  if (flag === 'caution') return <Badge color="#94A3B8" title="Fewer than 100 records: interpret with caution">n={fmtInt(n)} · small</Badge>
  return null
}

export function Skeleton({ h = 120, className = '' }) {
  return <div className={`skeleton ${className}`} style={{ height: h }} aria-hidden="true" />
}

export function Loading({ rows = 3 }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-4">
      <p className="text-xs text-muted">Loading from the database… the first view after a restart can take a few seconds.</p>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={96} />)}</div>
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} h={220} />)}
    </div>
  )
}

export function ErrorState({ error, onRetry }) {
  return (
    <div role="alert" className="panel flex flex-col items-center gap-3 px-6 py-12 text-center">
      <AlertTriangle className="h-8 w-8 text-warn" aria-hidden />
      <h3 className="text-base font-bold">We couldn't load this view</h3>
      <p className="max-w-md text-sm text-muted">{error?.message || 'Unexpected error.'}</p>
      {onRetry && <button className="btn-secondary" onClick={onRetry}><RefreshCw className="h-4 w-4" /> Try again</button>}
    </div>
  )
}

export function Empty({ title = 'No records match', text = 'Try widening or clearing the filters.', action }) {
  return (
    <div className="panel flex flex-col items-center gap-3 px-6 py-14 text-center">
      <Inbox className="h-8 w-8 text-muted" aria-hidden />
      <h3 className="text-base font-bold">{title}</h3>
      <p className="max-w-md text-sm text-muted">{text}</p>
      {action}
    </div>
  )
}

export function Unavailable({ reason }) {
  return (
    <div className="panel flex items-start gap-3 border-warn/40 px-5 py-5">
      <Info className="mt-0.5 h-5 w-5 shrink-0 text-warn" aria-hidden />
      <div>
        <h3 className="text-sm font-bold">This analysis isn't available for this dataset</h3>
        <p className="mt-1 text-sm text-muted">{reason}</p>
      </div>
    </div>
  )
}

export function Notice({ tone = 'info', children }) {
  const c = tone === 'warn' ? 'border-warn/40 bg-warn/5 text-[#fcd34d]' : tone === 'ok' ? 'border-ok/40 bg-ok/5 text-[#86efac]' : tone === 'danger' ? 'border-danger/40 bg-danger/5 text-[#fca5a5]' : 'border-blue/40 bg-blue/5 text-[#bfdbfe]'
  const I = tone === 'ok' ? CheckCircle2 : tone === 'info' ? Info : AlertTriangle
  return (
    <div role={tone === 'danger' ? 'alert' : 'note'} className={`flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-sm ${c}`}>
      <I className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> <div className="leading-relaxed">{children}</div>
    </div>
  )
}

export function Pagination({ page, size, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / size))
  const from = total ? (page - 1) * size + 1 : 0
  return (
    <nav className="flex items-center justify-between gap-3 px-1 pt-3 text-xs text-muted" aria-label="Pagination">
      <span>{fmtInt(from)}–{fmtInt(Math.min(page * size, total))} of {fmtInt(total)}</span>
      <div className="flex items-center gap-1.5">
        <button className="btn-ghost !px-2 !py-1.5" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></button>
        <span>Page {page} of {fmtInt(pages)}</span>
        <button className="btn-ghost !px-2 !py-1.5" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </nav>
  )
}

export function Drawer({ open, onClose, title, children, wide }) {
  useEffect(() => {
    if (!open) return
    const h = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={title}>
      <button className="absolute inset-0 bg-black/60" aria-label="Close panel" onClick={onClose} />
      <div className={`enter relative h-full w-full overflow-y-auto border-l border-line bg-bg shadow-2xl ${wide ? 'max-w-4xl' : 'max-w-2xl'}`}>
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-bg/95 px-6 py-4 backdrop-blur">
          <h2 className="text-base font-bold">{title}</h2>
          <button className="btn-ghost !p-2" onClick={onClose} aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <div className="px-6 py-5">{children}</div>
      </div>
    </div>
  )
}

export function ConfirmDialog({ open, title, text, confirm = 'Confirm', danger, onConfirm, onCancel, busy }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="alertdialog" aria-modal="true" aria-label={title}>
      <button className="absolute inset-0 bg-black/70" aria-label="Cancel" onClick={onCancel} />
      <div className="panel enter relative w-full max-w-md p-6">
        <h2 className="text-lg font-bold">{title}</h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">{text}</p>
        <div className="mt-6 flex justify-end gap-2">
          <button className="btn-ghost" onClick={onCancel}>Cancel</button>
          <button className={danger ? 'btn-danger' : 'btn-primary'} onClick={onConfirm} disabled={busy}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />} {confirm}
          </button>
        </div>
      </div>
    </div>
  )
}

export function Logo({ size = 28 }) {
  return (
    <span className="inline-flex items-center gap-2.5 font-extrabold tracking-tight">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="8" fill="#111C2E" stroke="#22314A" /><circle cx="16" cy="16" r="8" fill="none" stroke="#14B8A6" strokeWidth="3" /><circle cx="16" cy="16" r="2.6" fill="#3B82F6" /></svg>
      <span className="text-lg">Subscope</span>
    </span>
  )
}

export function Table({ children, caption, min = 640 }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full border-collapse" style={{ minWidth: min }}>
        {caption && <caption className="sr-only">{caption}</caption>}
        {children}
      </table>
    </div>
  )
}
