import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import {
  Check,
  Copy,
  ExternalLink,
  Eye,
  Lightbulb,
  Music,
  Sparkles,
} from 'lucide-react'
import type { AiOpportunities, AiOpportunity } from '@/lib/api/client'
import { absoluteDate, compactNumber, fullNumber } from '@/lib/format'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { briefText } from '../brief-text'
import {
  CATEGORY_LABEL,
  FORMAT_LABEL,
  HISTORICAL_EVIDENCE_LABEL,
  LEVEL_TEXT,
  LIFECYCLE_LABEL,
  MUSIC_STYLE_LABEL,
  STATUS_LABEL,
  THEME_STRENGTH_LABEL,
  VOCAL_LABEL,
  countryName,
  label,
  languageName,
  safeExternalUrl,
} from '../labels'
import { AI_CATEGORY_SET, type AiSearch, type Category } from '../search-params'
import { DimensionMeter } from './radar-charts'

function Field({
  name,
  children,
  className,
}: {
  name: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <div className={`flex flex-col gap-0.5 ${className ?? ''}`}>
      <dt className='text-xs font-medium text-muted-foreground'>{name}</dt>
      <dd className='text-sm'>{children}</dd>
    </div>
  )
}

function Dimension({
  name,
  level,
  children,
}: {
  name: string
  level: string
  children: React.ReactNode
}) {
  return (
    <div className='flex flex-col gap-1.5 rounded-lg border p-2.5'>
      <dt className='flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground'>
        <span>{name}</span>
        <span
          className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
            level === 'not_enough_data' || level === 'unknown'
              ? 'border border-dashed text-muted-foreground'
              : 'bg-secondary text-secondary-foreground'
          }`}
        >
          {LEVEL_TEXT[level] ?? level}
        </span>
      </dt>
      <DimensionMeter level={level} />
      <dd className='text-xs text-muted-foreground'>{children}</dd>
    </div>
  )
}

function matchSearch(o: AiOpportunity): Partial<AiSearch> {
  const fmt = o.format_type
  const search: Partial<AiSearch> = {
    basis: o.country_basis,
    format: fmt === 'short_form' || fmt === 'long_form' ? fmt : 'live_other',
  }
  if (AI_CATEGORY_SET.has(o.category))
    search.category = [o.category as Category]
  if (o.language_code) search.language = [o.language_code]
  if (o.country) search.country = [o.country]
  return search
}

function CopyBriefQuick({ o }: { o: AiOpportunity }) {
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
          : 'Copy brief'}
    </Button>
  )
}

/** Five separate dimensions; deliberately no combined rating (docs/ai-intelligence/OPPORTUNITY_ASSESSMENT.md). */
export function Assessment({
  o,
  labelPrefix = 'Assessment',
}: {
  o: AiOpportunity
  labelPrefix?: string
}) {
  const a = o.assessment
  const m = a.momentum
  const f = a.freshness
  const c = a.competition
  const e = a.evidence_confidence
  const r = a.reproducibility
  return (
    <section
      aria-label={`${labelPrefix}: ${o.brief.opportunity_title}`}
      className='flex flex-col gap-1.5'
    >
      <dl className='grid gap-2 sm:grid-cols-2 lg:grid-cols-5'>
        <Dimension name='Momentum' level={m.level}>
          {m.evidence_label && (
            <span className='mb-1 inline-block rounded-full border px-1.5 py-0.5 text-[10px] font-medium'>
              {label(HISTORICAL_EVIDENCE_LABEL, m.evidence_label)}
            </span>
          )}{' '}
          {m.reason}
        </Dimension>
        <Dimension name='Freshness' level={f.level}>
          {f.reason}
          {(f.median_age_days != null || f.recent_share != null) && (
            <span className='mt-1 block text-[11px]'>
              {f.median_age_days != null
                ? `Median age: ${f.median_age_days.toFixed(1)} d`
                : ''}
              {f.median_age_days != null && f.recent_share != null ? ' · ' : ''}
              {f.recent_share != null
                ? `Recent share: ${Math.round(f.recent_share * 100)}%`
                : ''}
            </span>
          )}
        </Dimension>
        <Dimension name='Competition' level={c.level}>
          {c.reason}
          <span className='mt-1 flex flex-wrap items-center gap-1 text-[11px]'>
            {c.creator_concentration > 0 && (
              <span>
                Creator concentration:{' '}
                {Math.round(c.creator_concentration * 100)}%
              </span>
            )}
            {c.corpus_limit_reached && (
              <Badge variant='outline' className='px-1.5 py-0 text-[10px]'>
                Corpus capped
              </Badge>
            )}
          </span>
        </Dimension>
        <Dimension name='Evidence confidence' level={e.level}>
          <ul className='flex flex-col gap-0.5'>
            {e.factors.map((factor) => (
              <li key={factor}>{factor}</li>
            ))}
          </ul>
          {(e.completeness_ratio > 0 || e.missing_signals_count > 0) && (
            <span className='mt-1 block text-[11px]'>
              {e.completeness_ratio > 0
                ? `Metadata completeness: ${Math.round(e.completeness_ratio * 100)}%`
                : ''}
              {e.completeness_ratio > 0 && e.missing_signals_count > 0
                ? ' · '
                : ''}
              {e.missing_signals_count > 0
                ? `${e.missing_signals_count} missing signals`
                : ''}
            </span>
          )}
        </Dimension>
        <Dimension name='Reproducibility' level={r.level}>
          Production difficulty: {r.production_difficulty} ({r.difficulty_basis}
          ). {r.reason}
          {r.originality_requirements &&
            r.originality_requirements.length > 0 && (
              <span className='mt-1 block text-[11px]'>
                Originality: {r.originality_requirements[0]}
              </span>
            )}
        </Dimension>
      </dl>
      <p className='text-xs text-muted-foreground'>{a.note}</p>
    </section>
  )
}

export function Brief({ o, open }: { o: AiOpportunity; open?: boolean }) {
  const b = o.brief
  return (
    <details className='rounded-lg border bg-muted/30 p-3' open={open}>
      <summary className='cursor-pointer text-sm font-medium'>
        Original creative brief
      </summary>
      <dl className='mt-3 grid gap-3 md:grid-cols-2'>
        <Field name='Opportunity'>{b.opportunity_title}</Field>
        <Field name='Country / language'>
          {b.country ? countryName(b.country) : 'Unknown'} ·{' '}
          {languageName(b.language_code)}
        </Field>
        <Field name='Category / format'>
          {label(CATEGORY_LABEL, b.category)} ·{' '}
          {label(FORMAT_LABEL, b.format_type)}
        </Field>
        <Field name='Suggested length'>{b.suggested_duration}</Field>
        <Field name='Audience hypothesis'>{b.audience_hypothesis}</Field>
        <Field name='Theme'>{b.theme}</Field>
        <Field name='Original creative angle'>
          {b.original_creative_angle}
        </Field>
        <Field name='Hook'>{b.hook_concept}</Field>
        <Field name='Story outline'>
          <ol className='list-decimal ps-4'>
            {b.story_outline.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </Field>
        {b.music_direction && (
          <Field name='Music direction'>{b.music_direction}</Field>
        )}
        <Field name='Visual direction'>{b.visual_direction}</Field>
        <Field name='Platforms'>{b.platform_recommendations.join(', ')}</Field>
        <Field name='Production difficulty'>{b.production_difficulty}</Field>
        <Field name='Tools needed'>
          <ul className='list-disc ps-4'>
            {b.tool_requirements.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </Field>
        <Field
          name='Rights and originality checklist'
          className='md:col-span-2'
        >
          <ul className='flex flex-col gap-1'>
            {b.rights_checklist.map((r) => (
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
        </Field>
      </dl>
      <p className='mt-3 text-xs text-muted-foreground'>{b.note}</p>
    </details>
  )
}

export function NoOpportunities({
  min,
  onReset,
}: {
  min: number
  onReset?: () => void
}) {
  return (
    <div className='flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground'>
      <p>
        No group of at least {min} matching AI videos shares a category, format,
        language and country in this date range. Nothing is invented to fill the
        page: collect more AI content or widen the filters.
      </p>
      {onReset && (
        <Button variant='outline' size='sm' onClick={onReset}>
          Reset filters
        </Button>
      )}
    </div>
  )
}

export function OpportunityTable({
  data,
  onInspect,
  onReset,
}: {
  data: AiOpportunities
  onInspect?: (o: AiOpportunity) => void
  onReset?: () => void
}) {
  if (data.data.length === 0)
    return <NoOpportunities min={data.min_items} onReset={onReset} />
  return (
    <div className='overflow-x-auto rounded-xl border bg-card shadow-xs'>
      <Table aria-label='Opportunity groups table'>
        <TableHeader>
          <TableRow>
            <TableHead>Opportunity</TableHead>
            <TableHead>Lifecycle</TableHead>
            <TableHead>Momentum</TableHead>
            <TableHead>Freshness</TableHead>
            <TableHead>Competition</TableHead>
            <TableHead>Evidence</TableHead>
            <TableHead>Reproducibility</TableHead>
            <TableHead className='text-end'>Items</TableHead>
            <TableHead className='text-end'>Action</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.data.map((o) => {
            const a = o.assessment
            const dims = [
              a.momentum.level,
              a.freshness.level,
              a.competition.level,
              a.evidence_confidence.level,
              a.reproducibility.level,
            ]
            return (
              <TableRow key={o.key}>
                <TableCell className='max-w-[260px] whitespace-normal'>
                  <div className='font-medium'>
                    {o.title || o.brief.opportunity_title}
                  </div>
                  <div className='mt-0.5 text-xs text-muted-foreground'>
                    {label(CATEGORY_LABEL, o.category)} ·{' '}
                    {label(FORMAT_LABEL, o.format_type)} ·{' '}
                    {languageName(o.language_code)} ·{' '}
                    {o.country ? countryName(o.country) : 'Unknown'}
                  </div>
                </TableCell>
                <TableCell>
                  {o.lifecycle ? (
                    <Badge variant='secondary'>
                      {label(LIFECYCLE_LABEL, o.lifecycle.stage)}
                    </Badge>
                  ) : (
                    <span className='text-xs text-muted-foreground'>—</span>
                  )}
                </TableCell>
                {dims.map((lvl, i) => (
                  <TableCell key={i} className='min-w-[100px]'>
                    <div className='flex flex-col gap-1'>
                      <span className='text-xs font-medium'>
                        {LEVEL_TEXT[lvl] ?? lvl}
                      </span>
                      <DimensionMeter level={lvl} />
                    </div>
                  </TableCell>
                ))}
                <TableCell className='text-end tabular-nums'>
                  {fullNumber(o.item_count)}
                </TableCell>
                <TableCell className='text-end'>
                  <div className='flex items-center justify-end gap-1'>
                    {onInspect && (
                      <Button
                        variant='outline'
                        size='sm'
                        onClick={() => onInspect(o)}
                      >
                        <Eye aria-hidden />
                        Inspect
                      </Button>
                    )}
                    <Button asChild variant='ghost' size='sm'>
                      <Link
                        to='/ai/briefs'
                        search={
                          {
                            ...matchSearch(o),
                            opp: o.key,
                          } as never
                        }
                      >
                        <Sparkles aria-hidden />
                        Studio
                      </Link>
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

export function Opportunities({
  data,
  onInspect,
  onReset,
}: {
  data: AiOpportunities
  onInspect?: (o: AiOpportunity) => void
  onReset?: () => void
}) {
  if (data.data.length === 0)
    return <NoOpportunities min={data.min_items} onReset={onReset} />
  return (
    <ol className='flex flex-col gap-4'>
      {data.data.map((o) => {
        const musicSummary = o.music_profile_summary
        const topMusicStyles = musicSummary
          ? Object.entries(musicSummary.style_counts)
              .sort((a, b) => b[1] - a[1])
              .slice(0, 2)
          : []
        const topVocal = musicSummary
          ? Object.entries(musicSummary.vocal_counts).sort(
              (a, b) => b[1] - a[1]
            )[0]
          : undefined
        const matching = matchSearch(o)
        return (
          <li
            key={o.key}
            className='flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs'
          >
            <div className='flex flex-wrap items-center gap-2'>
              <Lightbulb aria-hidden className='size-4 text-primary' />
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
              {o.lifecycle && (
                <Badge variant='secondary'>
                  {label(LIFECYCLE_LABEL, o.lifecycle.stage)}
                </Badge>
              )}
              {musicSummary && musicSummary.profiled_items > 0 && (
                <Badge variant='outline' className='gap-1'>
                  <Music aria-hidden className='size-3' />
                  {topVocal ? label(VOCAL_LABEL, topVocal[0]) : 'Music'}
                  {topMusicStyles.length > 0
                    ? ` · ${topMusicStyles.map(([s]) => label(MUSIC_STYLE_LABEL, s)).join(', ')}`
                    : ''}
                </Badge>
              )}
              <span className='text-xs text-muted-foreground tabular-nums'>
                {o.item_count} supporting videos
              </span>
            </div>

            {o.ranking_reason && (
              <p className='text-xs text-muted-foreground'>
                {o.ranking_reason}
              </p>
            )}

            <p className='text-sm'>{o.summary}</p>
            <Assessment o={o} />

            {o.theme_details && o.theme_details.length > 0 ? (
              <div className='flex flex-wrap items-center gap-1.5 text-xs'>
                <span className='text-muted-foreground'>Recurring terms:</span>
                {o.theme_details.map((t) => (
                  <span
                    key={t.term}
                    className='inline-flex items-center gap-1 rounded-full border px-2 py-0.5'
                  >
                    <span>{t.term}</span>
                    <span className='text-[10px] text-muted-foreground'>
                      {label(THEME_STRENGTH_LABEL, t.strength)} · ×{t.items}
                    </span>
                  </span>
                ))}
              </div>
            ) : (
              o.themes.length > 0 && (
                <div className='flex flex-wrap items-center gap-1.5 text-xs'>
                  <span className='text-muted-foreground'>
                    Recurring terms:
                  </span>
                  {o.themes.map((t) => (
                    <span
                      key={t.term}
                      className='rounded-full border px-2 py-0.5'
                    >
                      {t.term}{' '}
                      <span className='text-muted-foreground'>×{t.items}</span>
                    </span>
                  ))}
                </div>
              )
            )}

            <div className='flex flex-wrap items-center gap-2'>
              {onInspect && (
                <Button
                  variant='default'
                  size='sm'
                  onClick={() => onInspect(o)}
                >
                  <Eye aria-hidden />
                  Inspect details
                </Button>
              )}
              <CopyBriefQuick o={o} />
              <Button asChild variant='outline' size='sm'>
                <Link to='/ai/discover' search={matching as never}>
                  Browse matching videos
                </Link>
              </Button>
              <Button asChild variant='ghost' size='sm'>
                <Link
                  to='/ai/briefs'
                  search={{ ...matching, opp: o.key } as never}
                >
                  <Sparkles aria-hidden />
                  Open in Creative Studio
                </Link>
              </Button>
            </div>

            <details>
              <summary className='cursor-pointer text-sm text-muted-foreground hover:text-foreground'>
                Supporting evidence ({o.evidence.length})
              </summary>
              <ul className='mt-2 flex flex-col gap-1.5 text-sm'>
                {o.evidence.map((e) => {
                  const href = safeExternalUrl(e.url)
                  return (
                    <li
                      key={e.id}
                      className='flex flex-wrap items-baseline gap-x-2'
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
                        {compactNumber(e.views?.value) ?? 'views not reported'}{' '}
                        views · {absoluteDate(e.published_at) ?? 'date unknown'}{' '}
                        · {label(STATUS_LABEL, e.status)}
                      </span>
                    </li>
                  )
                })}
              </ul>
            </details>
            <Brief o={o} />
          </li>
        )
      })}
    </ol>
  )
}
