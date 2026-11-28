import { CheckCircle2, ChevronDown, XCircle } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Badge, Card, ErrorState, Loading, Notice, Pagination, Table } from '../../components/ui'
import { fmtInt, label } from '../../lib/format'
import { useDash, useFetch } from '../../lib/hooks'
import { PageHeader } from './common'
import { ModeBadge } from '../DashboardLayout'

const REASONS = {
  orphan_customer_id: 'Customer ID not found in the customers file', missing_or_invalid_start_date: 'Start date missing or invalid', cancelled_without_end_date: 'Cancelled but no end date',
  no_status_and_no_end_date: 'No status and no end date', end_date_not_after_start_date: 'End date not after start date', conflicting_duplicate_contract: 'Conflicting duplicate subscription',
  references_quarantined_contract: 'Belongs to a quarantined subscription', unknown_contract_id: 'Subscription ID does not exist', orphan_or_missing_customer: 'Customer could not be resolved',
  missing_customer_id: 'Customer ID missing', missing_customer_or_period_start: 'Customer or period start missing',
}

function Quarantine({ summary }) {
  const { dsId } = useDash()
  const [page, setPage] = useState(1)
  const [reason, setReason] = useState('')
  const flat = Object.entries(summary).flatMap(([t, rs]) => Object.entries(rs).map(([r, n]) => ({ t, r, n })))
  const { data, loading, error } = useFetch(`/api/d/${dsId}/quarantine?page=${page}&size=15${reason ? `&reason=${reason}` : ''}`)
  return (
    <Card title="Quarantined records" subtitle="Rows that failed validation. They are excluded from every metric but kept here with the reason, so nothing disappears silently.">
      <div className="mb-4 flex flex-wrap gap-2">
        <button className={`chip ${reason === '' ? 'border-accent text-accent' : 'border-line text-muted'}`} onClick={() => { setReason(''); setPage(1) }}>All ({fmtInt(flat.reduce((a, b) => a + b.n, 0))})</button>
        {[...new Set(flat.map((x) => x.r))].map((r) => <button key={r} className={`chip ${reason === r ? 'border-accent text-accent' : 'border-line text-muted hover:text-ink'}`} onClick={() => { setReason(r); setPage(1) }}>{REASONS[r] || label(r)} ({fmtInt(flat.filter((x) => x.r === r).reduce((a, b) => a + b.n, 0))})</button>)}
      </div>
      {error ? <Notice tone="danger">{error.message}</Notice> : (
        <div className={loading ? 'opacity-60' : ''}>
          <Table caption="Quarantined records"><thead className="bg-raised/40"><tr><th className="th">Source</th><th className="th">Record</th><th className="th">Reason</th><th className="th">Original values</th><th className="th">Note</th></tr></thead>
            <tbody className="divide-y divide-line">{(data?.rows || []).map((r, i) => (
              <tr key={i}><td className="td">{label(r.table)}</td><td className="td font-semibold">{r.source_id}</td><td className="td">{REASONS[r.reason] || label(r.reason)}</td>
                <td className="td max-w-[320px] text-xs text-muted">{Object.entries(r.raw || {}).slice(0, 5).map(([k, v]) => `${k}=${v || '(blank)'}`).join(' · ')}</td>
                <td className="td text-xs text-muted">{r.suggestion || r.detail}</td></tr>))}</tbody></Table>
          {data && <Pagination page={page} size={15} total={data.total} onPage={setPage} />}
          {data && data.total >= 20000 && <p className="mt-2 text-xs text-muted">Showing the first 20,000 quarantined rows; the counts above are complete.</p>}
        </div>)}
    </Card>
  )
}

