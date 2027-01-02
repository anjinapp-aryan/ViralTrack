import type { RadarSummary } from '@/lib/api/client'
import { fullNumber } from '@/lib/format'
import {
  CATEGORY_LABEL,
  HISTORICAL_EVIDENCE_LABEL,
  LEVEL_TEXT,
  LIFECYCLE_LABEL,
  countryName,
  label,
  languageName,
} from '../labels'
import { DistributionChart } from './radar-charts'

function KpiCard({
  label: kpiLabel,
  value,
  hint,
}: {
  label: string
  value: number
  hint: string
}) {
  return (
    <div className='flex min-w-0 flex-col gap-1 rounded-xl border bg-card p-3.5 shadow-xs'>
      <span className='text-xs text-muted-foreground'>{kpiLabel}</span>
      <span className='text-2xl font-semibold tracking-tight tabular-nums'>
        {fullNumber(value)}
      </span>
      <span className='text-[11px] text-muted-foreground'>{hint}</span>
    </div>
  )
}

/**
 * Compact Opportunity Radar overview: headline corpus counts plus six single-denominator distribution charts.
 * Every count reflects only the collected corpus returned for the current filters.
 */
export function RadarOverview({
  summary,
  minItems,
  basis,
}: {
  summary: RadarSummary
  minItems: number
  basis: 'creator' | 'discovery'
}) {
  const basisLabel =
    basis === 'creator' ? 'Creator country (self-declared)' : 'Discovery market'

  return (
    <section
      aria-labelledby='radar-overview-title'
      className='flex flex-col gap-3'
    >
      <div className='flex flex-wrap items-baseline justify-between gap-2'>
        <h2 id='radar-overview-title' className='text-base font-semibold'>
          Radar overview
        </h2>
        <p className='text-xs text-muted-foreground'>
          Corpus-only counts; not any platform’s total market; dimensions stay
          independent.
        </p>
      </div>

      <div className='grid grid-cols-2 gap-3 lg:grid-cols-4'>
        <KpiCard
          label='Qualifying opportunities'
          value={summary.total_opportunities}
          hint='Groups meeting current filters'
        />
        <KpiCard
          label='Supporting video references'
          value={summary.total_supporting_items}
          hint={`${fullNumber(summary.distinct_evidence_items)} distinct videos`}
        />
        <KpiCard
          label='Distinct creators (evidence)'
          value={summary.distinct_creators}
          hint='Across returned evidence items'
        />
        <KpiCard
          label='Minimum group size'
          value={minItems}
          hint='Threshold to form a group'
        />
      </div>

      <div className='grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3'>
        <DistributionChart
          id='radar-dist-lifecycle'
          title='Lifecycle stages'
          caption='Descriptive stage across groups'
          counts={summary.by_lifecycle}
          name={(k) => label(LIFECYCLE_LABEL, k)}
        />
        <DistributionChart
          id='radar-dist-category'
          title='Content categories'
          caption='AI categories among matching groups'
          counts={summary.by_category}
          name={(k) => label(CATEGORY_LABEL, k)}
        />
        <DistributionChart
          id='radar-dist-country'
          title='Countries'
          caption={basisLabel}
          counts={summary.by_country}
          name={countryName}
        />
        <DistributionChart
          id='radar-dist-language'
          title='Languages'
          caption='Detected or reported language'
          counts={summary.by_language}
          name={languageName}
        />
        <DistributionChart
          id='radar-dist-evidence-confidence'
          title='Evidence confidence'
          caption='Confidence level across groups'
          counts={summary.by_evidence_confidence}
          name={(k) => label(LEVEL_TEXT, k)}
        />
        <DistributionChart
          id='radar-dist-historical-evidence'
          title='Historical evidence'
          caption='Observation depth across groups'
          counts={summary.by_historical_evidence}
          name={(k) => label(HISTORICAL_EVIDENCE_LABEL, k)}
        />
      </div>
    </section>
  )
}
