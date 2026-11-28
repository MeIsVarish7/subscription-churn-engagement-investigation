import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import CustomerDrawer from '../../components/CustomerDrawer'
import { Badge, Card, Kpi, NFlag, Notice, Pagination, RiskBadge, Table } from '../../components/ui'
import { fmtInt, fmtNum, fmtPct, label, RISK_COLOR } from '../../lib/format'
import { useDash, useFetch } from '../../lib/hooks'
import { AXIS, PageHeader, View } from './common'

function Queue() {
  const { dsId, qs } = useDash()
  const [page, setPage] = useState(1)
  const [grp, setGrp] = useState('')
  const [open, setOpen] = useState(null)
  const extra = `page=${page}&size=15${grp ? `&group=${grp}` : ''}`
  const { data, loading, error } = useFetch(`/api/d/${dsId}/review-queue${qs}${qs ? '&' : '?'}${extra}`)
  return (
    <Card title="Review queue" subtitle="Subscriptions that are still active (outcome pending), in the high or moderate group. Select a row to inspect the supporting records."
      action={<select className="select" aria-label="Group" value={grp} onChange={(e) => { setGrp(e.target.value); setPage(1) }}><option value="">High + moderate</option><option value="high">High only</option><option value="moderate">Moderate only</option></select>}>
      {error ? <Notice tone="danger">{error.message}</Notice> : (
        <div className={loading ? 'opacity-60' : ''}>
          <Table caption="Review queue"><thead className="bg-raised/40"><tr><th className="th">Customer</th><th className="th">Sub.</th><th className="th">Plan</th><th className="th">Group</th><th className="th text-right">Score</th><th className="th">Why it was flagged</th></tr></thead>
            <tbody className="divide-y divide-line">{(data?.rows || []).map((r) => (
              <tr key={r.contract_id} tabIndex={0} className="cursor-pointer hover:bg-raised/50 focus-visible:bg-raised/50" onClick={() => setOpen(r.customer_id)} onKeyDown={(e) => e.key === 'Enter' && setOpen(r.customer_id)}>
                <td className="td font-semibold">{r.customer_id}</td><td className="td">{r.contract_id}</td><td className="td">{r.plan}</td><td className="td"><RiskBadge g={r.risk_group} /></td><td className="td text-right tabular-nums">{r.risk_score}</td>
                <td className="td"><ul className="space-y-0.5 text-xs text-muted">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul></td></tr>))}
              {data && !data.rows.length && <tr><td className="td py-8 text-center text-muted" colSpan={6}>No pending subscriptions are in this group for the current filters.</td></tr>}</tbody></Table>
          {data && <Pagination page={page} size={15} total={data.total} onPage={setPage} />}
        </div>)}
      <CustomerDrawer customerId={open} onClose={() => setOpen(null)} />
    </Card>
  )
}

export default function Risk() {
  return (
    <>
      <PageHeader title="Risk Review" text="Transparent, rule-based review groups. They help decide which active subscriptions to look at first. They are not predictions, probabilities or certainty." />
      <View path="risk">{(d) => (<>
        <Notice tone="warn"><strong>How to read this.</strong> Groups use only information dated before each period's cutoff. The backtest below shows how the groups performed on past periods, so you can judge how much weight they deserve. {d.verdict}</Notice>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {d.distribution.map((g) => <Kpi key={g.group} label={`${label(g.group)} group · pending now`} value={fmtInt(g.pending)} tone={g.group === 'high' ? 'danger' : g.group === 'moderate' ? 'warn' : undefined} sub={`${fmtInt(g.all)} periods overall`} />)}
        </div>
        <Queue />
        <div className="grid gap-5 xl:grid-cols-2">
          <Card title="Backtest: what happened to past periods in each group" subtitle={`Overall cancellation rate for periods with a known outcome: ${fmtPct(d.baseline.rate, 2)}.`}>
            <div className="h-[230px]" role="img" aria-label="Bar chart of historical cancellation rate by review group">
              <ResponsiveContainer><BarChart data={d.backtest.map((b) => ({ ...b, name: label(b.group) }))} margin={{ left: -6, right: 8, top: 8 }}>
                <CartesianGrid stroke="#22314A" vertical={false} /><XAxis dataKey="name" {...AXIS} /><YAxis {...AXIS} tickFormatter={(v) => `${(v * 100).toFixed(1)}%`} width={48} />
                <Tooltip content={<ChartTip fmt={(v, p) => `${fmtPct(v, 2)} (n=${fmtInt(p.payload?.n)})`} />} />
                <Bar dataKey="rate" name="Cancellation rate" radius={[4, 4, 0, 0]}>{d.backtest.map((b) => <Cell key={b.group} fill={RISK_COLOR[b.group]} />)}</Bar>
              </BarChart></ResponsiveContainer>
            </div>
            <Table caption="Backtest by group" min={440}><thead className="bg-raised/40"><tr><th className="th">Group</th><th className="th text-right">Periods</th><th className="th text-right">Cancel rate</th><th className="th text-right">vs overall</th><th className="th text-right">% of cancels</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-line">{d.backtest.map((b) => <tr key={b.group}><td className="td"><RiskBadge g={b.group} /></td><td className="td text-right tabular-nums">{fmtInt(b.n)}</td><td className="td text-right tabular-nums">{b.n ? fmtPct(b.rate, 2) : '–'}</td><td className="td text-right tabular-nums">{b.lift ? `${fmtNum(b.lift, 2)}×` : '–'}</td><td className="td text-right tabular-nums">{b.share_of_cancellations == null ? '–' : fmtPct(b.share_of_cancellations, 0)}</td><td className="td"><NFlag flag={b.flag} n={b.n} /></td></tr>)}</tbody></Table>
          </Card>
          <Card title="The rules" subtitle="Points are added per rule; thresholds are editable constants in the backend and documented in docs/RISK_RULES.md.">
            <ul className="space-y-3">{d.rules.map((r) => <li key={r.id} className="text-sm"><div className="flex items-center gap-2"><strong>{r.name}</strong><Badge color="#F59E0B">{r.points}</Badge></div><p className="mt-1 leading-relaxed text-muted">{r.text}</p></li>)}</ul>
            <div className="mt-4 border-t border-line pt-3"><h4 className="text-xs font-bold text-muted">Groups</h4><ul className="mt-2 space-y-1.5 text-sm">{d.groups.map((g) => <li key={g.group} className="flex gap-2.5"><span className="w-24 shrink-0"><RiskBadge g={g.group} /></span><span className="text-muted">{g.rule}</span></li>)}</ul></div>
          </Card>
        </div>
        <Card title="About prediction"><p className="text-sm leading-relaxed text-muted">{d.prediction.reason}</p></Card>
      </>)}</View>
    </>
  )
}
