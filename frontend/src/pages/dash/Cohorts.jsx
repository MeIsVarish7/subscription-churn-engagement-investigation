import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip, RetentionHeatmap } from '../../components/charts'
import { Card, NFlag, Notice, Table } from '../../components/ui'
import { fmtInt, fmtPct } from '../../lib/format'
import { AXIS, CompareTable, PageHeader, View } from './common'

export default function Cohorts() {
  return (
    <>
      <PageHeader title="Cohort Analysis" text="Subscriptions grouped by the quarter they started. Retention counts only periods whose outcome is known, so subscriptions that are still active are never treated as survivors." />
      <View path="cohorts">{(d) => {
        const curve = (d.retention_overall?.cells || []).map((c) => ({ k: c.k, retention: c.retention, n: c.at_risk }))
        return (<>
          <Card title="Retention by start quarter" subtitle="Share of each cohort still subscribed after each monthly billing period (Kaplan–Meier style, so cancellations and still-active subscriptions are both handled correctly).">
            {d.retention_quarterly.length ? <RetentionHeatmap cohorts={d.retention_quarterly} /> : <p className="text-sm text-muted">Not enough cohorts for the current filters.</p>}
          </Card>
          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Overall retention curve" subtitle="All filtered subscriptions combined.">
              <div className="h-[260px]" role="img" aria-label="Line chart of overall retention by month">
                <ResponsiveContainer><LineChart data={curve} margin={{ left: -6, right: 10, top: 8, bottom: 14 }}>
                  <CartesianGrid stroke="#22314A" vertical={false} /><XAxis dataKey="k" {...AXIS} label={{ value: 'Months since start', position: 'insideBottom', offset: -2, fill: '#94A3B8', fontSize: 11 }} height={40} />
                  <YAxis domain={[0.6, 1]} {...AXIS} tickFormatter={(v) => `${Math.round(v * 100)}%`} width={44} />
                  <Tooltip content={<ChartTip fmt={(v) => fmtPct(v)} />} /><Line dataKey="retention" name="Retained" stroke="#14B8A6" strokeWidth={2.4} dot={false} />
                </LineChart></ResponsiveContainer>
              </div>
            </Card>
            <Card title="When do cancellations happen?" subtitle="Share of periods that end in cancellation, by how long the subscription has been running.">
              <div className="h-[260px]" role="img" aria-label="Bar chart of cancellation rate by subscription age">
                <ResponsiveContainer><BarChart data={d.hazard} margin={{ left: -6, right: 10, top: 8 }}>
                  <CartesianGrid stroke="#22314A" vertical={false} /><XAxis dataKey="band" {...AXIS} interval={0} tick={{ fontSize: 11 }} />
                  <YAxis {...AXIS} tickFormatter={(v) => `${(v * 100).toFixed(1)}%`} width={48} />
                  <Tooltip content={<ChartTip fmt={(v, p) => `${fmtPct(v, 2)} (n=${fmtInt(p.payload?.n)})`} />} />
                  <Bar dataKey="rate" name="Cancellation rate" fill="#EF4444" fillOpacity={0.85} radius={[4, 4, 0, 0]} />
                </BarChart></ResponsiveContainer>
              </div>
            </Card>
          </div>
          <Card title="Renewal by plan" subtitle="Cohorts split by subscription plan.">
            <Table caption="Renewal by plan"><thead className="bg-raised/40"><tr><th className="th">Plan</th><th className="th text-right">Subscriptions</th><th className="th text-right">Known outcomes</th><th className="th text-right">Cancelled</th><th className="th text-right">Renewal rate</th><th className="th text-right">95% interval</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-line">{d.by_plan.map((p) => (<tr key={p.group}><td className="td font-semibold">{p.group}</td><td className="td text-right tabular-nums">{fmtInt(p.contracts)}</td><td className="td text-right tabular-nums">{fmtInt(p.eligible)}</td><td className="td text-right tabular-nums">{fmtInt(p.cancelled)}</td><td className="td text-right font-semibold tabular-nums">{fmtPct(p.renewal_rate)}</td><td className="td text-right text-muted tabular-nums">{fmtPct(p.renewal_lo)}–{fmtPct(p.renewal_hi)}</td><td className="td"><NFlag flag={p.flag} n={p.eligible} /></td></tr>))}</tbody></Table>
          </Card>
          <Card title="Renewed versus cancelled" subtitle="Measures at the close of each billing period, split by what happened next.">
            <CompareTable rows={d.comparison} caption="Renewed versus cancelled comparison" />
          </Card>
          {d.notes.map((n) => <Notice key={n}>{n}</Notice>)}
        </>)
      }}</View>
    </>
  )
}
