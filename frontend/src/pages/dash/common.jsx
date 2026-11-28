import { useEffect } from 'react'
import { Empty, ErrorState, Loading, Unavailable, Badge, NFlag, Table } from '../../components/ui'
import { useDash, useFetch } from '../../lib/hooks'
import { fmtInt, smart } from '../../lib/format'

export function PageHeader({ title, text }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
      {text && <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-muted">{text}</p>}
    </div>
  )
}

/** Fetches one analytical view with the global filters and renders loading/error/empty/unavailable states. */
export function View({ path, extra = '', children, deps = [] }) {
  const { dsId, qs, setCounts } = useDash()
  const url = `/api/d/${dsId}/${path}${qs}${extra ? (qs ? '&' : '?') + extra : ''}`
  const { data, loading, error, reload } = useFetch(url, deps)
  useEffect(() => { if (data?._meta) setCounts({ total: data._meta.records_total, shown: data._meta.records }) }, [data, setCounts])
  if (loading && !data) return <Loading />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (data?.empty) return <Empty />
  if (data?.available === false) return <Unavailable reason={data.reason} />
  return <div className={`enter space-y-5 ${loading ? 'opacity-60 transition-opacity' : ''}`}>{children(data, reload)}</div>
}

export function CompareTable({ rows, caption }) {
  return (
    <Table caption={caption}>
      <thead className="bg-raised/40"><tr><th className="th">Measure</th><th className="th text-right">Renewed periods</th><th className="th text-right">Cancelled periods</th><th className="th text-right">Difference (cancelled − renewed)</th><th className="th text-right" title="Weighted average of the gap computed separately inside each billing month">Same-month gap</th><th className="th">Reading</th></tr></thead>
      <tbody className="divide-y divide-line">
        {rows.map((c) => (
          <tr key={c.measure}>
            <td className="td font-semibold">{c.measure}</td>
            <td className="td text-right tabular-nums">{smart(c.renewed)} <span className="text-[11px] text-muted">n={fmtInt(c.n_renewed)}</span></td>
            <td className="td text-right tabular-nums">{smart(c.cancelled)} <span className="text-[11px] text-muted">n={fmtInt(c.n_cancelled)}</span></td>
            <td className="td text-right tabular-nums">{c.diff === null ? '–' : <>{c.diff > 0 ? '+' : ''}{smart(c.diff)} <span className="text-[11px] text-muted">({smart(c.lo)} to {smart(c.hi)})</span></>}</td>
            <td className="td text-right tabular-nums">{c.adjusted_diff == null ? '–' : smart(c.adjusted_diff)}</td>
            <td className="td">{c.diff === null ? <Badge>no data</Badge> : c.flag === 'insufficient' ? <NFlag flag="insufficient" n={Math.min(c.n_renewed, c.n_cancelled)} /> : (c.col === 'tickets' && Math.max(c.renewed || 0, c.cancelled || 0) < 0.01) ? <Badge color="#94A3B8" title="Too few tickets to read a difference">Very low volume</Badge> : c.robust ? <Badge color="#14B8A6" title="Interval excludes zero and the gap persists within the same billing month">Clear, holds within month</Badge> : c.clear ? <Badge color="#F59E0B" title="Interval excludes zero overall, but the gap shrinks or reverses within a billing month">Likely timing effect</Badge> : <Badge color="#94A3B8">No clear difference</Badge>}</td>
          </tr>
        ))}
      </tbody>
    </Table>
  )
}

export const AXIS = { tickLine: false, axisLine: false }
