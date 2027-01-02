import { Ban } from 'lucide-react'
import type { AiSummary } from '@/lib/api/client'
import {
  CONFIDENCE_LABEL,
  COUNTRY_SOURCE_LABEL,
  FORMAT_LABEL,
  VERIFIED_SHORTS_UNAVAILABLE,
  countryName,
  label,
  languageName,
} from '../labels'
import { BarList } from './parts'

/** The responsive card grid used by every Overview breakdown. */
export const OVERVIEW_GRID =
  'grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3'

/**
 * Where the matching items come from, in which language and format, and how strong their AI evidence is.
 * Every list draws only what the API counted; unknown stays a visible group.
 */
export function OverviewDistribution({ s }: { s: AiSummary }) {
  return (
    <section
      aria-labelledby='distribution-title'
      className='flex flex-col gap-3'
    >
      <div>
        <h2 id='distribution-title' className='text-base font-semibold'>
          Distribution of matching videos
        </h2>
        <p className='text-sm text-muted-foreground'>
          Counts of the {s.matching} matching videos in the collected corpus;
          not the platform and not a country&apos;s audience.
        </p>
      </div>
      <div className={OVERVIEW_GRID}>
        <BarList
          title='Creator country (declared)'
          description={COUNTRY_SOURCE_LABEL.creator_declared_channel_country}
          counts={s.by_creator_country}
          name={countryName}
        />
        <BarList
          title='Discovery market'
          description={`${COUNTRY_SOURCE_LABEL.viraltrack_regional_collection} One video can be found in several markets.`}
          counts={s.by_discovery_country}
          name={countryName}
        />
        <BarList
          title='Language'
          description='Declared or detected language; unknown stays unknown'
          counts={s.by_language}
          name={languageName}
        />
        <BarList
          id='format-title'
          title='Format'
          description='By length and broadcast type'
          counts={s.by_format}
          name={(k) => label(FORMAT_LABEL, k)}
          footer={
            <div className='flex flex-col gap-1 border-t pt-2 text-xs text-muted-foreground'>
              <span className='flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm text-foreground'>
                Platform-verified Shorts
                <span className='inline-flex items-center gap-1 font-medium text-muted-foreground'>
                  <Ban aria-hidden className='size-3.5' />
                  Unavailable
                </span>
              </span>
              <span>{VERIFIED_SHORTS_UNAVAILABLE}</span>
            </div>
          }
        />
        <BarList
          title='Classification evidence'
          description='How strong the AI evidence is for the matching videos'
          counts={s.by_confidence}
          name={(k) => label(CONFIDENCE_LABEL, k)}
        />
      </div>
    </section>
  )
}
