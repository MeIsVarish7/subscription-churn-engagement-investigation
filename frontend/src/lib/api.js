export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status }
}

async function parse(res) {
  let data = null
  const text = await res.text()
  try { data = text ? JSON.parse(text) : null } catch { data = null }
  if (!res.ok) {
    let msg = (data && (typeof data.detail === 'string' ? data.detail : data.detail?.[0]?.msg)) || `Request failed (${res.status})`
    throw new ApiError(msg, res.status)
  }
  return data
}

const base = { credentials: 'same-origin', headers: { 'X-Requested-With': 'subscope' } }

export const api = {
  get: (url, signal) => fetch(url, { ...base, signal }).then(parse),
  post: (url, body) => fetch(url, { ...base, method: 'POST', headers: { ...base.headers, 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) }).then(parse),
  del: (url) => fetch(url, { ...base, method: 'DELETE' }).then(parse),
  upload: (url, files) => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    return fetch(url, { ...base, method: 'POST', body: fd }).then(parse)
  },
}

export function filterQuery(f, extra = {}) {
  const p = new URLSearchParams()
  if (f.date_from) p.set('date_from', f.date_from)
  if (f.date_to) p.set('date_to', f.date_to)
  if (f.period) p.set('period', f.period)
  ;(f.plans || []).forEach((v) => p.append('plan', v))
  ;(f.outcomes || []).forEach((v) => p.append('outcome', v))
  ;(f.risk_groups || []).forEach((v) => p.append('risk_group', v))
  if (f.q) p.set('q', f.q)
  if (f.exclude_shared) p.set('exclude_shared', 'true')
  Object.entries(extra).forEach(([k, v]) => v !== undefined && v !== null && p.set(k, v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const activeFilterCount = (f) =>
  [f.date_from, f.date_to, f.period, f.q, f.exclude_shared].filter(Boolean).length + (f.plans?.length ? 1 : 0) + (f.outcomes?.length ? 1 : 0) + (f.risk_groups?.length ? 1 : 0)
