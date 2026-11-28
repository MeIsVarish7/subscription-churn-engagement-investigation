import { useState } from 'react'
import { Drawer, ErrorState, Loading, Notice, OutcomeBadge, RiskBadge, Table, Badge } from './ui'
import { useDash, useFetch } from '../lib/hooks'
import { fmtInt, fmtNum, label } from '../lib/format'

const TABS = ['Summary', 'Billing periods', 'Invoices & payments', 'Support tickets', 'Source & reconciliation']

export default function CustomerDrawer({ customerId, onClose }) {
  const { dsId } = useDash()
  const [tab, setTab] = useState(0)
  const { data: d, loading, error, reload } = useFetch(customerId ? `/api/d/${dsId}/customers/${encodeURIComponent(customerId)}` : null)
  return (
    <Drawer open={!!customerId} onClose={onClose} title={`Customer ${customerId ?? ''}`} wide>
      {loading && <Loading rows={1} />}
      {error && <ErrorState error={error} onRetry={reload} />}
      {d && (<>
        <div role="tablist" aria-label="Customer sections" className="mb-5 flex flex-wrap gap-1.5 border-b border-line pb-3">
          {TABS.map((t, i) => <button key={t} role="tab" aria-selected={tab === i} onClick={() => setTab(i)} className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${tab === i ? 'bg-accent/15 text-accent' : 'text-muted hover:bg-raised hover:text-ink'}`}>{t}</button>)}
        </div>
        {tab === 0 && (<div className="space-y-5">
          {d.latest_explanation && (
            <div className="panel p-4">
              <div className="flex items-center gap-2.5"><h3 className="text-sm font-bold">Latest review assessment</h3><RiskBadge g={d.latest_explanation.group} />{d.latest_explanation.score !== null && <span className="text-xs text-muted">score {d.latest_explanation.score}</span>}</div>
              {d.latest_explanation.factors.length > 0 && <ul className="mt-3 space-y-2">{d.latest_explanation.factors.map((f) => <li key={f.factor} className="flex gap-2.5 text-sm"><Badge color="#F59E0B">+{f.points}</Badge><span><strong>{f.factor}.</strong> <span className="text-muted">{f.text}</span></span></li>)}</ul>}
              <ul className="mt-3 space-y-1 text-xs text-muted">{d.latest_explanation.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            </div>)}
          <Table caption="Subscriptions"><thead className="bg-raised/40"><tr><th className="th">Subscription</th><th className="th">Plan</th><th className="th">Start</th><th className="th">End</th><th className="th">Status</th><th className="th text-right">Periods</th><th className="th">Latest</th></tr></thead>
            <tbody className="divide-y divide-line">{d.contracts.map((c) => <tr key={c.contract_id}><td className="td font-semibold">{c.contract_id}</td><td className="td">{c.plan}</td><td className="td">{c.start}</td><td className="td">{c.end || '–'}</td><td className="td">{label(c.status)}</td><td className="td text-right tabular-nums">{c.periods}</td><td className="td"><OutcomeBadge o={c.latest_outcome} /></td></tr>)}</tbody></Table>
        </div>)}
        {tab === 1 && (<Table caption="Billing periods"><thead className="bg-raised/40"><tr><th className="th">Sub.</th><th className="th">#</th><th className="th">Period</th><th className="th">Outcome</th><th className="th">Review</th><th className="th text-right">Events</th><th className="th text-right">Active days</th><th className="th text-right">Tickets</th><th className="th text-right">Invoiced</th></tr></thead>
          <tbody className="divide-y divide-line">{d.periods.map((p) => <tr key={p.period_key}><td className="td">{p.contract_id}</td><td className="td tabular-nums">{p.period_index + 1}</td><td className="td whitespace-nowrap">{p.period_start} → {p.period_end}</td><td className="td"><OutcomeBadge o={p.outcome} /></td><td className="td"><RiskBadge g={p.risk_group} /></td><td className="td text-right tabular-nums">{p.usage_events === undefined || p.usage_events === null ? <span className="text-muted" title="No usage telemetry for this customer">n/a</span> : fmtNum(p.usage_events, 2)}</td><td className="td text-right tabular-nums">{p.active_days == null ? 'n/a' : fmtNum(p.active_days, 0)}</td><td className="td text-right tabular-nums">{p.tickets == null ? 'n/a' : fmtNum(p.tickets, 2)}</td><td className="td text-right tabular-nums">{p.invoiced_amount == null ? '–' : fmtNum(p.invoiced_amount, 2)}</td></tr>)}</tbody></Table>)}
        {tab === 2 && (d.billing.length ? <Table caption="Invoices and payments"><thead className="bg-raised/40"><tr><th className="th">Type</th><th className="th">Record</th><th className="th">Sub.</th><th className="th">Date</th><th className="th text-right">Amount</th><th className="th">Status</th><th className="th">Placement</th></tr></thead>
          <tbody className="divide-y divide-line">{d.billing.map((b) => <tr key={b.kind + b.record_id}><td className="td">{label(b.kind)}</td><td className="td">{b.record_id}</td><td className="td">{b.contract_id}</td><td className="td">{b.date || '–'}</td><td className={`td text-right tabular-nums ${b.amount < 0 ? 'text-warn' : ''}`}>{b.amount == null ? '–' : fmtNum(b.amount, 2)}</td><td className="td">{b.status || '–'}</td><td className="td text-muted">{label(b.placement)}</td></tr>)}</tbody></Table> : <p className="text-sm text-muted">No invoice or payment records for this customer.</p>)}
        {tab === 3 && (d.tickets.length ? <Table caption="Support tickets"><thead className="bg-raised/40"><tr><th className="th">Ticket</th><th className="th">Created</th><th className="th">Subject</th><th className="th">Status</th><th className="th text-right">Responses</th><th className="th text-right">First response (days)</th></tr></thead>
          <tbody className="divide-y divide-line">{d.tickets.map((t) => <tr key={t.ticket_id}><td className="td">{t.ticket_id}</td><td className="td">{t.created_date}</td><td className="td">{label(t.subject)}</td><td className="td">{label(t.status)}</td><td className="td text-right tabular-nums">{fmtInt(t.responses)}</td><td className="td text-right tabular-nums">{t.first_response_days == null ? '–' : fmtNum(t.first_response_days, 0)}</td></tr>)}</tbody></Table> : <p className="text-sm text-muted">No support tickets for this customer.</p>)}
        {tab === 4 && (<div className="space-y-4">
          <Notice>Reconciled IDs are the ones used everywhere in the dashboard. Source IDs are the identifiers found in the original files.</Notice>
          <Table caption="Original and reconciled identifiers"><thead className="bg-raised/40"><tr><th className="th">Entity</th><th className="th">Reconciled ID</th><th className="th">Original ID(s) in source files</th></tr></thead>
            <tbody className="divide-y divide-line">
              <tr><td className="td">Customer</td><td className="td font-semibold">{d.customer_id}</td><td className="td">{[d.customer_id, ...(d.merged_customer_ids || [])].join(', ')}{d.merged_customer_ids?.length ? <span className="ml-2 text-xs text-warn">duplicate record(s) merged</span> : null}</td></tr>
              {d.contracts.map((c) => <tr key={c.contract_id}><td className="td">Subscription</td><td className="td font-semibold">{c.contract_id}</td><td className="td">{c.source_contract_ids.split('|').join(', ')}{c.source_contract_ids.includes('|') && <span className="ml-2 text-xs text-warn">duplicate row(s) merged</span>}</td></tr>)}
            </tbody></Table>
        </div>)}
      </>)}
    </Drawer>
  )
}
