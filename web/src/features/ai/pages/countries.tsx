import { useState } from 'react'
import { Globe2, Info, Search } from 'lucide-react'
import type { Count, CountryRow } from '@/lib/api/client'
import { useAiCountries, useAiSummary } from '@/lib/api/queries'
import { absoluteDate, fullNumber } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { PERIODS } from '@/features/discover/search-params'
import { AiFilters } from '../components/ai-filters'
import { CountryCompare } from '../components/country-compare'
import { CountryTrend } from '../components/country-trend'
import { CountryVideos } from '../components/country-videos'
import { Loaded } from '../components/loaded'
import { BarList, CorpusStrip, EmptyNote, StatTile } from '../components/parts'
import {
  CATEGORY_LABEL,
  COUNTRY_SOURCE_LABEL,
  FORMAT_LABEL,
  MUSIC_RULES_HINT,
  MUSIC_STYLE_LABEL,
  STATUS_LABEL,
  countOf,
  countryName,
  label,
  languageName,
} from '../labels'
import {
  DEFAULT_PERIOD,
  countriesParams,
  optionParams,
  summaryParams,
} from '../search-params'
import { useAiSearch } from '../use-ai-search'

const COMPARE_MAX = 4

type Basis = 'creator' | 'discovery'

/** The 'unknown' row is kept as its own group: never dropped, never spread over countries. */
function placeName(code: string, basis: Basis): string {
  if (code !== 'unknown') return countryName(code)
  return basis === 'creator'
    ? 'Unknown (not declared)'
    : "Outside ViralTrack's regional collections"
}

function addDays(rows: CountryRow[]): Count[] {
  const days = new Map<string, number>()
  for (const r of rows)
    for (const d of r.by_published_day)
      days.set(d.key, (days.get(d.key) ?? 0) + d.count)
  return [...days].map(([key, count]) => ({ key, count }))
}

function newest(rows: CountryRow[]): string | null {
  const all = rows
    .map((r) => r.newest_published_at)
    .filter((d): d is string => !!d)
    .sort()
  return all[all.length - 1] ?? null
}

function SampleNote({
  items,
  windowLabel,
}: {
  items: number
  windowLabel: string
}) {
  return (
    <p className='text-xs text-muted-foreground'>
      {fullNumber(items)} collected AI items in {windowLabel.toLowerCase()};
      counts describe ViralTrack&apos;s collected corpus, not the country&apos;s
      market.
    </p>
  )
}

function Detail({
  title,
  items,
  windowLabel,
  newestAt,
  category,
  format,
  language,
  status,
  music,
  days,
  daysNote,
}: {
  title: string
  items: number
  windowLabel: string
  newestAt: string | null
  category: Count[]
  format: Count[]
  language: Count[]
  status: Count[]
  music: Count[]
  days: Count[] | null
  daysNote?: string
}) {
  const hasMusic = music.some((c) => c.count > 0)
  return (
    <section aria-label={title} className='flex min-w-0 flex-col gap-3'>
      <div className='flex flex-col gap-1'>
        <h2 className='text-base font-semibold'>{title}</h2>
        <SampleNote items={items} windowLabel={windowLabel} />
      </div>
      <div className='grid grid-cols-2 gap-3 sm:grid-cols-4'>
        <StatTile label='Collected items' value={items} />
        <StatTile
          label='Short-form by duration'
          value={countOf(format, 'short_form')}
        />
        <StatTile label='Long-form' value={countOf(format, 'long_form')} />
        <div className='flex min-h-28 flex-col gap-1 rounded-xl border bg-card p-4 shadow-xs'>
          <span className='text-xs leading-4 text-muted-foreground'>
            Newest publication
          </span>
          <span className='text-base font-semibold'>
            {absoluteDate(newestAt) ?? 'Not reported'}
          </span>
        </div>
      </div>
      <div className='grid gap-3 xl:grid-cols-2'>
        <BarList
          title='AI category'
          counts={category}
          name={(k) => label(CATEGORY_LABEL, k)}
        />
        <BarList
          title='AI status'
          counts={status}
          name={(k) => label(STATUS_LABEL, k)}
        />
        <BarList title='Language' counts={language} name={languageName} />
        <BarList
          title='Format'
          counts={format}
          name={(k) => label(FORMAT_LABEL, k)}
        />
        {hasMusic && (
          <BarList
            title='Music style'
            description={MUSIC_RULES_HINT}
            counts={music}
            name={(k) => label(MUSIC_STYLE_LABEL, k)}
          />
        )}
      </div>
      {days ? (
        <CountryTrend days={days} windowLabel={windowLabel} />
      ) : (
        <EmptyNote title='Recent discoveries by publication day'>
          {daysNote}
        </EmptyNote>
      )}
    </section>
  )
}

