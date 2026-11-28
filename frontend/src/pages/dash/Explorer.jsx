import { ArrowDown, ArrowUp } from 'lucide-react'
import { useState } from 'react'
import CustomerDrawer from '../../components/CustomerDrawer'
import { Card, OutcomeBadge, Pagination, RiskBadge, Table } from '../../components/ui'
import { fmtNum } from '../../lib/format'
import { useDash } from '../../lib/hooks'
import { PageHeader, View } from './common'

const COLS = [['customer_id', 'Customer'], ['contract_id', 'Sub.'], ['plan', 'Plan'], ['period_index', '#'], ['period_start', 'Period start'], ['outcome', 'Outcome'], ['risk_group', 'Review'], ['usage_events', 'Events'], ['tickets', 'Tickets']]

export default function Explorer() {
  const { filters } = useDash()
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState('period_start')
  const [desc, setDesc] = useState(true)
  const [open, setOpen] = useState(null)
  const key = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(key)
  if (key !== lastKey) { setLastKey(key); setPage(1) }
  const toggle = (c) => { if (sort === c) setDesc(!desc); else { setSort(c); setDesc(false) } setPage(1) }
  return (
    <>
      <PageHeader title="Customer Explorer" text="Every record behind the charts. Filters in the bar above apply here too. Select a row to see the customer's subscriptions, invoices, tickets and the original source identifiers." />
      <View path="records" extra={`page=${page}&size=25&sort=${sort}&desc=${desc}`} deps={[page, sort, desc]}>{(d) => (
        <Card pad={false}>
          <div className="px-4 pb-4 pt-4">
            <Table caption="Customer-period records">
              <thead className="bg-raised/40"><tr>{COLS.map(([c, l]) => (
                <th key={c} className="th" aria-sort={sort === c ? (desc ? 'descending' : 'ascending') : 'none'}>
                  <button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => toggle(c)}>{l}{sort === c && (desc ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />)}</button></th>))}</tr></thead>
              <tbody className="divide-y divide-line">{d.rows.map((r) => (
                <tr key={r.period_key} tabIndex={0} className="cursor-pointer hover:bg-raised/50 focus-visible:bg-raised/50" onClick={() => setOpen(r.customer_id)} onKeyDown={(e) => e.key === 'Enter' && setOpen(r.customer_id)}>
                  <td className="td font-semibold">{r.customer_id}</td><td className="td">{r.contract_id}</td><td className="td">{r.plan}</td><td className="td tabular-nums">{r.period_index + 1}</td><td className="td whitespace-nowrap">{r.period_start}</td>
                  <td className="td"><OutcomeBadge o={r.outcome} /></td><td className="td"><RiskBadge g={r.risk_group} /></td>
                  <td className="td tabular-nums">{r.usage_events == null ? <span className="text-muted" title="No usage telemetry for this customer">n/a</span> : fmtNum(r.usage_events, 2)}</td><td className="td tabular-nums">{r.tickets == null ? 'n/a' : fmtNum(r.tickets, 2)}</td></tr>))}</tbody>
            </Table>
            <Pagination page={page} size={25} total={d.total} onPage={setPage} />
          </div>
          <CustomerDrawer customerId={open} onClose={() => setOpen(null)} />
        </Card>)}</View>
    </>
  )
}
