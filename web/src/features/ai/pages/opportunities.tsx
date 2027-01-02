import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useAiOpportunities, useAiSummary } from '@/lib/api/queries'
import { fullNumber } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { AiFilters } from '../components/ai-filters'
import { Loaded } from '../components/loaded'
import { OpportunityDetailDrawer } from '../components/opportunity-detail-drawer'
import { Opportunities, OpportunityTable } from '../components/opportunity-list'
import { CorpusStrip } from '../components/parts'
import { RadarOverview } from '../components/radar-overview'
import { RadarToolbar } from '../components/radar-toolbar'
import { opportunitiesParams, optionParams } from '../search-params'
import { useAiSearch } from '../use-ai-search'

export function OpportunitiesPage() {
  const { search, update, reset } = useAiSearch()
  const basis = search.basis ?? 'creator'
  const options = useAiSummary(optionParams(search))
  const opps = useAiOpportunities(opportunitiesParams(search))
  const o = options.data
  const selectedOpp = search.opp
    ? (opps.data?.data.find((item) => item.key === search.opp) ?? null)
    : null

  return (
    <>
      <AiFilters
        search={search}
        countries={
          basis === 'creator' ? o?.by_creator_country : o?.by_discovery_country
        }
        languages={o?.by_language}
        onChange={update}
        onReset={reset}
      />
      <RadarToolbar search={search} onChange={update} />
      <Loaded q={opps} label='Opportunities'>
        {(d) => {
          const totalPages = Math.max(
            1,
            Math.ceil((d.total || d.data.length) / Math.max(1, d.page_size))
          )
          return (
            <>
              <CorpusStrip meta={d.meta} />
              <p className='text-sm text-muted-foreground'>
                Groups of at least {d.min_items} matching AI videos that share a
                category, format, language and{' '}
                {d.basis === 'creator' ? 'creator country' : 'discovery market'}
                . Each dimension is reported separately, with no combined rating
                and no prediction.
              </p>
              {d.summary && (
                <RadarOverview
                  summary={d.summary}
                  minItems={d.min_items}
                  basis={d.basis}
                />
              )}
              <section
                aria-labelledby='radar-results-title'
                className='flex flex-col gap-3'
              >
                <div className='flex flex-wrap items-baseline justify-between gap-2'>
                  <h2
                    id='radar-results-title'
                    className='text-base font-semibold'
                  >
                    Opportunity groups ({fullNumber(d.total || d.data.length)})
                  </h2>
                  {d.returned > 0 && (
                    <span className='text-xs text-muted-foreground tabular-nums'>
                      Showing {(d.page - 1) * d.page_size + 1}–
                      {(d.page - 1) * d.page_size + d.returned}
                    </span>
                  )}
                </div>
                {d.returned === 0 && d.total > 0 && d.page > 1 ? (
                  <div className='flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground'>
                    <p>
                      <strong className='font-medium text-foreground'>
                        Page is beyond filtered results
                      </strong>
                      . There {d.total === 1 ? 'is' : 'are'}{' '}
                      {fullNumber(d.total)} matching{' '}
                      {d.total === 1 ? 'group' : 'groups'} in total.
                    </p>
                    <Button
                      variant='outline'
                      size='sm'
                      onClick={() => update({ opp_page: undefined })}
                    >
                      Return to page 1
                    </Button>
                  </div>
                ) : search.view === 'table' ? (
                  <OpportunityTable
                    data={d}
                    onInspect={(item) => update({ opp: item.key })}
                    onReset={reset}
                  />
                ) : (
                  <Opportunities
                    data={d}
                    onInspect={(item) => update({ opp: item.key })}
                    onReset={reset}
                  />
                )}
              </section>
              {(d.page > 1 || d.has_more) && (
                <nav
                  aria-label='Opportunity pages'
                  className='flex items-center justify-center gap-2'
                >
                  <Button
                    variant='outline'
                    disabled={d.page <= 1}
                    onClick={() => update({ opp_page: d.page - 1 })}
                  >
                    <ChevronLeft aria-hidden />
                    Previous
                  </Button>
                  <span className='text-sm text-muted-foreground tabular-nums'>
                    Page {d.page} of {totalPages}
                  </span>
                  <Button
                    variant='outline'
                    disabled={!d.has_more}
                    onClick={() => update({ opp_page: d.page + 1 })}
                  >
                    Next
                    <ChevronRight aria-hidden />
                  </Button>
                </nav>
              )}
            </>
          )
        }}
      </Loaded>
      <OpportunityDetailDrawer
        oppKey={search.opp ?? null}
        fallback={selectedOpp}
        search={search}
        onClose={() => update({ opp: undefined })}
      />
    </>
  )
}