export function CountriesPage() {
  const { search, update, reset } = useAiSearch()
  const [query, setQuery] = useState('')
  const options = useAiSummary(optionParams(search))
  const countries = useAiCountries(countriesParams(search))
  const worldwide = useAiSummary(
    summaryParams({ ...search, country: undefined })
  )
  const windowLabel =
    PERIODS.find((p) => p.value === (search.period ?? DEFAULT_PERIOD))?.label ??
    'this window'
  const selected = search.country ?? []
  const pick = (code: string) => {
    const next = selected.includes(code)
      ? selected.filter((c) => c !== code)
      : [...selected, code].slice(-COMPARE_MAX)
    update({ country: next.length ? next : undefined })
  }
  return (
    <>
      <AiFilters
        search={search}
        countries={undefined}
        languages={options.data?.by_language}
        onChange={update}
        onReset={reset}
        hideCountry
      />
      <Loaded q={countries} label='Countries'>
        {(d) => {
          const rows = d.data
          const name = (code: string) => placeName(code, d.basis)
          const needle = query.trim().toLowerCase()
          const shown = rows.filter((r) =>
            `${name(r.country)} ${r.country}`.toLowerCase().includes(needle)
          )
          const picked = rows.filter((r) => selected.includes(r.country))
          const missing = selected.filter(
            (c) => !rows.some((r) => r.country === c)
          )
          const w = worldwide.data
          return (
            <>
              <CorpusStrip meta={d.meta} />
              <div
                className='flex items-start gap-2 rounded-xl border border-primary/40 bg-primary/5 p-3 text-sm'
                data-testid='country-source'
              >
                <Info aria-hidden className='mt-0.5 size-4 shrink-0' />
                <p>
                  <span className='font-semibold'>
                    {d.basis === 'creator'
                      ? 'Counting by creator country. '
                      : 'Counting by discovery market. '}
                  </span>
                  {label(COUNTRY_SOURCE_LABEL, d.country_source)}{' '}
                  <span className='text-muted-foreground'>
                    The two bases are never mixed; switch with Country basis
                    above.
                  </span>
                </p>
              </div>
              <div className='grid gap-5 lg:grid-cols-[18rem_1fr]'>
                <aside
                  aria-label='Countries'
                  className='flex min-w-0 flex-col gap-2'
                >
                  <label className='relative'>
                    <span className='sr-only'>Search countries</span>
                    <Search
                      aria-hidden
                      className='absolute start-2.5 top-2.5 size-4 text-muted-foreground'
                    />
                    <input
                      type='search'
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder='Search countries'
                      aria-describedby='country-search-hint'
                      className='h-9 w-full rounded-md border bg-background ps-8 pe-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring'
                    />
                  </label>
                  <p
                    id='country-search-hint'
                    className='text-xs text-muted-foreground'
                  >
                    Select up to {COMPARE_MAX} to compare. Counts are collected
                    items per country.
                  </p>
                  <p role='status' className='sr-only'>
                    {shown.length} of {rows.length} countries shown
                  </p>
                  <ul className='flex max-h-[28rem] flex-col gap-0.5 overflow-auto rounded-xl border bg-card p-1.5'>
                    <li>
                      <button
                        type='button'
                        aria-pressed={selected.length === 0}
                        onClick={() => update({ country: undefined })}
                        className={cn(
                          'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-start text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
                          selected.length === 0
                            ? 'bg-primary/15 font-medium'
                            : 'hover:bg-muted'
                        )}
                      >
                        <Globe2 aria-hidden className='size-4' />
                        <span className='flex-1'>Worldwide</span>
                        <span className='text-muted-foreground tabular-nums'>
                          {w ? fullNumber(w.matching) : '…'}
                        </span>
                      </button>
                    </li>
                    {shown.map((r) => (
                      <li key={r.country}>
                        <button
                          type='button'
                          aria-pressed={selected.includes(r.country)}
                          onClick={() => pick(r.country)}
                          className={cn(
                            'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-start text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
                            selected.includes(r.country)
                              ? 'bg-primary/15 font-medium'
                              : 'hover:bg-muted',
                            r.country === 'unknown' && 'italic'
                          )}
                        >
                          <span className='min-w-0 flex-1 truncate'>
                            {name(r.country)}
                          </span>
                          <span className='text-muted-foreground tabular-nums'>
                            {fullNumber(r.items)}
                          </span>
                        </button>
                      </li>
                    ))}
                    {shown.length === 0 && (
                      <li className='px-2 py-1.5 text-sm text-muted-foreground'>
                        {rows.length === 0
                          ? 'No country has matching videos in this date range.'
                          : 'No country matches the search.'}
                      </li>
                    )}
                  </ul>
                </aside>
                <div className='flex min-w-0 flex-col gap-4'>
                  {missing.length > 0 && (
                    <p className='text-sm text-muted-foreground'>
                      No collected item in {windowLabel.toLowerCase()} for{' '}
                      {missing.map(name).join(', ')}.
                    </p>
                  )}
                  {rows.length === 0 ? (
                    <EmptyNote
                      title='No collected AI items match'
                      actions={
                        <Button variant='outline' size='sm' onClick={reset}>
                          Reset filters
                        </Button>
                      }
                    >
                      No collected item matches these filters in{' '}
                      {windowLabel.toLowerCase()}. Try a longer period or fewer
                      filters.
                    </EmptyNote>
                  ) : picked.length === 0 ? (
                    w ? (
                      <Detail
                        title='Worldwide (the whole collected corpus)'
                        items={w.matching}
                        windowLabel={windowLabel}
                        newestAt={newest(rows)}
                        category={w.by_category}
                        format={w.by_format}
                        language={w.by_language}
                        status={w.by_status}
                        music={w.by_music_style}
                        days={d.basis === 'creator' ? addDays(rows) : null}
                        daysNote='Shown per market only: one video can be found in several markets.'
                      />
                    ) : null
                  ) : (
                    <>
                      {picked.length > 1 && (
                        <CountryCompare rows={picked} name={name} />
                      )}
                      <div
                        className={cn(
                          'grid gap-5',
                          picked.length > 1 && '2xl:grid-cols-2'
                        )}
                      >
                        {picked.map((r) => (
                          <Detail
                            key={r.country}
                            title={name(r.country)}
                            items={r.items}
                            windowLabel={windowLabel}
                            newestAt={r.newest_published_at}
                            category={r.by_category}
                            format={r.by_format}
                            language={r.by_language}
                            status={r.by_status}
                            music={r.by_music_style}
                            days={r.by_published_day}
                          />
                        ))}
                      </div>
                      <CountryVideos
                        search={{
                          ...search,
                          basis: d.basis,
                          country: picked.map((r) => r.country),
                        }}
                        title={picked.map((r) => name(r.country)).join(', ')}
                      />
                    </>
                  )}
                </div>
              </div>
            </>
          )
        }}
      </Loaded>
    </>
  )
}
