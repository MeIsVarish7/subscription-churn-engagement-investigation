import { Download } from 'lucide-react'
import { Card, Notice } from '../../components/ui'
import { activeFilterCount } from '../../lib/api'
import { useDash } from '../../lib/hooks'
import { PageHeader } from './common'

export default function Exports() {
  const { dsId, qs, filters } = useDash()
  const n = activeFilterCount(filters)
  const items = [
    ['periods', 'Customer-period records', 'Every reconciled customer × subscription × billing-period row with outcome, usage, tickets, billing and review group.', true],
    ['review', 'Review queue', 'Pending subscriptions in the high and moderate groups with the plain-language reasons.', true],
    ['quality', 'Data-quality report', 'Corrections with counts and examples, quarantine counts and the decisions taken.', false],
    ['quarantine', 'Quarantined records', 'Every record excluded from the analysis, with the reason and original values.', false],
  ]
  return (
    <div className="enter space-y-5">
      <PageHeader title="Exports" text="Download the data behind the dashboard as CSV. Filters from the bar above are applied to the first two exports so a file always matches what you are looking at." />
      <Notice>{n ? `${n} filter${n > 1 ? 's are' : ' is'} active and will be applied to the customer-period and review-queue exports.` : 'No filters are active: exports contain the full dataset.'}</Notice>
      <div className="grid gap-4 md:grid-cols-2">
        {items.map(([k, t, d, filt]) => (
          <Card key={k} title={t} subtitle={d} action={filt ? <span className="chip border-accent/40 text-accent">follows filters</span> : <span className="chip border-line text-muted">full dataset</span>}>
            <a className="btn-secondary" href={`/api/d/${dsId}/export/${k}${filt ? qs : ''}`} download><Download className="h-4 w-4" /> Download CSV</a>
          </Card>
        ))}
      </div>
    </div>
  )
}
