export const fmtInt = (n) => (n === null || n === undefined ? '–' : Math.round(n).toLocaleString('en-US'))
export const fmtNum = (n, d = 2) => (n === null || n === undefined ? '–' : Number(n).toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: 0 }))
export const fmtPct = (n, d = 1) => (n === null || n === undefined ? '–' : `${(n * 100).toFixed(d)}%`)
export const smart = (v) => {
  if (v === null || v === undefined) return '–'
  const a = Math.abs(v)
  return a >= 100 ? Math.round(v).toLocaleString('en-US') : a >= 10 ? v.toFixed(1) : a >= 1 ? v.toFixed(2) : v.toFixed(3)
}
export const label = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ') : '')
export const COLORS = { accent: '#14B8A6', blue: '#3B82F6', warn: '#F59E0B', danger: '#EF4444', muted: '#94A3B8', violet: '#8B5CF6', ok: '#22C55E' }
export const RISK_COLOR = { high: '#EF4444', moderate: '#F59E0B', low: '#14B8A6', insufficient: '#64748B' }
export const OUTCOME_COLOR = { renewed: '#14B8A6', cancelled: '#EF4444', pending: '#3B82F6', unknown: '#64748B' }
