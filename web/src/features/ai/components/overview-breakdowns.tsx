import { Link } from '@tanstack/react-router'
import { ArrowRight } from 'lucide-react'
import type { AiSummary } from '@/lib/api/client'
import { fullNumber } from '@/lib/format'
import {
  CATEGORY_LABEL,
  MUSIC_RULES_HINT,
  MUSIC_STYLE_LABEL,
  VOCAL_LABEL,
  label,
} from '../labels'
import type { AiSearch, Category } from '../search-params'
import { OVERVIEW_GRID } from './overview-distribution'
import { BarList, EmptyNote, Panel } from './parts'

const MUSIC: readonly Category[] = ['AI_MUSIC_VIDEO', 'AI_MUSIC_AUDIO']
const VIDEO: readonly Category[] = ['AI_VIDEO_WITH_MUSIC', 'AI_NORMAL_VIDEO']

/**
 * The categories of `group` the current filter lets through. A category the user filtered out is not
 * shown at all, so it never reads as a zero.
 */
function inScope(group: readonly Category[], search: AiSearch) {
  const chosen = search.category
  return chosen?.length ? group.filter((c) => chosen.includes(c)) : group
}

/** by_category covers every matching video, so a category it does not list has none: a real zero. */
function countIn(s: AiSummary, key: string): number {
  return s.by_category.find((c) => c.key === key)?.count ?? 0
}

function hasAny(s: AiSummary, group: readonly Category[]) {
  return group.some((c) => countIn(s, c) > 0)
}

function CategoryCounts({
  s,
  categories,
  title,
  description,
  to,
  search,
}: {
  s: AiSummary
  categories: readonly Category[]
  title: string
  description: string
  to: string
  search: AiSearch
}) {
  return (
    <Panel title={title} description={description}>
      <dl className='grid grid-cols-2 gap-3'>
        {categories.map((c) => (
          <div key={c} className='flex flex-col gap-0.5'>
            <dt className='text-xs text-muted-foreground'>
              {label(CATEGORY_LABEL, c)}
            </dt>
            <dd className='text-2xl font-semibold tracking-tight tabular-nums'>
              {fullNumber(countIn(s, c))}
            </dd>
          </div>
        ))}
      </dl>
      <Link
        to={to}
        search={{ ...search, page: undefined } as never}
        className='mt-auto inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline'
      >
        Inspect these videos
        <ArrowRight aria-hidden className='size-3.5' />
      </Link>
    </Panel>
  )
}

export function MusicBreakdown({
  s,
  search,
}: {
  s: AiSummary
  search: AiSearch
}) {
  const categories = inScope(MUSIC, search)
  const any = hasAny(s, categories) || s.by_music_style.length > 0
  return (
    <section aria-labelledby='music-title' className='flex flex-col gap-3'>
      <div>
        <h2 id='music-title' className='text-base font-semibold'>
          AI music breakdown
        </h2>
        <p className='text-sm text-muted-foreground'>{MUSIC_RULES_HINT}</p>
      </div>
      {categories.length === 0 || !any ? (
        <EmptyNote title='No AI music matches these filters'>
          <p>
            None of the matching videos is classified as an AI music video or AI
            music / audio, so there is no style or vocal breakdown to show. This
            is not a count of zero styles: there is nothing to describe.
          </p>
        </EmptyNote>
      ) : (
        <div className={OVERVIEW_GRID}>
          <CategoryCounts
            s={s}
            categories={categories}
            title='Music video vs music / audio'
            description='Matching AI music, by what the product is'
            to='/ai/music'
            search={search}
          />
          <BarList
            title='Music style'
            description='One video with several styles counts once in each'
            counts={s.by_music_style}
            name={(k) => label(MUSIC_STYLE_LABEL, k)}
          />
          <BarList
            title='Vocals'
            description='Vocal or instrumental, as the wording states'
            counts={s.by_vocal}
            name={(k) => label(VOCAL_LABEL, k)}
          />
        </div>
      )}
    </section>
  )
}

export function VideoBreakdown({
  s,
  search,
}: {
  s: AiSummary
  search: AiSearch
}) {
  const categories = inScope(VIDEO, search)
  return (
    <section aria-labelledby='video-title' className='flex flex-col gap-3'>
      <div>
        <h2 id='video-title' className='text-base font-semibold'>
          AI video breakdown
        </h2>
        <p className='text-sm text-muted-foreground'>
          AI visuals where the video, not the music, is the product.
        </p>
      </div>
      {categories.length === 0 || !hasAny(s, categories) ? (
        <EmptyNote title='No AI video matches these filters'>
          <p>
            None of the matching videos is classified as an AI video with
            soundtrack or an AI story / explainer.
          </p>
        </EmptyNote>
      ) : (
        <div className={OVERVIEW_GRID}>
          <CategoryCounts
            s={s}
            categories={categories}
            title='With soundtrack vs story / explainer'
            description='Matching AI video, by category'
            to='/ai/video'
            search={search}
          />
        </div>
      )}
    </section>
  )
}
