import { fmtNum, fmtPct } from '../lib/format'

export function ChartTip({ active, payload, label, fmt }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-line bg-[#0e1a2d] px-3 py-2 text-xs shadow-xl">
      {label !== undefined && <div className="mb-1 font-semibold text-ink">{label}</div>}
      {payload.filter((p) => p.value !== null && p.value !== undefined).map((p) => (
        <div key={p.dataKey + p.name} className="flex items-center gap-2 text-muted">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color || p.fill }} />
          <span>{p.name}</span>
          <span className="ml-auto pl-4 font-semibold text-ink">{fmt ? fmt(p.value, p) : fmtNum(p.value)}</span>
        </div>
      ))}
    </div>
  )
}

/** Cohort heatmap: rows = start quarter, columns = months since start. Small-n cells are hatched. */
export function RetentionHeatmap({ cohorts, maxK = 24 }) {
  const ks = Array.from({ length: maxK }, (_, i) => i + 1)
  const color = (r) => {
    const t = Math.max(0, Math.min(1, (r - 0.7) / 0.3))
    return `rgba(20,184,166,${0.12 + t * 0.78})`
  }
  return (
    <div className="overflow-x-auto" role="table" aria-label="Retention by cohort and month">
      <div className="min-w-[760px]">
        <div className="mb-1.5 flex text-[11px] text-muted" role="row">
          <div className="w-28 shrink-0 pl-1" role="columnheader">Start quarter</div>
          {ks.map((k) => <div key={k} className="flex-1 text-center" role="columnheader">{k}</div>)}
        </div>
        {cohorts.map((c) => (
          <div key={c.cohort} className="mb-[3px] flex items-center" role="row">
            <div className="w-28 shrink-0 pl-1 text-xs" role="rowheader"><span className="font-semibold">{c.cohort}</span> <span className="text-muted">({c.contracts})</span></div>
            {ks.map((k) => {
              const cell = c.cells.find((x) => x.k === k)
              if (!cell) return <div key={k} className="mx-[1.5px] h-7 flex-1 rounded-[4px] bg-raised/30" role="cell" aria-label="no data" />
              const small = cell.flag === 'insufficient'
              return (
                <div key={k} role="cell" title={`${c.cohort}, month ${k}: ${fmtPct(cell.retention)} retained (${cell.at_risk} subscriptions at risk${small ? ', too few to rely on' : ''})`}
                  className="mx-[1.5px] flex h-7 flex-1 items-center justify-center rounded-[4px] text-[10px] font-semibold text-ink"
                  style={{ background: small ? 'repeating-linear-gradient(45deg,#16243A,#16243A 4px,#1d2e49 4px,#1d2e49 8px)' : color(cell.retention), opacity: small ? 0.9 : 1 }}>
                  {Math.round(cell.retention * 100)}
                </div>
              )
            })}
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[11px] text-muted">
        <span>Cell = % of the cohort still subscribed after that many monthly periods. Number in brackets = subscriptions in the cohort.</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-5 rounded-sm" style={{ background: 'repeating-linear-gradient(45deg,#16243A,#16243A 3px,#1d2e49 3px,#1d2e49 6px)' }} />fewer than 30 at risk</span>
      </div>
    </div>
  )
}

export function Gauge({ value, color = '#14B8A6' }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-raised">
      <div className="h-full rounded-full" style={{ width: `${Math.min(100, Math.max(0, value * 100))}%`, background: color }} />
    </div>
  )
}
