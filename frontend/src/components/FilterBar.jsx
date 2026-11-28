import { ChevronDown, Search, SlidersHorizontal, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { activeFilterCount } from '../lib/api'
import { label } from '../lib/format'

function MultiPick({ name, options, value, onChange, render }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    const h = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  const toggle = (o) => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o])
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="select flex items-center gap-2" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)} onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
        <span className="text-muted">{name}</span>
        <span className="font-semibold">{value.length ? (value.length === 1 ? render(value[0]) : `${value.length} selected`) : 'All'}</span>
        <ChevronDown className="h-3.5 w-3.5 text-muted" />
      </button>
      {open && (
        <ul role="listbox" aria-multiselectable="true" aria-label={name} className="absolute z-30 mt-1 max-h-72 min-w-[210px] overflow-y-auto rounded-lg border border-line bg-[#0e1a2d] p-1.5 shadow-2xl">
          {options.map((o) => (
            <li key={o} role="option" aria-selected={value.includes(o)}>
              <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm hover:bg-raised">
                <input type="checkbox" className="accent-[#14B8A6]" checked={value.includes(o)} onChange={() => toggle(o)} />
                {render(o)}
              </label>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function FilterBar({ filters, setFilters, options, total, shown }) {
  const [q, setQ] = useState(filters.q || '')
  const [show, setShow] = useState(false)
  useEffect(() => setQ(filters.q || ''), [filters.q])
  useEffect(() => {
    const t = setTimeout(() => q !== (filters.q || '') && setFilters({ ...filters, q }), 350)
    return () => clearTimeout(t)
  }, [q]) // eslint-disable-line
  const months = options?.months || []
  const n = activeFilterCount(filters)
  const set = (k, v) => setFilters({ ...filters, [k]: v || undefined })
  return (
    <div className="border-b border-line bg-bg/80 px-5 py-3 backdrop-blur" role="search" aria-label="Dashboard filters">
      <div className="flex items-center justify-between lg:hidden">
        <button className="btn-secondary !py-2" onClick={() => setShow(!show)} aria-expanded={show} aria-controls="filter-panel"><SlidersHorizontal className="h-4 w-4" /> Filters{n ? ` (${n})` : ''}</button>
        <span className="text-xs text-muted" aria-live="polite">{shown !== undefined ? `${shown.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} records` : ''}</span>
      </div>
      <div id="filter-panel" className={`${show ? 'flex' : 'hidden'} mt-3 flex-wrap items-center gap-2.5 lg:mt-0 lg:flex`}>
        <div className="flex items-center gap-1.5">
          <label className="sr-only" htmlFor="df">From month</label>
          <select id="df" className="select" value={filters.date_from || ''} onChange={(e) => set('date_from', e.target.value)}>
            <option value="">From: start</option>{months.map((m) => <option key={m}>{m}</option>)}
          </select>
          <span className="text-muted">to</span>
          <label className="sr-only" htmlFor="dt">To month</label>
          <select id="dt" className="select" value={filters.date_to || ''} onChange={(e) => set('date_to', e.target.value)}>
            <option value="">To: end</option>{months.map((m) => <option key={m}>{m}</option>)}
          </select>
        </div>
        <label className="sr-only" htmlFor="bp">Billing period</label>
        <select id="bp" className="select" value={filters.period || ''} onChange={(e) => set('period', e.target.value)} title="A single monthly billing period">
          <option value="">Billing period: any</option>{months.map((m) => <option key={m}>{m}</option>)}
        </select>
        <MultiPick name="Plan" options={options?.plans || []} value={filters.plans || []} onChange={(v) => setFilters({ ...filters, plans: v })} render={(x) => x} />
        <MultiPick name="Outcome" options={options?.outcomes || []} value={filters.outcomes || []} onChange={(v) => setFilters({ ...filters, outcomes: v })} render={label} />
        <MultiPick name="Review group" options={options?.risk_groups || []} value={filters.risk_groups || []} onChange={(v) => setFilters({ ...filters, risk_groups: v })} render={label} />
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden />
          <label className="sr-only" htmlFor="cs">Search customer or subscription ID</label>
          <input id="cs" className="select w-44 !pl-8" placeholder="Customer or subscription ID" value={q} onChange={(e) => setQ(e.target.value)} maxLength={60} />
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-xs text-muted" title="Keep only records where the customer had a single active subscription, so usage and tickets are not shared">
          <input type="checkbox" className="accent-[#14B8A6]" checked={!!filters.exclude_shared} onChange={(e) => set('exclude_shared', e.target.checked)} />
          Single-subscription customers only
        </label>
        {n > 0 && <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => setFilters({})}><X className="h-3.5 w-3.5" /> Clear {n} filter{n > 1 ? 's' : ''}</button>}
        <span className="ml-auto hidden text-xs text-muted lg:inline">{shown !== undefined && total !== undefined ? `${shown.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} records` : ''}</span>
      </div>
    </div>
  )
}