export default function Quality() {
  const { dsId } = useDash()
  const { data, loading, error, reload } = useFetch(`/api/d/${dsId}/quality`)
  const [openRow, setOpenRow] = useState(null)
  if (loading) return <Loading />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const { report: r, dataset: ds } = data
  const tables = Object.entries(r.tables).filter(([k]) => !k.startsWith('file:') && k !== 'customer_periods')
  const cp = r.tables.customer_periods
  const dateIssues = Object.entries(r.tables).flatMap(([t, v]) => Object.entries(v.date_fields || {}).filter(([, x]) => x.missing || x.invalid).map(([f, x]) => ({ t, f, ...x })))
  return (
    <div className="enter space-y-5">
      <PageHeader title="Data Quality and Reconciliation" text="What was wrong with the source data, what was done about it, and the proof that the numbers add up. Corrections are counted with before and after examples; unusable rows are quarantined with a reason." />
      <div className="grid gap-4 md:grid-cols-3">
        <Card title="Source"><p className="text-sm text-muted">{ds.source}</p><p className="mt-2 text-xs text-muted">Data cut-off date: <strong className="text-ink">{ds.as_of}</strong> · processed in {ds.seconds}s</p></Card>
        <Card title="Storage and verification">
          <div className="flex flex-wrap items-center gap-2"><ModeBadge mode={data.mode} /></div>
          <ul className="mt-3 space-y-1.5 text-xs text-muted">
            <li className="flex items-center gap-2">{ds.storage?.mongodb ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <XCircle className="h-4 w-4 text-muted" />} MongoDB copy {ds.storage?.mongodb ? 'written and row-count verified' : 'not available'}</li>
            <li className="flex items-center gap-2">{ds.storage?.sqlite ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <XCircle className="h-4 w-4 text-danger" />} SQLite fallback {ds.storage?.sqlite ? 'written and row-count verified' : 'missing'}</li>
            <li>Content fingerprint <code className="rounded bg-raised px-1.5 py-0.5 text-ink">{ds.content_hash}</code> (identical in both stores)</li>
          </ul>
        </Card>
        <Card title="Grain"><p className="text-sm leading-relaxed text-muted">One row per <strong className="text-ink">customer × subscription × monthly billing period</strong>: {fmtInt(cp?.rows)} rows for {fmtInt(cp?.unique_customers)} customers and {fmtInt(cp?.contracts)} subscriptions. {fmtInt(cp?.pending)} periods are pending and {fmtInt(cp?.unknown)} have an unknown outcome.</p></Card>
      </div>

      <Card title="Integrity checks" subtitle="Run on every dataset after processing.">
        <ul className="space-y-2">{r.checks.map((c) => <li key={c.name} className="flex items-start gap-2.5 text-sm">{c.passed ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-label="passed" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-label="failed" />}<span><strong>{c.name}.</strong> <span className="text-muted">{c.detail}</span></span></li>)}</ul>
      </Card>

      <Card title="Records by source table" subtitle="Raw rows in, retained rows out, and what happened in between.">
        <Table caption="Record counts by table"><thead className="bg-raised/40"><tr><th className="th">Table</th><th className="th text-right">Raw rows</th><th className="th text-right">Retained</th><th className="th">What was found</th></tr></thead>
          <tbody className="divide-y divide-line">{tables.map(([t, v]) => {
            const notes = Object.entries(v).filter(([k, x]) => !['raw_rows', 'retained', 'date_fields', 'numeric_fields', 'columns'].includes(k) && typeof x === 'number' && x > 0)
            return <tr key={t}><td className="td font-semibold">{label(t)}</td><td className="td text-right tabular-nums">{fmtInt(v.raw_rows)}</td><td className="td text-right tabular-nums">{fmtInt(v.retained)}</td>
              <td className="td"><div className="flex flex-wrap gap-1.5">{notes.map(([k, x]) => <Badge key={k} color="#94A3B8">{label(k)}: {fmtInt(x)}</Badge>)}</div></td></tr>
          })}</tbody></Table>
      </Card>

      <Card title="Corrections applied" subtitle="Select a row to see before and after examples.">
        <Table caption="Corrections"><thead className="bg-raised/40"><tr><th className="th">Source</th><th className="th">Field</th><th className="th">Correction</th><th className="th text-right">Values changed</th><th className="th" /></tr></thead>
          <tbody>{r.corrections.map((c, i) => (<Fragment key={i}>
            <tr className="cursor-pointer border-t border-line hover:bg-raised/40" onClick={() => setOpenRow(openRow === i ? null : i)}>
              <td className="td">{label(c.table)}</td><td className="td font-semibold">{c.field}</td><td className="td">{c.kind}</td><td className="td text-right tabular-nums">{fmtInt(c.count)}</td><td className="td"><ChevronDown className={`h-4 w-4 text-muted transition-transform ${openRow === i ? 'rotate-180' : ''}`} /></td></tr>
            {openRow === i && <tr className="bg-raised/30"><td colSpan={5} className="px-4 py-3"><div className="grid gap-1.5 text-xs sm:grid-cols-2">{c.examples.map((e, j) => <div key={j} className="flex items-center gap-2"><code className="rounded bg-bg px-1.5 py-0.5 text-danger/90">{e.before || '(blank)'}</code>→<code className="rounded bg-bg px-1.5 py-0.5 text-ok">{e.after || '(blank)'}</code></div>)}</div></td></tr>}
          </Fragment>))}</tbody></Table>
        {dateIssues.length > 0 && <div className="mt-4"><h4 className="mb-2 text-xs font-bold text-muted">Missing or invalid dates (treated as unknown, never guessed)</h4><div className="flex flex-wrap gap-2">{dateIssues.map((d) => <Badge key={d.t + d.f} color="#F59E0B">{label(d.t)}.{d.f}: {fmtInt(d.missing)} missing{d.invalid ? `, ${fmtInt(d.invalid)} invalid` : ''}</Badge>)}</div></div>}
      </Card>

      <Card title="Decisions and assumptions" subtitle="Judgement calls made during reconciliation, stated plainly.">
        <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">{r.decisions.map((d) => <li key={d}>{d}</li>)}</ul>
      </Card>
      <Quarantine summary={r.quarantine_summary} />
    </div>
  )
}
