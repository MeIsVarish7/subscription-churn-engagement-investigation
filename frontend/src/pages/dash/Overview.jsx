import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { Card, Kpi, NFlag, Notice, Table } from '../../components/ui'
import { fmtInt, fmtNum, fmtPct, RISK_COLOR, label } from '../../lib/format'
import { AXIS, CompareTable, PageHeader, View } from './common'

const TONE = { signal: 'ok', neutral: 'info', info: 'info', caution: 'warn' }

export default function Overview() {
  return (
    <>
      <PageHeader title="Overview" text="How often subscriptions renew or cancel, what differs between the two groups, and which active subscriptions merit a manual review. Every rate excludes periods whose outcome is not yet known." />
      <View path="overview">{(d) => {
        const k = d.kpis
        const caps = d._meta.caps
        return (<>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Customers" value={fmtInt(k.customers)} sub={`${fmtInt(k.contracts)} subscriptions · ${fmtInt(k.periods)} billing periods`} />
            <Kpi label="Renewal rate" tone="accent" value={fmtPct(k.renewal.rate)} sub={`95% interval ${fmtPct(k.renewal.lo)}–${fmtPct(k.renewal.hi)} · ${fmtInt(k.eligible)} periods with a known outcome`} hint="Renewed periods divided by periods with a known outcome (renewed + cancelled)" />
            <Kpi label="Cancellation rate" tone="danger" value={fmtPct(k.cancellation.rate, 2)} sub={`${fmtInt(k.cancelled)} cancelled · ${fmtInt(k.pending)} pending and ${fmtInt(k.unknown)} unknown excluded`} />
            <Kpi label="Review queue" tone="warn" value={fmtInt(k.review_queue)} sub={`pending subscriptions in high/moderate groups (${fmtInt(k.review_high)} high)`} hint="Rule-based triage, not a prediction" />
            {caps.usage && <Kpi label="Avg usage events per period" value={fmtNum(k.avg_usage, 2)} sub={`${fmtPct(k.active_period_share, 0)} of periods had recorded activity · ${fmtPct(k.usage_observed_share, 0)} of records have usage telemetry`} />}
            {caps.support && <Kpi label="Support tickets per 100 periods" value={fmtNum((k.avg_tickets ?? 0) * 100, 2)} sub="allocated across concurrent subscriptions" />}
            <Kpi label="Pending periods" value={fmtInt(k.pending)} sub={`outcome unknown at data cut-off ${d.as_of || ''}`} />
            <Kpi label="Periods with unknown outcome" value={fmtInt(k.unknown)} sub="status missing, so renewal cannot be asserted" />
          </div>

          <Card title="What the data says" subtitle="Generated from the current filters. Differences are associations, not causes.">
            <ul className="space-y-2.5">{d.interpretation.map((n, i) => <li key={i}><Notice tone={TONE[n.tone] || 'info'}><strong className="font-bold">{n.title}. </strong>{n.text}</Notice></li>)}</ul>
          </Card>

          <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
            <Card title="Cancellation rate by billing month" subtitle="Bars show periods with a known outcome; the line is the share that ended in cancellation. Months with fewer than 30 records are skipped.">
              <div className="h-[290px]" role="img" aria-label="Combined chart of monthly eligible periods and cancellation rate">
                <ResponsiveContainer>
                  <ComposedChart data={d.trend} margin={{ left: -6, right: 6, top: 8 }}>
                    <CartesianGrid stroke="#22314A" vertical={false} />
                    <XAxis dataKey="month" {...AXIS} interval="preserveStartEnd" minTickGap={28} />
                    <YAxis yAxisId="l" {...AXIS} width={46} tickFormatter={(v) => fmtInt(v)} />
                    <YAxis yAxisId="r" orientation="right" {...AXIS} width={42} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} />
                    <Tooltip content={<ChartTip fmt={(v, p) => (p.dataKey === 'cancel_rate' ? fmtPct(v, 2) : fmtInt(v))} />} />
                    <Legend />
                    <Bar yAxisId="l" dataKey="eligible" name="Periods with known outcome" fill="#3B82F6" fillOpacity={0.45} radius={[3, 3, 0, 0]} />
                    <Line yAxisId="r" dataKey="cancel_rate" name="Cancellation rate" stroke="#EF4444" strokeWidth={2.2} dot={false} connectNulls={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card title="Review groups" subtitle="All billing periods by group. Insufficient = too little history or telemetry to assess.">
              <div className="h-[230px]" role="img" aria-label="Bar chart of review group distribution">
                <ResponsiveContainer>
                  <BarChart data={d.risk_distribution.map((r) => ({ ...r, name: label(r.group) }))} layout="vertical" margin={{ left: 18, right: 14 }}>
                    <CartesianGrid stroke="#22314A" horizontal={false} />
                    <XAxis type="number" {...AXIS} tickFormatter={fmtInt} /><YAxis type="category" dataKey="name" {...AXIS} width={84} />
                    <Tooltip content={<ChartTip fmt={fmtInt} />} />
                    <Bar dataKey="records" name="Billing periods" radius={3}>{d.risk_distribution.map((r) => <Cell key={r.group} fill={RISK_COLOR[r.group]} />)}</Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-xs text-muted">Pending now: {d.risk_distribution.map((r) => `${label(r.group)} ${fmtInt(r.pending)}`).join(' · ')}</p>
            </Card>
          </div>

          <Card title="Renewed versus cancelled periods" subtitle="Average of each measure at the end of the period. Intervals are clustered by subscription because periods of one subscription are not independent.">
            <CompareTable rows={d.comparison} caption="Comparison of renewed and cancelled periods" />
          </Card>

          <Card title="Renewal by subscription plan" subtitle="Plans with fewer than 30 known outcomes are flagged. Plans labelled Unknown reference a plan ID that does not exist in the plans file.">
            <Table caption="Renewal rate by plan">
              <thead className="bg-raised/40"><tr><th className="th">Plan</th><th className="th text-right">Subscriptions</th><th className="th text-right">Periods (known outcome)</th><th className="th text-right">Renewal rate</th><th className="th text-right">95% interval</th><th className="th text-right">Avg usage</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-line">{d.plans.map((p) => (
                <tr key={p.group}><td className="td font-semibold">{p.group}</td><td className="td text-right tabular-nums">{fmtInt(p.contracts)}</td><td className="td text-right tabular-nums">{fmtInt(p.eligible)}</td>
                  <td className="td text-right font-semibold tabular-nums">{fmtPct(p.renewal_rate)}</td><td className="td text-right tabular-nums text-muted">{fmtPct(p.renewal_lo)}–{fmtPct(p.renewal_hi)}</td>
                  <td className="td text-right tabular-nums">{p.avg_usage === null ? '–' : fmtNum(p.avg_usage, 2)}</td><td className="td"><NFlag flag={p.flag} n={p.eligible} /></td></tr>))}</tbody>
            </Table>
          </Card>
        </>)
      }}</View>
    </>
  )
}
