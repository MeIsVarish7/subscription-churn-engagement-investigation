import { AlertCircle, ArrowRight, Check, CheckCircle2, Download, FileSpreadsheet, Loader2, LogOut, Plus, Trash2, UploadCloud, XCircle } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Badge, Card, ConfirmDialog, Empty, ErrorState, Logo, Notice, Skeleton, Table } from '../components/ui'
import { api } from '../lib/api'
import { fmtInt, label } from '../lib/format'
import { useAuth, useFetch } from '../lib/hooks'

const STEPS = ['Upload', 'Detect', 'Map', 'Validate', 'Process', 'Analyze']
const TABLE_LABEL = { contracts: 'Subscriptions / contracts', plans: 'Plans', customers: 'Customers', invoices: 'Invoices', payments: 'Payments', usage: 'Usage events', tickets: 'Support tickets', ticket_responses: 'Ticket responses' }
const FIELD_LABEL = {
  customer_id: 'Customer ID', start_date: 'Start date', contract_id: 'Subscription ID', plan: 'Plan', end_date: 'End date', status: 'Status', plan_name: 'Plan name', price: 'Price',
  email: 'Email', name: 'Name', registration_date: 'Registration date', invoice_date: 'Invoice date', amount: 'Amount', invoice_id: 'Invoice ID', payment_date: 'Payment date', payment_id: 'Payment ID',
  event_date: 'Event date', event_type: 'Event type', http_status: 'HTTP status', created_date: 'Created date', ticket_id: 'Ticket ID', subject: 'Subject', response_date: 'Response date',
  period_start: 'Period start', outcome: 'Outcome (renewed / cancelled)', period_end: 'Period end', usage_events: 'Usage events', active_days: 'Active days', sessions: 'Sessions', tickets: 'Tickets',
  open_tickets: 'Open tickets', invoice_amount: 'Invoice amount', days_since_activity: 'Days since last activity',
}

function StatusChip({ s }) {
  const c = s === 'ready' ? '#22C55E' : s === 'processing' ? '#3B82F6' : '#EF4444'
  return <Badge color={c}>{s === 'processing' && <Loader2 className="h-3 w-3 animate-spin" />}{label(s)}</Badge>
}

