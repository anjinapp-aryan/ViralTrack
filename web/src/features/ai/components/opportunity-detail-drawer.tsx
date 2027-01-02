import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { Check, Copy, ExternalLink, Loader2, Sparkles } from 'lucide-react'
import type { AiOpportunity } from '@/lib/api/client'
import {
  useAiOpportunityDetail,
  useContentObservations,
} from '@/lib/api/queries'
import { absoluteDate, compactNumber, fullNumber } from '@/lib/format'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { briefText } from '../brief-text'
import {
  CATEGORY_LABEL,
  FORMAT_LABEL,
  HISTORICAL_EVIDENCE_LABEL,
  LEVEL_TEXT,
  LIFECYCLE_LABEL,
  MUSIC_STYLE_LABEL,
  OBS_SOURCE_STATUS_LABEL,
  STATUS_LABEL,
  VOCAL_LABEL,
  countryName,
  label,
  languageName,
  safeExternalUrl,
} from '../labels'
import type { AiSearch } from '../search-params'
import { Assessment } from './opportunity-list'
import { ObservationTrendChart } from './radar-charts'

function CopyBriefButton({ o }: { o: AiOpportunity }) {
  const [status, setStatus] = useState<'idle' | 'copied' | 'failed'>('idle')
  return (
    <Button
      variant='outline'
      size='sm'
      onClick={async () => {
        try {
          if (!navigator.clipboard?.writeText) {
            setStatus('failed')
            return
          }
          await navigator.clipboard.writeText(briefText(o))
          setStatus('copied')
        } catch {
          setStatus('failed')
        }
      }}
    >
      {status === 'copied' ? <Check aria-hidden /> : <Copy aria-hidden />}
      {status === 'copied'
        ? 'Copied'
        : status === 'failed'
          ? 'Copy failed'
          : 'Copy brief as text'}
    </Button>
  )
}

function ObservationInspector({ contentId }: { contentId: string }) {
  const obs = useContentObservations(contentId, { limit: 100 })
  if (obs.isPending) {
    return (
      <p className='flex items-center gap-2 text-xs text-muted-foreground'>
        <Loader2 aria-hidden className='size-3.5 animate-spin' />
        Loading observation history…
      </p>
    )
  }
  if (obs.isError) {
    return (
      <div className='rounded-lg border border-dashed p-3 text-xs text-muted-foreground'>
        <p className='font-medium text-foreground'>
          Observation history unavailable
        </p>
        <p className='mt-0.5'>
          No historical view snapshots could be loaded for this video. Nothing
          is estimated or interpolated.
        </p>
      </div>
    )
  }
  if (!obs.data) return null
  return <ObservationTrendChart series={obs.data.data} />
}

/**
 * Slide-over detail drawer for a single opportunity group, synced with `?opp=key`.
 * Falls back immediately to the list item while fetching full detail + observation previews.
 */
