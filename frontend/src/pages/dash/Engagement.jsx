import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { Card, Kpi, NFlag, Notice, Table } from '../../components/ui'
import { fmtInt, fmtNum, fmtPct, label } from '../../lib/format'
import { AXIS, CompareTable, PageHeader, View } from './common'

const Rates = ({ rows, caption }) => (
  <Table caption={caption}>
    <thead className="bg-raised/40"><tr><th className="th">Group</th><th className="th text-right">Periods</th><th className="th text-right">Cancellation rate</th><th className="th text-right">95% interval</th><th className="th" /></tr></thead>
    <tbody className="divide-y divide-line">{rows.map((r) => (
      <tr key={r.segment}><td className="td font-semibold">{r.segment}</td><td className="td text-right tabular-nums">{fmtInt(r.n)}</td><td className="td text-right font-semibold tabular-nums">{fmtPct(r.rate, 2)}</td>
        <td className="td text-right text-muted tabular-nums">{r.n ? `${fmtPct(r.lo, 2)}–${fmtPct(r.hi, 2)}` : '–'}</td><td className="td"><NFlag flag={r.flag} n={r.n} /></td></tr>))}</tbody>
  </Table>
)
export { Rates }

export default function Engagement() {
  return (
    <>
      <PageHeader title="Engagement Analysis" text="Recorded product usage around each billing period. Customers with no usage telemetry are left out of the averages: missing data is not the same as zero activity." />
      <View path="engagement">{(d) => {
        const t = d.totals
        return (<>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Usage events" value={fmtInt(t.events)} sub="allocated to billing periods" />
            <Kpi label="Active days" value={fmtInt(t.active_days)} sub="days with recorded activity" />
            <Kpi label={t.sessions === null ? 'Sessions' : 'Login sessions'} value={t.sessions === null ? 'n/a' : fmtInt(t.sessions)} sub="activity-log logins" />
            <Kpi label="Records with usage telemetry" value={fmtPct(1 - (t.unobserved_share ?? 0), 0)} sub={`${fmtInt(t.records_observed)} of ${fmtInt(t.records_total)} periods`} />
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Events per period: renewed vs cancelled" subtitle="Share of periods in each usage band, so the two groups can be compared even though one is much smaller.">
              <div className="h-[280px]" role="img" aria-label="Grouped bar chart of usage distribution by outcome">
                <ResponsiveContainer><BarChart data={d.distribution} margin={{ left: -8, right: 6, top: 8 }}>
                  <CartesianGrid stroke="#22314A" vertical={false} /><XAxis dataKey="bucket" {...AXIS} /><YAxis {...AXIS} tickFormatter={(v) => `${Math.round(v * 100)}%`} width={44} />
                  <Tooltip content={<ChartTip fmt={(v) => fmtPct(v)} />} /><Legend />
                  <Bar dataKey="renewed" name="Renewed" fill="#14B8A6" radius={[3, 3, 0, 0]} /><Bar dataKey="cancelled" name="Cancelled" fill="#EF4444" radius={[3, 3, 0, 0]} />
                </BarChart></ResponsiveContainer>
              </div>
            </Card>
            <Card title="Average usage by billing month" subtitle="Records with usage telemetry only.">
              <div className="h-[280px]" role="img" aria-label="Line chart of average usage events by month">
                <ResponsiveContainer><LineChart data={d.trend} margin={{ left: -8, right: 10, top: 8 }}>
                  <CartesianGrid stroke="#22314A" vertical={false} /><XAxis dataKey="period_month" {...AXIS} minTickGap={28} /><YAxis {...AXIS} width={40} />
                  <Tooltip content={<ChartTip fmt={(v) => fmtNum(v, 2)} />} /><Line dataKey="avg_events" name="Avg events per period" stroke="#3B82F6" strokeWidth={2.2} dot={false} />
                </LineChart></ResponsiveContainer>
              </div>
            </Card>
          </div>
          <Card title="Average engagement by outcome">
            <Table caption="Engagement by outcome"><thead className="bg-raised/40"><tr><th className="th">Outcome</th><th className="th text-right">Periods</th><th className="th text-right">Events</th><th className="th text-right">Active days</th><th className="th text-right">Logins</th><th className="th text-right">API requests</th><th className="th text-right">Periods with any activity</th></tr></thead>
              <tbody className="divide-y divide-line">{d.by_outcome.map((o) => (<tr key={o.outcome}><td className="td font-semibold">{label(o.outcome)}</td><td className="td text-right tabular-nums">{fmtInt(o.periods)}</td><td className="td text-right tabular-nums">{fmtNum(o.avg_events, 3)}</td><td className="td text-right tabular-nums">{fmtNum(o.avg_active_days, 3)}</td><td className="td text-right tabular-nums">{o.avg_sessions === null ? '–' : fmtNum(o.avg_sessions, 3)}</td><td className="td text-right tabular-nums">{o.avg_api === null ? '–' : fmtNum(o.avg_api, 3)}</td><td className="td text-right tabular-nums">{fmtPct(o.active_share, 0)}</td></tr>))}</tbody></Table>
          </Card>
          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Cancellation by time since last activity" subtitle="Measured at each period's cutoff date, using only earlier activity."><Rates rows={d.recency_segments} caption="Cancellation by recency" /></Card>
            <Card title="Cancellation by change in activity" subtitle="Last 90 days versus the 90 days before (only where the earlier window had 3 or more events)."><Rates rows={d.activity_change} caption="Cancellation by activity change" /></Card>
          </div>
          <Card title="Renewed versus cancelled" subtitle="Intervals clustered by subscription."><CompareTable rows={d.comparison} caption="Engagement comparison" /></Card>
          {d.notes.map((n) => <Notice key={n}>{n}</Notice>)}
        </>)
      }}</View>
    </>
  )
}