function Stepper({ step }) {
  return (
    <ol className="mb-6 flex flex-wrap gap-x-2 gap-y-2" aria-label="Upload progress">
      {STEPS.map((s, i) => {
        const state = i < step ? 'done' : i === step ? 'cur' : 'todo'
        return (
          <li key={s} className="flex items-center gap-2" aria-current={state === 'cur' ? 'step' : undefined}>
            <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${state === 'done' ? 'bg-accent text-[#04201C]' : state === 'cur' ? 'border-2 border-accent text-accent' : 'border border-line text-muted'}`}>{state === 'done' ? <Check className="h-3.5 w-3.5" /> : i + 1}</span>
            <span className={`text-sm font-semibold ${state === 'todo' ? 'text-muted' : ''}`}>{s}</span>
            {i < STEPS.length - 1 && <span className="mx-1 h-px w-5 bg-line" />}
          </li>
        )
      })}
    </ol>
  )
}

/** ---- client-side mapping helpers (mirror of the server's schema) ---- */
function seedMapping(up) {
  const p = up.proposal
  if (p.mode === 'period') return { mode: 'period', period: { file: p.period.file, fields: { ...p.period.fields } } }
  return { mode: 'relational', tables: JSON.parse(JSON.stringify(p.tables)) }
}
function fileUse(mapping, file) {
  if (mapping.mode === 'period') return mapping.period.file === file ? 'periods' : 'ignore'
  for (const [t, v] of Object.entries(mapping.tables)) {
    if (t === 'usage' ? v.sources.some((s) => s.file === file) : v.file === file) return t
  }
  const viaKey = (mapping.tables.usage?.sources || []).some((s) => s.via?.key_file === file)
  return viaKey ? 'api-keys' : 'ignore'
}

function missingRequired(mapping, schema) {
  const out = []
  if (mapping.mode === 'period') {
    for (const [f, req] of Object.entries(schema.period)) if (req && !mapping.period.fields[f]) out.push(`Customer-period file: ${FIELD_LABEL[f] || f}`)
    return out
  }
  if (!mapping.tables.contracts) out.push('A subscriptions / contracts file')
  for (const [t, v] of Object.entries(mapping.tables)) {
    const specs = schema.tables[t] || {}
    const srcs = t === 'usage' ? v.sources : [v]
    srcs.forEach((s) => {
      for (const [f, req] of Object.entries(specs)) {
        if (!req) continue
        if (t === 'usage' && s.via && f === 'customer_id') continue
        if (!s.fields[f]) out.push(`${TABLE_LABEL[t]}: ${FIELD_LABEL[f] || f}`)
      }
    })
  }
  return out
}

function capsOf(mapping) {
  if (mapping.mode === 'period') {
    const f = mapping.period.fields
    return { usage: !!(f.usage_events || f.active_days || f.sessions), support: !!f.tickets, billing: !!f.invoice_amount, plans: !!f.plan }
  }
  const t = mapping.tables
  return { usage: !!t.usage, support: !!t.tickets, billing: !!(t.invoices || t.payments), plans: !!(t.plans || t.contracts?.fields?.plan) }
}

function Wizard({ onClose, onDone }) {
  const nav = useNavigate()
  const [step, setStep] = useState(0)
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [up, setUp] = useState(null)
  const [mapping, setMapping] = useState(null)
  const [name, setName] = useState('')
  const [dsId, setDsId] = useState(null)
  const [ds, setDs] = useState(null)
  const [drag, setDrag] = useState(false)
  const input = useRef(null)

  const addFiles = (list) => {
    const ok = Array.from(list).filter((f) => /\.(csv|zip)$/i.test(f.name))
    if (ok.length < list.length) setErr('Only .csv and .zip files are accepted.')
    else setErr('')
    setFiles((cur) => [...cur, ...ok].slice(0, 30))
  }

  async function analyse() {
    setBusy(true); setErr('')
    try {
      const r = await api.upload('/api/datasets/upload', files)
      setUp(r)
      setMapping(r.problems.length ? null : seedMapping(r))
      setName(files[0]?.name.replace(/\.(csv|zip)$/i, '') || 'My dataset')
      setStep(1)
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  async function start() {
    setBusy(true); setErr('')
    try {
      const r = await api.post('/api/datasets/process', { upload_id: up.upload_id, name, mapping })
      setDsId(r.id); setStep(4)
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  useEffect(() => {
    if (!dsId || step !== 4) return
    const t = setInterval(async () => {
      try {
        const d = await api.get(`/api/datasets/${dsId}`)
        setDs(d)
        if (d.status !== 'processing') { clearInterval(t); setStep(5); onDone() }
      } catch { /* keep polling */ }
    }, 1500)
    return () => clearInterval(t)
  }, [dsId, step]) // eslint-disable-line

  const setUse = (file, use) => {
    const m = JSON.parse(JSON.stringify(mapping))
    if (m.mode === 'period') return
    // remove from previous role
    for (const [t, v] of Object.entries(m.tables)) {
      if (t === 'usage') { v.sources = v.sources.filter((s) => s.file !== file); if (!v.sources.length) delete m.tables.usage } else if (v.file === file) delete m.tables[t]
    }
    if (use !== 'ignore') {
      const f = up.files.find((x) => x.file === file)
      const fields = { ...(f.candidates[use] || {}) }
      if (use === 'usage') m.tables.usage = { sources: [...(m.tables.usage?.sources || []), { file, fields }] }
      else m.tables[use] = { file, fields }
    }
    setMapping(m)
  }
  const setField = (table, srcIdx, field, col) => {
    const m = JSON.parse(JSON.stringify(mapping))
    const target = m.mode === 'period' ? m.period : table === 'usage' ? m.tables.usage.sources[srcIdx] : m.tables[table]
    if (col) target.fields[field] = col; else delete target.fields[field]
    setMapping(m)
  }

  const columnsOf = (file) => up.files.find((f) => f.file === file)?.columns || []
  const FieldGrid = ({ title, file, fields, spec, table, idx, skip }) => (
    <div className="panel p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2"><h4 className="text-sm font-bold">{title}</h4><Badge color="#3B82F6">{file}</Badge></div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(spec).filter(([f]) => f !== skip).map(([f, req]) => (
          <div key={f}>
            <label className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-muted" htmlFor={`${table}-${idx}-${f}`}>{FIELD_LABEL[f] || f}{req && <span className="text-warn" title="Required">*</span>}</label>
            <select id={`${table}-${idx}-${f}`} className="select w-full" value={fields[f] || ''} onChange={(e) => setField(table, idx, f, e.target.value)}>
              <option value="">{req ? '— choose a column —' : '— not mapped —'}</option>
              {columnsOf(file).map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
        ))}
      </div>
    </div>
  )

  const missing = mapping && up ? missingRequired(mapping, up.schema) : []
  const caps = mapping ? capsOf(mapping) : {}
  const unavailable = [!caps.usage && 'Engagement metrics and the inactivity / declining-activity rules', !caps.support && 'Support Analysis and the support-ticket rules', !caps.billing && 'Billing-adjustment checks', !caps.plans && 'Plan-level comparisons'].filter(Boolean)

  return (
    <Card title="Add your own data" subtitle="Your files stay in your private workspace. Other users can never open them." action={<button className="btn-ghost" onClick={onClose}>Close</button>}>
      <Stepper step={step} />
      {err && <div className="mb-4"><Notice tone="danger">{err}</Notice></div>}

      {step === 0 && (<div>
        <div onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files) }}
          className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${drag ? 'border-accent bg-accent/5' : 'border-line'}`}>
          <UploadCloud className="h-9 w-9 text-accent" aria-hidden />
          <p className="text-sm font-semibold">Drag and drop CSV or ZIP files here</p>
          <p className="max-w-lg text-xs leading-relaxed text-muted">Provide <strong>one flattened CSV</strong> (a customer-period file, or one row per subscription), <strong>several related CSVs</strong> (subscriptions plus any of invoices, payments, usage, tickets, customers), or <strong>ZIP files</strong> containing them. Maximum 60 MB.</p>
          <input ref={input} type="file" accept=".csv,.zip" multiple className="sr-only" id="file-in" onChange={(e) => { addFiles(e.target.files); e.target.value = '' }} />
          <label htmlFor="file-in" className="btn-secondary cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-accent">Browse files</label>
        </div>
        {files.length > 0 && (<ul className="mt-4 space-y-1.5">{files.map((f, i) => <li key={i} className="flex items-center gap-2.5 rounded-lg bg-raised/50 px-3 py-2 text-sm"><FileSpreadsheet className="h-4 w-4 text-blue" /><span className="truncate">{f.name}</span><span className="ml-auto text-xs text-muted">{(f.size / 1024).toFixed(0)} KB</span><button className="btn-ghost !p-1" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button></li>)}</ul>)}
        <div className="mt-5 flex justify-end"><button className="btn-primary" disabled={!files.length || busy} onClick={analyse}>{busy && <Loader2 className="h-4 w-4 animate-spin" />} Upload and detect <ArrowRight className="h-4 w-4" /></button></div>
      </div>)}

      {step === 1 && up && (<div className="space-y-4">
        {up.problems.map((p) => <Notice key={p} tone="danger">{p}</Notice>)}
        {up.notes.map((n) => <Notice key={n} tone="warn">{n}</Notice>)}
        <p className="text-sm text-muted">{up.proposal.mode === 'period' ? 'Subscope detected a single customer-period file (one row per customer and billing period).' : 'Subscope read these files and guessed how each one will be used. You can change this in the next step.'}</p>
        <Table caption="Detected files"><thead className="bg-raised/40"><tr><th className="th">File</th><th className="th text-right">Rows</th><th className="th">Detected as</th><th className="th">Columns</th></tr></thead>
          <tbody className="divide-y divide-line">{up.files.map((f) => {
            const use = mapping ? fileUse(mapping, f.file) : 'ignore'
            return <tr key={f.file}><td className="td font-semibold">{f.file}</td><td className="td text-right tabular-nums">{fmtInt(f.rows)}</td>
              <td className="td">{use === 'ignore' ? <Badge color="#64748B">Not used</Badge> : use === 'periods' ? <Badge color="#14B8A6">Customer-period file</Badge> : use === 'api-keys' ? <Badge color="#3B82F6">API key lookup</Badge> : <Badge color="#14B8A6">{TABLE_LABEL[use]}</Badge>}</td>
              <td className="td max-w-[380px] truncate text-xs text-muted" title={f.columns.join(', ')}>{f.columns.join(', ')}</td></tr>
          })}</tbody></Table>
        <div className="flex justify-between"><button className="btn-ghost" onClick={() => setStep(0)}>Back</button><button className="btn-primary" disabled={!!up.problems.length && !mapping} onClick={() => setStep(2)}>Continue to mapping <ArrowRight className="h-4 w-4" /></button></div>
      </div>)}

      {step === 2 && up && mapping && (<div className="space-y-4">
        {mapping.mode === 'relational' && (
          <div className="panel p-4"><h4 className="mb-3 text-sm font-bold">What is each file?</h4>
            <div className="grid gap-2.5 sm:grid-cols-2">{up.files.map((f) => {
              const use = fileUse(mapping, f.file)
              const locked = use === 'api-keys' || f.via
              return <div key={f.file} className="flex items-center gap-3"><span className="min-w-0 flex-1 truncate text-sm" title={f.file}>{f.file}</span>
                <label className="sr-only" htmlFor={`use-${f.file}`}>Role of {f.file}</label>
                <select id={`use-${f.file}`} className="select" disabled={locked} value={locked ? 'locked' : use} onChange={(e) => setUse(f.file, e.target.value)}>
                  {locked && <option value="locked">{f.via ? 'Usage (via API keys)' : 'API key lookup'}</option>}
                  <option value="ignore">Not used</option>{Object.keys(TABLE_LABEL).map((t) => <option key={t} value={t}>{TABLE_LABEL[t]}</option>)}</select></div>
            })}</div></div>)}
        {mapping.mode === 'period' ? <FieldGrid title="Customer-period columns" file={mapping.period.file} fields={mapping.period.fields} spec={up.schema.period} table="period" idx={0} /> : (
          Object.entries(mapping.tables).flatMap(([t, v]) => (t === 'usage' ? v.sources.map((s, i) => ({ t, i, file: s.file, fields: s.fields, via: s.via })) : [{ t, i: 0, file: v.file, fields: v.fields }])).map((x) => (
            <FieldGrid key={`${x.t}-${x.i}`} title={TABLE_LABEL[x.t]} file={x.file} fields={x.fields} spec={up.schema.tables[x.t]} table={x.t} idx={x.i} skip={x.via ? 'customer_id' : undefined} />)))}
        <div className="flex justify-between"><button className="btn-ghost" onClick={() => setStep(1)}>Back</button><button className="btn-primary" onClick={() => setStep(3)}>Validate <ArrowRight className="h-4 w-4" /></button></div>
      </div>)}

      {step === 3 && up && mapping && (<div className="space-y-4">
        {missing.length ? <Notice tone="danger"><strong>This mapping is incomplete.</strong> Required columns are not mapped: {missing.join('; ')}. Go back and choose them, or remove the file from the mapping.</Notice> : <Notice tone="ok">All required columns are mapped. Rows that fail validation (bad dates, orphaned IDs, duplicates) are quarantined with a reason after processing, not deleted.</Notice>}
        <div className="grid gap-3 sm:grid-cols-2">
          {[['Engagement and usage', caps.usage], ['Support tickets', caps.support], ['Billing (invoices / payments)', caps.billing], ['Plan comparison', caps.plans]].map(([l, ok]) => (
            <div key={l} className="flex items-center gap-2.5 rounded-lg border border-line px-3.5 py-2.5 text-sm">{ok ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <XCircle className="h-4 w-4 text-muted" />}<span className={ok ? '' : 'text-muted'}>{l}</span><span className="ml-auto text-xs text-muted">{ok ? 'available' : 'not available'}</span></div>))}
        </div>
        {unavailable.length > 0 && <Notice tone="warn">Because some optional information is missing, these will be unavailable or limited: {unavailable.join('; ')}. The remaining analyses still work.</Notice>}
        <div><label className="mb-1.5 block text-xs font-semibold text-muted" htmlFor="dname">Dataset name</label><input id="dname" className="input max-w-sm" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></div>
        <div className="flex justify-between"><button className="btn-ghost" onClick={() => setStep(2)}>Back</button><button className="btn-primary" disabled={!!missing.length || !name.trim() || busy} onClick={start}>{busy && <Loader2 className="h-4 w-4 animate-spin" />} Process dataset <ArrowRight className="h-4 w-4" /></button></div>
      </div>)}

      {step === 4 && (<div className="flex flex-col items-center gap-3 py-10 text-center" role="status" aria-live="polite">
        <Loader2 className="h-9 w-9 animate-spin text-accent" /><p className="text-sm font-semibold">Reconciling records and building customer periods…</p>
        <p className="max-w-md text-xs text-muted">Cleaning dates and IDs, merging duplicates, building billing periods, then storing the result. Large files can take a minute.</p></div>)}

      {step === 5 && ds && (<div className="flex flex-col items-center gap-3 py-8 text-center">
        {ds.status === 'ready' ? (<>
          <CheckCircle2 className="h-10 w-10 text-ok" /><p className="text-base font-bold">Your dataset is ready</p>
          <p className="text-sm text-muted">{fmtInt(ds.counts?.customer_periods)} customer-periods for {fmtInt(ds.counts?.unique_customers)} customers · {fmtInt(ds.counts?.quarantined)} records quarantined for review.</p>
          {ds.storage?.errors?.length > 0 && <Notice tone="warn">{ds.storage.errors.join(' ')}</Notice>}
          <button className="btn-primary mt-2" onClick={() => nav(`/d/${ds.id}`)}>Open the dashboard <ArrowRight className="h-4 w-4" /></button></>) : (<>
          <AlertCircle className="h-10 w-10 text-danger" /><p className="text-base font-bold">Processing failed</p><p className="max-w-lg text-sm text-muted">{ds.error}</p>
          <button className="btn-secondary mt-2" onClick={() => setStep(2)}>Adjust the mapping</button></>)}
      </div>)}
    </Card>
  )
}

export default function Workspace() {
  const { user, setUser } = useAuth()
  const nav = useNavigate()
  const { data, loading, error, reload } = useFetch('/api/datasets')
  const [wizard, setWizard] = useState(false)
  const [del, setDel] = useState(null)
  const [busy, setBusy] = useState(false)
  const [delErr, setDelErr] = useState('')
  const refreshRef = useCallback(() => reload(), [reload])

  useEffect(() => {
    if (!data?.datasets?.some((d) => d.status === 'processing')) return
    const t = setInterval(refreshRef, 3000)
    return () => clearInterval(t)
  }, [data, refreshRef])

  const confirmDelete = async () => {
    setBusy(true); setDelErr('')
    try { await api.del(`/api/datasets/${del.id}`); setDel(null); reload() } catch (e) { setDelErr(e.message) } finally { setBusy(false) }
  }
  const logout = async () => { await api.post('/api/auth/logout'); setUser(null); nav('/') }
  const mine = data?.datasets?.filter((d) => !d.read_only) || []
  const demo = data?.datasets?.find((d) => d.read_only)

  return (
    <div className="min-h-full">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
          <Link to="/" aria-label="Subscope home"><Logo /></Link>
          <div className="flex items-center gap-3 text-sm"><span className="hidden text-muted sm:inline">{user?.name} · {user?.email}</span><button className="btn-ghost" onClick={logout}><LogOut className="h-4 w-4" /> Log out</button></div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-5 py-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h1 className="text-2xl font-extrabold tracking-tight">Your workspace</h1><p className="mt-1 text-sm text-muted">Private datasets you have uploaded, plus the shared demo.</p></div>
          {!wizard && <button className="btn-primary" onClick={() => setWizard(true)}><Plus className="h-4 w-4" /> Add data</button>}
        </div>
        {wizard && <Wizard onClose={() => setWizard(false)} onDone={reload} />}
        {loading && !data && <Skeleton h={200} />}
        {error && <ErrorState error={error} onRetry={reload} />}
        {data && (<>
          <Card title="My datasets" pad={false}>
            <div className="p-4">
              {mine.length === 0 ? <Empty title="No datasets yet" text="Upload a CSV or ZIP to create your first private dataset. The demo below is always available." action={!wizard && <button className="btn-secondary" onClick={() => setWizard(true)}>Add data</button>} /> : (
                <Table caption="Your datasets"><thead className="bg-raised/40"><tr><th className="th">Name</th><th className="th">Created</th><th className="th">Status</th><th className="th text-right">Records</th><th className="th text-right">Actions</th></tr></thead>
                  <tbody className="divide-y divide-line">{mine.map((d) => (
                    <tr key={d.id}><td className="td"><div className="font-semibold">{d.name}</div>{d.error && <div className="mt-1 max-w-md text-xs text-danger">{d.error}</div>}</td>
                      <td className="td whitespace-nowrap text-muted">{d.created_at?.replace('T', ' ').slice(0, 16)}</td><td className="td"><StatusChip s={d.status} /></td>
                      <td className="td text-right tabular-nums">{fmtInt(d.rows)}</td>
                      <td className="td"><div className="flex justify-end gap-1.5">
                        <Link to={`/d/${d.id}`} className={`btn-secondary !px-3 !py-1.5 ${d.status !== 'ready' ? 'pointer-events-none opacity-40' : ''}`} aria-disabled={d.status !== 'ready'}>Open dashboard</Link>
                        <a href={`/api/d/${d.id}/export/periods`} download className={`btn-ghost !px-3 !py-1.5 ${d.status !== 'ready' ? 'pointer-events-none opacity-40' : ''}`}><Download className="h-4 w-4" /> Download</a>
                        <button className="btn-danger !px-3 !py-1.5" onClick={() => { setDelErr(''); setDel(d) }} disabled={d.status === 'processing'}><Trash2 className="h-4 w-4" /> Delete</button></div></td></tr>))}</tbody></Table>)}
            </div>
          </Card>
          {demo && (<Card title="Shared demo dataset" subtitle="Read-only, available to everyone. Built from the bundled sample database.">
            <div className="flex flex-wrap items-center gap-3"><StatusChip s={demo.status} /><span className="text-sm text-muted">{fmtInt(demo.rows)} customer-periods · {fmtInt(demo.counts?.unique_customers)} customers</span>
              <Link to={`/d/${demo.id}`} className="btn-secondary ml-auto">Open demo dashboard</Link></div></Card>)}
        </>)}
      </main>
      <ConfirmDialog open={!!del} danger title="Delete this dataset?" confirm="Delete dataset" busy={busy} onCancel={() => setDel(null)} onConfirm={confirmDelete}
        text={<>"{del?.name}" and all its processed records will be permanently removed from MongoDB and the local fallback. Your original files are not affected.{delErr && <span className="mt-2 block text-danger">{delErr}</span>}</>} />
    </div>
  )
}
