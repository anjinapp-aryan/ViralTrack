import { Link } from '@tanstack/react-router'
import { ArrowRight, Lightbulb } from 'lucide-react'
import type { AiOpportunity } from '@/lib/api/client'
import { useAiOpportunities } from '@/lib/api/queries'
import { absoluteDate, fullNumber } from '@/lib/format'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  CATEGORY_LABEL,
  LEVEL_TEXT,
  countryName,
  label,
  languageName,
} from '../labels'
import { opportunitiesParams, type AiSearch } from '../search-params'
import { Loaded } from './loaded'
import { EmptyNote } from './parts'

const TOP = 3

/** Newest supporting publication first; an unknown date comes last. Equal dates keep the API's order. */
function newestFirst(data: AiOpportunity[]): AiOpportunity[] {
  const at = (o: AiOpportunity) =>
    o.newest_published_at ? Date.parse(o.newest_published_at) : -Infinity
  return [...data].sort((a, b) => {
    const [x, y] = [at(a), at(b)]
    return x === y ? 0 : y - x
  })
}

/** Words for the two levels shown here; the same wording as the Opportunities page. */
const LEVEL = LEVEL_TEXT

function Level({ name, level }: { name: string; level: string }) {
  return (
    <span className='inline-flex items-center gap-1 text-xs'>
      <span className='text-muted-foreground'>{name}:</span>
      <span
        className={
          level === 'unknown'
            ? 'rounded-full border border-dashed px-2 py-0.5 font-semibold text-muted-foreground'
            : 'rounded-full bg-secondary px-2 py-0.5 font-semibold text-secondary-foreground'
        }
      >
        {LEVEL[level] ?? level}
      </span>
    </span>
  )
}

function Row({ o }: { o: AiOpportunity }) {
  const a = o.assessment
  return (
    <li className='flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs'>
      <div className='flex flex-wrap items-center gap-1.5'>
        <Lightbulb aria-hidden className='size-4 text-primary' />
        <Badge variant='secondary'>{label(CATEGORY_LABEL, o.category)}</Badge>
        <Badge variant='outline'>{languageName(o.language_code)}</Badge>
        <Badge variant='outline'>
          {o.country ? countryName(o.country) : 'Country unknown'}
          {o.country_basis === 'creator' ? ' (creator)' : ' (market)'}
        </Badge>
      </div>
      <p className='text-sm break-words'>{o.summary}</p>
      <div className='mt-auto flex flex-wrap items-center gap-x-3 gap-y-1'>
        <span className='text-xs text-muted-foreground tabular-nums'>
          {fullNumber(o.item_count)} supporting videos
        </span>
        <span className='text-xs text-muted-foreground'>
          Newest: {absoluteDate(o.newest_published_at) ?? 'date not reported'}
        </span>
        <Level name='Freshness' level={a.freshness.level} />
        <Level name='Evidence confidence' level={a.evidence_confidence.level} />
      </div>
    </li>
  )
}

/**
 * The opportunity groups of the current filters with the newest supporting videos. The API returns the
 * best-supported groups; this only reorders them by date. The full assessment and brief stay on the Opportunities page.
 */
export function OverviewOpportunities({ search }: { search: AiSearch }) {
  const q = useAiOpportunities(opportunitiesParams(search))
  return (
    <section aria-labelledby='opps-title' className='flex flex-col gap-3'>
      <div className='flex flex-wrap items-end justify-between gap-2'>
        <div>
          <h2 id='opps-title' className='text-base font-semibold'>
            Recently discovered opportunities
          </h2>
          <p className='text-sm text-muted-foreground'>
            Up to {TOP} groups with the newest supporting videos, among the
            best-supported groups for these filters.
          </p>
        </div>
        <Button asChild variant='outline' size='sm'>
          <Link
            to='/ai/opportunities'
            search={{ ...search, page: undefined } as never}
          >
            All opportunities
            <ArrowRight aria-hidden />
          </Link>
        </Button>
      </div>
      <Loaded q={q} label='Opportunity groups'>
        {(d) =>
          d.data.length === 0 ? (
            <EmptyNote title='No opportunity yet'>
              <p>
                No group of at least {d.min_items} matching AI videos shares a
                category, format, language and country in this date range.
                Nothing is invented to fill the space.
              </p>
            </EmptyNote>
          ) : (
            <ol className='grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3'>
              {newestFirst(d.data)
                .slice(0, TOP)
                .map((o) => (
                  <Row key={o.key} o={o} />
                ))}
            </ol>
          )
        }
      </Loaded>
    </section>
  )
}