export function OpportunityDetailDrawer({
  oppKey,
  fallback,
  search,
  onClose,
}: {
  oppKey: string | null
  fallback: AiOpportunity | null
  search: AiSearch
  onClose: () => void
}) {
  const detail = useAiOpportunityDetail(oppKey, {
    basis: search.basis ?? 'creator',
    period: search.period,
    status: search.status,
    min_items: search.min_items,
    include_observations: search.include_obs,
  })
  const o = detail.data?.data ?? fallback
  const [selection, setSelection] = useState<{
    key: string | null
    videoId: string | null
  }>({ key: oppKey, videoId: null })
  const [requestedObsKey, setRequestedObsKey] = useState<string | null>(null)

  const selectedVideoId = selection.key === oppKey ? selection.videoId : null
  const activeVideoId =
    selectedVideoId && o?.evidence.some((e) => e.id === selectedVideoId)
      ? selectedVideoId
      : (o?.evidence[0]?.id ?? null)
  const shouldLoadSeries =
    Boolean(search.include_obs) || requestedObsKey === oppKey

  const exp = o?.explanation
  const cov = o?.observation_coverage
  const lc = o?.lifecycle
  const mp = o?.music_profile_summary
  const dr = o?.date_range
  const observationPreviews = detail.data?.observation_previews ?? []
  const observationNotes = detail.data?.observation_notes ?? []

  const seenLimitations = new Set<string>()
  const limitations: string[] = []
  for (const item of [
    ...(exp?.unknowns_and_limitations ?? []),
    ...(lc?.limitations ?? []),
    ...(o?.assessment.momentum.caveats ?? []),
  ]) {
    if (!seenLimitations.has(item)) {
      seenLimitations.add(item)
      limitations.push(item)
    }
  }

  return (
    <Sheet
      open={oppKey !== null}
      onOpenChange={(open) => {
        if (!open) {
          setRequestedObsKey(null)
          onClose()
        }
      }}
    >
      <SheetContent
        className='w-full gap-4 overflow-y-auto sm:max-w-2xl'
        onOpenAutoFocus={(e) => {
          e.preventDefault()
          ;(e.currentTarget as HTMLElement).focus()
        }}
      >
        {!o && detail.isPending && (
          <div className='p-6 text-sm text-muted-foreground'>
            Loading opportunity details…
          </div>
        )}
        {!o && detail.isError && (
          <div className='p-6 text-sm text-muted-foreground'>
            This opportunity could not be found in the current window.
          </div>
        )}
        {o && (
          <>
            <SheetHeader className='gap-2 pb-0'>
              <div className='flex flex-wrap items-center gap-1.5 pe-6'>
                <Badge variant='secondary'>
                  {label(CATEGORY_LABEL, o.category)}
                </Badge>
                <Badge variant='outline'>
                  {label(FORMAT_LABEL, o.format_type)}
                </Badge>
                <Badge variant='outline'>{languageName(o.language_code)}</Badge>
                <Badge variant='outline'>
                  {o.country ? countryName(o.country) : 'Country unknown'}
                  {o.country_basis === 'creator' ? ' (creator)' : ' (market)'}
                </Badge>
                {lc && (
                  <Badge variant='secondary'>
                    {label(LIFECYCLE_LABEL, lc.stage)}
                  </Badge>
                )}
              </div>
              <SheetTitle className='text-lg leading-snug'>
                {o.title || o.brief.opportunity_title}
              </SheetTitle>
              <SheetDescription>{o.summary}</SheetDescription>
            </SheetHeader>

            <div className='flex flex-col gap-5 px-4 pb-6'>
              {detail.isError && (
                <p
                  role='status'
                  className='rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200'
                >
                  Full details could not be refreshed from the API. Showing the
                  summary loaded from the list.
                </p>
              )}

              {/* 1. Why this is an opportunity */}
              <section className='flex flex-col gap-2'>
                <h3 className='text-sm font-semibold'>
                  1. Why this is an opportunity
                </h3>
                <p className='text-sm text-muted-foreground'>
                  {exp?.why_opportunity ?? o.summary}
                </p>
                <Assessment o={o} labelPrefix='Detail assessment' />
              </section>

              {/* 2. Supporting evidence */}
              <section className='flex flex-col gap-2'>
                <h3 className='text-sm font-semibold'>
                  2. Supporting evidence ({o.evidence.length} shown of{' '}
                  {fullNumber(o.item_count)})
                </h3>
                {exp?.supporting_evidence_summary && (
                  <p className='text-xs text-muted-foreground'>
                    {exp.supporting_evidence_summary}
                  </p>
                )}
                <div className='flex flex-wrap gap-2 text-xs'>
                  {dr && (
                    <span className='rounded-full border px-2.5 py-0.5 text-muted-foreground'>
                      Published:{' '}
                      {dr.earliest_published_at
                        ? absoluteDate(dr.earliest_published_at)
                        : 'unknown'}{' '}
                      –{' '}
                      {dr.newest_published_at
                        ? absoluteDate(dr.newest_published_at)
                        : 'unknown'}
                      {dr.undated_items > 0
                        ? ` (${dr.undated_items} undated)`
                        : ''}
                    </span>
                  )}
                  {cov && (
                    <span className='rounded-full border px-2.5 py-0.5 text-muted-foreground'>
                      Observations:{' '}
                      {label(OBS_SOURCE_STATUS_LABEL, cov.source_status)} ·{' '}
                      {label(
                        HISTORICAL_EVIDENCE_LABEL,
                        cov.historical_evidence_label
                      )}{' '}
                      ({cov.eligible_items}/{cov.requested_items} eligible)
                    </span>
                  )}
                </div>

                <ul className='flex flex-col gap-1.5 rounded-lg border p-3 text-sm'>
                  {o.evidence.map((e) => {
                    const href = safeExternalUrl(e.url)
                    return (
                      <li
                        key={e.id}
                        className='flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 border-b pb-1.5 last:border-b-0 last:pb-0'
                      >
                        {href ? (
                          <a
                            href={href}
                            target='_blank'
                            rel='noopener noreferrer'
                            className='inline-flex items-center gap-1 text-primary hover:underline'
                          >
                            {e.title ?? e.id}
                            <ExternalLink aria-hidden className='size-3' />
                          </a>
                        ) : (
                          <span className='inline-flex items-center gap-1 text-foreground'>
                            {e.title ?? e.id}
                          </span>
                        )}
                        <span className='text-xs text-muted-foreground'>
                          {e.creator_name ?? 'Unknown creator'} ·{' '}
                          {compactNumber(e.views?.value) ??
                            'views not reported'}{' '}
                          views ·{' '}
                          {absoluteDate(e.published_at) ?? 'date unknown'} ·{' '}
                          {label(STATUS_LABEL, e.status)}
                        </span>
                      </li>
                    )
                  })}
                </ul>

                {(observationPreviews.length > 0 ||
                  observationNotes.length > 0) && (
                  <div className='flex flex-col gap-2 rounded-lg border bg-muted/20 p-3'>
                    <h4 className='text-xs font-medium text-foreground'>
                      Historical observations
                    </h4>
                    {observationPreviews.length > 0 && (
                      <ul className='flex flex-col gap-1.5 text-xs'>
                        {observationPreviews.map((prev) => {
                          const title =
                            o.evidence.find((e) => e.id === prev.content_id)
                              ?.title ?? prev.content_id
                          return (
                            <li
                              key={prev.content_id}
                              className='flex flex-col gap-0.5 border-b pb-1.5 last:border-b-0 last:pb-0'
                            >
                              <div className='flex flex-wrap items-baseline justify-between gap-2'>
                                <span className='font-medium text-foreground'>
                                  {title}
                                </span>
                                <span className='text-muted-foreground tabular-nums'>
                                  {label(LEVEL_TEXT, prev.momentum_status)} ·{' '}
                                  {fullNumber(prev.observation_count)}{' '}
                                  {prev.observation_count === 1
                                    ? 'point'
                                    : 'points'}
                                  {prev.views_delta !== null
                                    ? ` · ${prev.views_delta >= 0 ? '+' : ''}${fullNumber(prev.views_delta)} views`
                                    : ''}
                                  {prev.span_hours !== null
                                    ? ` over ${prev.span_hours.toFixed(1)} h`
                                    : ''}
                                </span>
                              </div>
                              <p className='text-muted-foreground'>
                                {prev.reason}
                                {prev.negative_delta_detected
                                  ? ' Negative view delta detected.'
                                  : ''}
                              </p>
                            </li>
                          )
                        })}
                      </ul>
                    )}
                    {observationNotes.length > 0 && (
                      <ul className='flex list-disc flex-col gap-0.5 ps-4 text-[11px] text-muted-foreground'>
                        {observationNotes.map((note) => (
                          <li key={note}>{note}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {o.evidence.length > 0 && (
                  <div className='flex flex-col gap-2 pt-1'>
                    <div className='flex flex-wrap items-center justify-between gap-2'>
                      <span className='text-xs font-medium text-muted-foreground'>
                        Historical observation inspector
                      </span>
                      <div className='flex flex-wrap items-center gap-2'>
                        <select
                          aria-label='Select evidence video for observations'
                          value={activeVideoId ?? ''}
                          onChange={(e) =>
                            setSelection({
                              key: oppKey,
                              videoId: e.target.value,
                            })
                          }
                          className='h-8 max-w-xs rounded-md border bg-background px-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring'
                        >
                          {o.evidence.map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.title ?? e.id}
                            </option>
                          ))}
                        </select>
                        {!shouldLoadSeries && (
                          <Button
                            variant='outline'
                            size='sm'
                            onClick={() => setRequestedObsKey(oppKey)}
                          >
                            Load series
                          </Button>
                        )}
                      </div>
                    </div>
                    {shouldLoadSeries && activeVideoId ? (
                      <ObservationInspector contentId={activeVideoId} />
                    ) : (
                      <p className='text-xs text-muted-foreground'>
                        Click Load series to fetch raw timestamped view
                        observations for the selected video.
                      </p>
                    )}
                  </div>
                )}
              </section>

              {/* 3. What is still unknown & limitations */}
              <section className='flex flex-col gap-2'>
                <h3 className='text-sm font-semibold'>
                  3. What is still unknown &amp; limitations
                </h3>
                <ul className='flex list-disc flex-col gap-1 ps-5 text-xs text-muted-foreground'>
                  {limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                  {limitations.length === 0 && (
                    <li>
                      Counts describe the collected corpus only. Audience
                      location and creator intent are not reported.
                    </li>
                  )}
                </ul>
              </section>

              {/* 4. Original creative directions */}
              <section className='flex flex-col gap-2.5'>
                <div className='flex flex-wrap items-center justify-between gap-2'>
                  <h3 className='text-sm font-semibold'>
                    4. Original creative directions
                  </h3>
                  <div className='flex flex-wrap items-center gap-2'>
                    <Button asChild size='sm'>
                      <Link
                        to='/ai/briefs'
                        search={
                          { opp: o.key, basis: o.country_basis } as never
                        }
                      >
                        <Sparkles aria-hidden />
                        Open in Creative Studio
                      </Link>
                    </Button>
                    <CopyBriefButton o={o} />
                  </div>
                </div>

                {exp?.original_creative_directions &&
                  exp.original_creative_directions.length > 0 && (
                    <ul className='flex list-disc flex-col gap-1 ps-5 text-xs text-muted-foreground'>
                      {exp.original_creative_directions.map((dir) => (
                        <li key={dir}>{dir}</li>
                      ))}
                    </ul>
                  )}

                {mp && mp.profiled_items > 0 && (
                  <div className='flex flex-wrap items-center gap-1.5 rounded-lg border bg-muted/20 p-2.5 text-xs'>
                    <span className='font-medium'>
                      Music profile ({mp.profiled_items} items):
                    </span>
                    {Object.entries(mp.vocal_counts).map(([k, v]) => (
                      <Badge key={`v-${k}`} variant='outline'>
                        {label(VOCAL_LABEL, k)}: {v}
                      </Badge>
                    ))}
                    {Object.entries(mp.style_counts).map(([k, v]) => (
                      <Badge key={`s-${k}`} variant='secondary'>
                        {label(MUSIC_STYLE_LABEL, k)}: {v}
                      </Badge>
                    ))}
                  </div>
                )}

                <div className='flex flex-col gap-2.5 rounded-lg border bg-muted/30 p-3 text-sm'>
                  <div>
                    <span className='text-xs font-medium text-muted-foreground'>
                      Original creative angle
                    </span>
                    <p>{o.brief.original_creative_angle}</p>
                  </div>
                  <div>
                    <span className='text-xs font-medium text-muted-foreground'>
                      Hook concept
                    </span>
                    <p>{o.brief.hook_concept}</p>
                  </div>
                  <div>
                    <span className='text-xs font-medium text-muted-foreground'>
                      Story outline
                    </span>
                    <ol className='list-decimal ps-5 text-xs'>
                      {o.brief.story_outline.map((step) => (
                        <li key={step}>{step}</li>
                      ))}
                    </ol>
                  </div>
                  <div>
                    <span className='text-xs font-medium text-muted-foreground'>
                      Rights and originality checklist
                    </span>
                    <ul className='mt-1 flex flex-col gap-1 text-xs'>
                      {o.brief.rights_checklist.map((r) => (
                        <li key={r} className='flex gap-2'>
                          <input
                            type='checkbox'
                            className='mt-0.5 size-4 accent-primary'
                            aria-label={r}
                          />
                          <span>{r}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                  <p className='text-xs text-muted-foreground'>
                    {o.brief.note}
                  </p>
                </div>
              </section>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
