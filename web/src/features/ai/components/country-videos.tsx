import { Link } from '@tanstack/react-router'
import { ArrowRight, ExternalLink } from 'lucide-react'
import type { AiVideo } from '@/lib/api/client'
import { useAiContent } from '@/lib/api/queries'
import { absoluteDate, compactNumber, fullNumber } from '@/lib/format'
import {
  CONFIDENCE_LABEL,
  STATUS_LABEL,
  countryName,
  label,
  languageName,
} from '../labels'
import { contentParams, type AiSearch } from '../search-params'
import { Loaded } from './loaded'
import { EmptyNote } from './parts'

const SHOWN = 12
const LINK =
  'inline-flex items-center gap-1 rounded-md text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring'

const SOURCE_SHORT: Record<string, string> = {
  creator_declared_channel_country: 'declared by the channel, unverified',
  viraltrack_regional_collection: 'ViralTrack regional collection',
}

const LANGUAGE_SOURCE: Record<string, string> = {
  platform_metadata_or_data_source_text_detection:
    'platform metadata or text detection',
}

function source(map: Record<string, string>, key: string | null): string {
  if (!key) return 'source not reported'
  return map[key] ?? key.replace(/_/g, ' ')
}

function VideoRow({ item }: { item: AiVideo }) {
  const { video, classification: c, country } = item
  const views = compactNumber(video.metrics.views?.value)
  const title = video.title ?? 'Untitled video'
  return (
    <li className='flex min-w-0 flex-col gap-1.5 rounded-lg border bg-background p-3'>
      <div className='flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1'>
        <a
          href={video.url}
          target='_blank'
          rel='noopener noreferrer'
          className='inline-flex min-w-0 items-center gap-1 font-medium break-words outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring'
        >
          <span className='line-clamp-2'>{title}</span>
          <ExternalLink aria-hidden className='size-3.5 shrink-0' />
          <span className='sr-only'>(opens the platform in a new tab)</span>
        </a>
      </div>
      <p className='text-xs text-muted-foreground'>
        {video.creator.name ?? 'Unknown creator'} ·{' '}
        {views ? `${views} views` : 'views not reported'} ·{' '}
        {absoluteDate(video.published_at) ?? 'publication not reported'} ·{' '}
        {label(STATUS_LABEL, c.status)}
      </p>
      <dl className='grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-xs'>
        <dt className='text-muted-foreground'>Creator country</dt>
        <dd className='min-w-0 break-words'>
          {country.creator_country
            ? `${countryName(country.creator_country)} (${source(SOURCE_SHORT, country.creator_country_source)}; ${label(CONFIDENCE_LABEL, country.creator_country_confidence)})`
            : `Not declared (${label(CONFIDENCE_LABEL, country.creator_country_confidence)})`}
        </dd>
        <dt className='text-muted-foreground'>Discovered in</dt>
        <dd className='min-w-0 break-words'>
          {country.discovery_countries.length
            ? `${country.discovery_countries.map(countryName).join(', ')} (${source(SOURCE_SHORT, country.discovery_source)})`
            : "Outside ViralTrack's regional collections"}
        </dd>
        <dt className='text-muted-foreground'>Language</dt>
        <dd className='min-w-0 break-words'>
          {languageName(country.language_code)}
          {country.language_code &&
            ` (${source(LANGUAGE_SOURCE, country.language_source)})`}
        </dd>
      </dl>
    </li>
  )
}

/**
 * The most viewed collected items behind the selected countries, filtered on the same country basis and the
 * other active filters. Shows the first page only and links to the full list.
 */
export function CountryVideos({
  search,
  title,
}: {
  search: AiSearch
  title: string
}) {
  const q = useAiContent({
    ...contentParams({ ...search, sort: 'views', page: 1 }),
    page_size: SHOWN,
  })
  return (
    <section
      aria-labelledby='country-videos-title'
      className='flex flex-col gap-3'
    >
      <div className='flex flex-wrap items-baseline justify-between gap-2'>
        <div>
          <h2 id='country-videos-title' className='text-base font-semibold'>
            Supporting videos
          </h2>
          <p className='text-xs text-muted-foreground'>{title}</p>
        </div>
        <div className='flex flex-wrap gap-x-4 gap-y-1'>
          <Link
            to='/ai/discover'
            search={{ ...search, sort: 'views', page: undefined } as never}
            className={LINK}
          >
            Browse all in Discover
            <ArrowRight aria-hidden className='size-3.5' />
          </Link>
          <Link
            to='/ai/opportunities'
            search={{ ...search, page: undefined } as never}
            className={LINK}
          >
            Opportunities here
            <ArrowRight aria-hidden className='size-3.5' />
          </Link>
        </div>
      </div>
      <Loaded q={q} label='Supporting video list'>
        {(d) =>
          d.data.length === 0 ? (
            <EmptyNote title='No supporting videos'>
              No collected item matches this country and the active filters.
            </EmptyNote>
          ) : (
            <>
              <p className='text-xs text-muted-foreground'>
                The {fullNumber(d.data.length)} most viewed of{' '}
                {fullNumber(d.meta.total)} matching collected items.
              </p>
              <ul className='grid gap-2 md:grid-cols-2'>
                {d.data.map((item) => (
                  <VideoRow key={item.video.id} item={item} />
                ))}
              </ul>
            </>
          )
        }
      </Loaded>
    </section>
  )
}
