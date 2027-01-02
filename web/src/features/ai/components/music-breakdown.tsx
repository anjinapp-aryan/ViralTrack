import { Info } from 'lucide-react'
import type { AiSummary } from '@/lib/api/client'
import { fullNumber } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import {
  MUSIC_RULES_HINT,
  MUSIC_STYLE_LABEL,
  VOCAL_LABEL,
  countOf,
} from '../labels'
import { MUSIC_STYLES, VOCALS, type AiSearch } from '../search-params'

type Props = {
  /** The music page's scoped summary (both music categories, every other filter applied). */
  summary: AiSummary | undefined
  pending: boolean
  failed: boolean
  onRetry: () => void
  search: AiSearch
  onChange: (
    patch: Partial<AiSearch> | ((prev: AiSearch) => Partial<AiSearch>)
  ) => void
}

function toggle<T>(list: readonly T[] | undefined, value: T): T[] | undefined {
  const set = new Set(list ?? [])
  if (set.has(value)) set.delete(value)
  else set.add(value)
  return set.size ? [...set] : undefined
}

function CountChips({
  label,
  values,
  names,
  counts,
  selected,
  onToggle,
}: {
  label: string
  values: readonly string[]
  names: Record<string, string>
  counts: AiSummary['by_vocal'] | undefined
  selected: readonly string[]
  onToggle: (value: string) => void
}) {
  return (
    <div role='group' aria-label={label} className='flex flex-col gap-1.5'>
      <span className='text-[11px] font-medium tracking-wide text-muted-foreground uppercase'>
        {label}
      </span>
      <div className='flex flex-wrap gap-1.5'>
        {values.map((v) => {
          const on = selected.includes(v)
          const unstated = v === 'UNSPECIFIED' || v === 'UNKNOWN'
          return (
            <button
              key={v}
              type='button'
              aria-pressed={on}
              onClick={() => onToggle(v)}
              className={cn(
                'inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[13px] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring',
                unstated && !on && 'border-dashed',
                on
                  ? 'border-primary bg-primary/15 font-medium text-foreground'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              {names[v] ?? v}{' '}
              <span className='tabular-nums'>
                ({counts ? fullNumber(countOf(counts, v)) : '…'})
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

/**
 * Styles and vocal presence of the AI music items, counted by the backend from explicit wording only. The
 * chips are also the style and vocal filters (several can be chosen; an item matching any of them is kept).
 */
export function MusicBreakdown({
  summary,
  pending,
  failed,
  onRetry,
  search,
  onChange,
}: Props) {
  const narrowed = Boolean(search.style?.length || search.vocal?.length)
  return (
    <section
      aria-labelledby='music-breakdown-title'
      className='flex flex-col gap-3 rounded-xl border bg-card p-3 shadow-xs sm:p-4'
    >
      <div className='flex flex-col gap-0.5'>
        <h2 id='music-breakdown-title' className='text-sm font-semibold'>
          Music style and vocals
        </h2>
        <p className='text-xs text-muted-foreground' data-testid='music-sample'>
          {summary
            ? `${fullNumber(summary.matching)} AI music ${summary.matching === 1 ? 'item' : 'items'} in the collected corpus, both music categories, with the current filters${narrowed ? ' (including the style and vocal choice)' : ''}. An item can name more than one style.`
            : pending
              ? 'Counting the AI music items…'
              : 'Counts unavailable.'}
        </p>
      </div>
      {failed && !summary ? (
        <div className='flex flex-wrap items-center gap-2 text-sm text-muted-foreground'>
          The music breakdown could not be loaded.
          <Button variant='outline' size='sm' onClick={onRetry}>
            Retry breakdown
          </Button>
        </div>
      ) : (
        <div className='flex flex-wrap gap-x-6 gap-y-3'>
          <CountChips
            label='Music style'
            values={MUSIC_STYLES}
            names={MUSIC_STYLE_LABEL}
            counts={summary?.by_music_style}
            selected={search.style ?? []}
            onToggle={(v) =>
              onChange((prev) => ({
                style: toggle(prev.style, v as (typeof MUSIC_STYLES)[number]),
              }))
            }
          />
          <CountChips
            label='Vocals'
            values={VOCALS}
            names={VOCAL_LABEL}
            counts={summary?.by_vocal}
            selected={search.vocal ?? []}
            onToggle={(v) =>
              onChange((prev) => ({
                vocal: toggle(prev.vocal, v as (typeof VOCALS)[number]),
              }))
            }
          />
        </div>
      )}
      <p className='flex items-start gap-1.5 text-xs text-muted-foreground'>
        <Info aria-hidden className='mt-0.5 size-3.5 shrink-0' />
        {MUSIC_RULES_HINT}
      </p>
    </section>
  )
}
