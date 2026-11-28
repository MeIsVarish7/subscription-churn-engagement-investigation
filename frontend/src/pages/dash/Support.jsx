import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { Card, Kpi, Notice, Table } from '../../components/ui'
import { fmtInt, fmtNum, fmtPct, label } from '../../lib/format'
import { AXIS, CompareTable, PageHeader, View } from './common'
import { Rates } from './Engagement'

export default function Support() {
  return (
    <>
      <PageHeader title="Support Analysis" text="Support tickets around each billing period. Ticket volume in this sample is small, so every comparison shows its sample size and caution flags." />
      <View path="support">{(d) => {
        const t = d.totals
        return (<>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Tickets allocated to periods" value={fmtNum(t.tickets, 0)} sub="split across concurrent subscriptions" />
            <Kpi label="Still open at extract" value={fmtPct(t.open_share, 1)} sub="share of allocated tickets" />
            <Kpi label="Cancellation-request tickets" value={t.cancel_requests === null ? 'n/a' : fmtNum(t.cancel_requests, 0)} sub="shown, never scored as a risk factor" />
            {d.timing && <Kpi label="Median first response" value={d.timing.median_first_response_days === null ? 'n/a' : `${fmtNum(d.timing.median_first_response_days, 1)} d`} sub={`${fmtInt(d.timing.with_response)} of ${fmtInt(d.timing.tickets)} tickets have a response`} />}
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Ticket categories" subtitle="Allocated ticket volume by subject, split by what the period ended in.">
              <div className="h-[330px]" role="img" aria-label="Stacked bar chart of ticket categories by outcome">
                <ResponsiveContainer><BarChart data={d.categories.map((c) => ({ ...c, category: c.category.length > 22 ? c.category.slice(0, 21) + '…' : c.category }))} layout="vertical" margin={{ left: 8, right: 14 }}>
                  <CartesianGrid stroke="#22314A" horizontal={false} /><XAxis type="number" {...AXIS} /><YAxis type="category" dataKey="category" {...AXIS} width={150} tick={{ fontSize: 11 }} />
                  <Tooltip content={<ChartTip fmt={(v) => fmtNum(v, 1)} />} /><Legend />
                  <Bar dataKey="renewed" name="Renewed" stackId="a" fill="#14B8A6" /><Bar dataKey="cancelled" name="Cancelled" stackId="a" fill="#EF4444" /><Bar dataKey="pending" name="Pending" stackId="a" fill="#3B82F6" />
                </BarChart></ResponsiveContainer>
              </div>
            </Card>
            <div className="space-y-5">
              <Card title="Cancellation by ticket activity" subtitle="Periods with at least one ticket versus none."><Rates rows={d.ticket_buckets} caption="Cancellation by ticket activity" /></Card>
              <Card title="Tickets per 100 periods, by outcome">
                <Table caption="Tickets by outcome"><thead className="bg-raised/40"><tr><th className="th">Outcome</th><th className="th text-right">Periods</th><th className="th text-right">Tickets / 100</th><th className="th text-right">Open / 100</th><th className="th text-right">With a ticket</th></tr></thead>
                  <tbody className="divide-y divide-line">{d.by_outcome.map((o) => (<tr key={o.outcome}><td className="td font-semibold">{label(o.outcome)}</td><td className="td text-right tabular-nums">{fmtInt(o.periods)}</td><td className="td text-right tabular-nums">{fmtNum(o.tickets_per_100, 2)}</td><td className="td text-right tabular-nums">{fmtNum(o.open_per_100, 3)}</td><td className="td text-right tabular-nums">{fmtPct(o.share_with_ticket, 2)}</td></tr>))}</tbody></Table>
              </Card>
            </div>
          </div>
          {d.timing && (
            <Card title="Ticket status and response timing" subtitle={d.timing.note}>
              <div className="flex flex-wrap gap-6 text-sm">
                {d.status.map((s) => <div key={s.status}><div className="text-xs text-muted">{label(s.status)}</div><div className="text-xl font-extrabold">{fmtInt(s.tickets)}</div></div>)}
                <div><div className="text-xs text-muted">90th percentile first response</div><div className="text-xl font-extrabold">{d.timing.p90_first_response_days === null ? '–' : `${fmtNum(d.timing.p90_first_response_days, 1)} d`}</div></div>
                <div><div className="text-xs text-muted">Median time to last response (resolved)</div><div className="text-xl font-extrabold">{d.timing.median_time_to_last_response_days === null ? '–' : `${fmtNum(d.timing.median_time_to_last_response_days, 1)} d`}</div></div>
              </div>
            </Card>)}
          <Card title="Renewed versus cancelled"><CompareTable rows={d.comparison} caption="Support comparison" /></Card>
          {d.notes.map((n) => <Notice key={n}>{n}</Notice>)}
        </>)
      }}</View>
    </>
  )
}
