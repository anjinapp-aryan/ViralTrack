import { TriangleAlert } from 'lucide-react'
import type { CorpusMeta } from '@/lib/api/client'
import { absoluteDate, fullNumber } from '@/lib/format'
import { PERIODS } from '@/features/discover/search-params'

function periodText(period: string): string {
  return PERIODS.find((p) => p.value === period)?.label ?? period
}

function collectedText(meta: CorpusMeta): string {
  const from = absoluteDate(meta.collected_from)
  const to = absoluteDate(meta.collected_to)
  if (!from || !to) return 'collection time not reported'
  return from === to ? `collected ${from}` : `collected ${from}–${to}`
}

/** How large the sample behind every number on the page is, and over which window. */
export function OverviewSample({ meta }: { meta: CorpusMeta }) {
  return (
    <div className='flex flex-col gap-1' data-testid='overview-sample'>
      <p className='text-sm'>
        <span className='font-medium tabular-nums'>
          {fullNumber(meta.candidates_examined)} items examined
        </span>
        <span aria-hidden> · </span>
        <span>window {periodText(meta.period)}</span>
        <span aria-hidden> · </span>
        <span>{collectedText(meta)}</span>
      </p>
      {meta.candidate_limit_reached && (
        <p className='flex items-start gap-1.5 text-xs text-amber-800 dark:text-amber-300'>
          <TriangleAlert aria-hidden className='mt-px size-3.5 shrink-0' />
          <span>
            Sample limit reached: the {fullNumber(meta.candidate_limit)} most
            viewed items of the window were examined, so more items may exist
            and every count below is a lower bound.
          </span>
        </p>
      )}
    </div>
  )
}
