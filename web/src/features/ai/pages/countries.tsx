import { useState } from 'react'
import { Globe2, Info, Search } from 'lucide-react'
import type { CorpusBreakdown } from '@/lib/api/client'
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
  AUDIENCE_UNAVAILABLE,
  CATEGORY_LABEL,
  CONFIDENCE_LABEL,
  COUNTRY_SOURCE_LABEL,
  FORMAT_LABEL,
  MUSIC_RULES_HINT,
  MUSIC_STYLE_LABEL,
  STATUS_LABEL,
  VOCAL_LABEL,
  countOf,
  countryName,
  label,
  languageName,
} from '../labels'
import { DEFAULT_PERIOD, countriesParams, optionParams } from '../search-params'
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

/** One group's breakdowns. Every list counts the same items: the group's matching ones. */
function Detail({
  title,
  row,
  windowLabel,
}: {
  title: string
  row: CorpusBreakdown
  windowLabel: string
}) {
  return (
    <section aria-label={title} className='flex min-w-0 flex-col gap-3'>
      <div className='flex flex-col gap-1'>
        <h2 className='text-base font-semibold'>{title}</h2>
        <SampleNote items={row.items} windowLabel={windowLabel} />
      </div>
      <div className='grid grid-cols-2 gap-3 sm:grid-cols-4'>
        <StatTile label='Collected items' value={row.items} />
        <StatTile
          label='Short-form by duration'
          value={countOf(row.by_format, 'short_form')}
        />
        <StatTile
          label='Long-form'
          value={countOf(row.by_format, 'long_form')}
        />
        <div className='flex min-h-28 flex-col gap-1 rounded-xl border bg-card p-4 shadow-xs'>
          <span className='text-xs leading-4 text-muted-foreground'>
            Newest publication
          </span>
          <span className='text-base font-semibold'>
            {absoluteDate(row.newest_published_at) ?? 'Not reported'}
          </span>
        </div>
      </div>
      <div className='grid gap-3 xl:grid-cols-2'>
        <BarList
          title='AI category'
          counts={row.by_category}
          name={(k) => label(CATEGORY_LABEL, k)}
        />
        <BarList
          title='AI status'
          counts={row.by_status}
          name={(k) => label(STATUS_LABEL, k)}
        />
        <BarList
          title='Language'
          counts={row.by_language}
          name={languageName}
        />
        <BarList
          title='Format'
          counts={row.by_format}
          name={(k) => label(FORMAT_LABEL, k)}
        />
        {row.by_music_style.length > 0 && (
          <BarList
            title='Music style'
            description={MUSIC_RULES_HINT}
            counts={row.by_music_style}
            name={(k) => label(MUSIC_STYLE_LABEL, k)}
          />
        )}
        {row.by_vocal.length > 0 && (
          <BarList
            title='Vocals'
            description='AI music items only, as the wording states'
            counts={row.by_vocal}
            name={(k) => label(VOCAL_LABEL, k)}
          />
        )}
        <BarList
          title='Classification evidence'
          description='How strong the AI evidence is for these items'
          counts={row.by_confidence}
          name={(k) => label(CONFIDENCE_LABEL, k)}
        />
      </div>
      <CountryTrend days={row.by_published_day} windowLabel={windowLabel} />
    </section>
  )
}

export function CountriesPage() {
  const { search, update, reset } = useAiSearch()
  const [query, setQuery] = useState('')
  const options = useAiSummary(optionParams(search))
  const countries = useAiCountries(countriesParams(search))
  const windowLabel =
    PERIODS.find((p) => p.value === (search.period ?? DEFAULT_PERIOD))?.label ??
    'this window'
  const selected = search.country ?? []
  const pick = (code: string) =>
    update((prev) => {
      const now = prev.country ?? []
      const next = now.includes(code)
        ? now.filter((c) => c !== code)
        : [...now, code].slice(-COMPARE_MAX)
      return { country: next.length ? next : undefined }
    })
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
                    above. {AUDIENCE_UNAVAILABLE}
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
                          {fullNumber(d.worldwide.items)}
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
                    <Detail
                      title='Worldwide (the whole collected corpus)'
                      row={d.worldwide}
                      windowLabel={windowLabel}
                    />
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
                            row={r}
                            windowLabel={windowLabel}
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
