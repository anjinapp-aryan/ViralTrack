import { useState } from 'react'
import { ChevronDown, Filter, Search, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Segmented } from '@/features/discover/components/segmented'
import {
  DIFFICULTY_LABEL,
  HISTORICAL_EVIDENCE_LABEL,
  LEVEL_TEXT,
  LIFECYCLE_LABEL,
  OPPORTUNITY_SORT_LABEL,
} from '../labels'
import {
  COMPETITION_LEVELS,
  CONFIDENCE_LEVELS,
  DEFAULT_OPPORTUNITY_SORT,
  DIFFICULTIES,
  EVIDENCE_LABELS,
  FRESHNESS_LEVELS,
  LIFECYCLE_STAGES,
  OPPORTUNITY_SORTS,
  activeRadarFilters,
  type AiSearch,
} from '../search-params'

function toggle<T>(list: readonly T[] | undefined, value: T): T[] | undefined {
  const set = new Set(list ?? [])
  if (set.has(value)) set.delete(value)
  else set.add(value)
  const next = [...set]
  return next.length > 0 ? next : undefined
}

function FilterRow({
  label,
  values,
  selected,
  names,
  onToggle,
}: {
  label: string
  values: readonly string[]
  selected: readonly string[]
  names: Record<string, string>
  onToggle: (value: string) => void
}) {
  return (
    <div
      role='group'
      aria-label={label}
      className='flex min-w-0 flex-col gap-1.5'
    >
      <span className='text-[11px] font-medium tracking-wide text-muted-foreground uppercase'>
        {label}
      </span>
      <div className='flex flex-wrap gap-1.5'>
        {values.map((v) => {
          const on = selected.includes(v)
          return (
            <button
              key={v}
              type='button'
              aria-pressed={on}
              onClick={() => onToggle(v)}
              className={cn(
                'h-7 rounded-full border px-2.5 text-xs transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring',
                on
                  ? 'border-primary bg-primary/15 font-medium text-foreground'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              {names[v] ?? v}
            </button>
          )
        })}
      </div>
    </div>
  )
}

/**
 * Opportunity Radar controls: text search, explainable sort, card/table view switch,
 * and collapsible dimension filters. Clears `opp_page` whenever a filter or sort changes.
 */
export function RadarToolbar({
  search,
  onChange,
}: {
  search: AiSearch
  onChange: (
    patch: Partial<AiSearch> | ((prev: AiSearch) => Partial<AiSearch>)
  ) => void
}) {
  const [draft, setDraft] = useState<{ q: string | undefined; text: string }>({
    q: search.q,
    text: search.q ?? '',
  })
  const queryInput = draft.q === search.q ? draft.text : (search.q ?? '')
  const setQueryInput = (text: string) => setDraft({ q: search.q, text })
  const activeCount = activeRadarFilters(search)
  const nonSearchActive = activeCount - (search.q?.trim() ? 1 : 0)
  const [open, setOpen] = useState(nonSearchActive > 0)

  const patchRadar = (
    patch: Partial<AiSearch> | ((prev: AiSearch) => Partial<AiSearch>)
  ) => {
    onChange((prev) => {
      const next = typeof patch === 'function' ? patch(prev) : patch
      return { ...next, opp_page: undefined }
    })
  }

  const commitQuery = (value: string) => {
    const trimmed = value.trim()
    patchRadar({ q: trimmed.length > 0 ? trimmed : undefined })
  }

  const clearRadar = () => {
    setQueryInput('')
    onChange({
      q: undefined,
      lifecycle: undefined,
      freshness: undefined,
      competition: undefined,
      confidence: undefined,
      evidence_label: undefined,
      difficulty: undefined,
      min_items: undefined,
      include_obs: undefined,
      opp_page: undefined,
    })
  }

  const currentMinItems = search.min_items ?? 3
  const minItemOptions = [
    ...new Set([2, 3, 4, 5, 6, 8, 10, currentMinItems]),
  ].sort((a, b) => a - b)

  return (
    <section
      aria-label='Radar controls'
      className='flex flex-col gap-3 rounded-xl border bg-card p-3 shadow-xs sm:p-4'
    >
      <div className='flex flex-wrap items-end gap-3'>
        <form
          className='flex min-w-[200px] flex-1 items-end gap-1.5'
          onSubmit={(e) => {
            e.preventDefault()
            commitQuery(queryInput)
          }}
        >
          <div className='relative flex-1'>
            <label
              htmlFor='radar-search-input'
              className='mb-1 block text-[11px] font-medium tracking-wide text-muted-foreground uppercase'
            >
              Search opportunities
            </label>
            <div className='relative'>
              <Search
                aria-hidden
                className='pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground'
              />
              <Input
                id='radar-search-input'
                type='search'
                value={queryInput}
                onChange={(e) => {
                  const val = e.target.value
                  setQueryInput(val)
                  if (val === '') commitQuery('')
                }}
                placeholder='Theme, title, country or language…'
                className='h-9 ps-8 pe-8'
              />
              {queryInput && (
                <button
                  type='button'
                  aria-label='Clear search'
                  onClick={() => {
                    setQueryInput('')
                    commitQuery('')
                  }}
                  className='absolute end-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none'
                >
                  <X aria-hidden className='size-3.5' />
                </button>
              )}
            </div>
          </div>
          <Button type='submit' variant='outline' size='sm' className='h-9'>
            Search
          </Button>
        </form>

        <div className='flex flex-col gap-1'>
          <span className='text-[11px] font-medium tracking-wide text-muted-foreground uppercase'>
            Order by
          </span>
          <Select
            value={search.opp_sort ?? DEFAULT_OPPORTUNITY_SORT}
            onValueChange={(v) =>
              patchRadar({
                opp_sort:
                  v === DEFAULT_OPPORTUNITY_SORT
                    ? undefined
                    : (v as AiSearch['opp_sort']),
              })
            }
          >
            <SelectTrigger className='h-9 w-52' aria-label='Sort opportunities'>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {OPPORTUNITY_SORTS.map((s) => (
                <SelectItem key={s} value={s}>
                  {OPPORTUNITY_SORT_LABEL[s]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className='flex flex-col gap-1'>
          <span className='text-[11px] font-medium tracking-wide text-muted-foreground uppercase'>
            View
          </span>
          <Segmented
            label='View mode'
            value={search.view ?? 'cards'}
            options={[
              { value: 'cards', label: 'Cards' },
              { value: 'table', label: 'Table' },
            ]}
            onChange={(v) =>
              onChange({ view: v === 'cards' ? undefined : 'table' })
            }
          />
        </div>
      </div>

      <Collapsible open={open} onOpenChange={setOpen}>
        <div className='flex flex-wrap items-center gap-2'>
          <CollapsibleTrigger asChild>
            <Button
              variant='ghost'
              size='sm'
              className='-ms-2 gap-1.5 text-muted-foreground'
            >
              <Filter aria-hidden />
              Radar filters
              {nonSearchActive > 0 && (
                <span className='rounded-full bg-primary px-1.5 text-[11px] font-semibold text-primary-foreground'>
                  {nonSearchActive}
                  <span className='sr-only'> active</span>
                </span>
              )}
              <ChevronDown
                aria-hidden
                className={cn('transition-transform', open && 'rotate-180')}
              />
            </Button>
          </CollapsibleTrigger>
          {activeCount > 0 && (
            <Button
              variant='ghost'
              size='sm'
              className='ms-auto'
              onClick={clearRadar}
            >
              Clear Radar filters
            </Button>
          )}
        </div>

        <CollapsibleContent className='grid gap-3 pt-3 sm:grid-cols-2 lg:grid-cols-3'>
          <FilterRow
            label='Lifecycle'
            values={LIFECYCLE_STAGES}
            selected={search.lifecycle ?? []}
            names={LIFECYCLE_LABEL}
            onToggle={(v) =>
              patchRadar((prev) => ({
                lifecycle: toggle(
                  prev.lifecycle,
                  v as (typeof LIFECYCLE_STAGES)[number]
                ),
              }))
            }
          />
          <FilterRow
            label='Freshness'
            values={FRESHNESS_LEVELS}
            selected={search.freshness ?? []}
            names={LEVEL_TEXT}
            onToggle={(v) =>
              patchRadar((prev) => ({
                freshness: toggle(
                  prev.freshness,
                  v as (typeof FRESHNESS_LEVELS)[number]
                ),
              }))
            }
          />
          <FilterRow
            label='Competition'
            values={COMPETITION_LEVELS}
            selected={search.competition ?? []}
            names={LEVEL_TEXT}
            onToggle={(v) =>
              patchRadar((prev) => ({
                competition: toggle(
                  prev.competition,
                  v as (typeof COMPETITION_LEVELS)[number]
                ),
              }))
            }
          />
          <FilterRow
            label='Evidence confidence'
            values={CONFIDENCE_LEVELS}
            selected={search.confidence ?? []}
            names={LEVEL_TEXT}
            onToggle={(v) =>
              patchRadar((prev) => ({
                confidence: toggle(
                  prev.confidence,
                  v as (typeof CONFIDENCE_LEVELS)[number]
                ),
              }))
            }
          />
          <FilterRow
            label='Historical evidence'
            values={EVIDENCE_LABELS}
            selected={search.evidence_label ?? []}
            names={HISTORICAL_EVIDENCE_LABEL}
            onToggle={(v) =>
              patchRadar((prev) => ({
                evidence_label: toggle(
                  prev.evidence_label,
                  v as (typeof EVIDENCE_LABELS)[number]
                ),
              }))
            }
          />
          <FilterRow
            label='Production difficulty'
            values={DIFFICULTIES}
            selected={search.difficulty ?? []}
            names={DIFFICULTY_LABEL}
            onToggle={(v) =>
              patchRadar((prev) => ({
                difficulty: toggle(
                  prev.difficulty,
                  v as (typeof DIFFICULTIES)[number]
                ),
              }))
            }
          />

          <div className='flex flex-wrap items-center gap-4 pt-1 sm:col-span-2 lg:col-span-3'>
            <label className='flex items-center gap-2 text-xs'>
              <span className='font-medium text-muted-foreground'>
                Min group size
              </span>
              <select
                aria-label='Minimum group size'
                value={currentMinItems}
                onChange={(e) => {
                  const n = Number(e.target.value)
                  patchRadar({ min_items: n === 3 ? undefined : n })
                }}
                className='h-8 rounded-md border bg-background px-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring'
              >
                {minItemOptions.map((n) => (
                  <option key={n} value={n}>
                    {n} videos
                  </option>
                ))}
              </select>
            </label>

            <label className='flex cursor-pointer items-center gap-2 text-xs'>
              <input
                type='checkbox'
                className='size-4 accent-primary'
                checked={Boolean(search.include_obs)}
                onChange={(e) =>
                  patchRadar({ include_obs: e.target.checked || undefined })
                }
              />
              <span>Load historical observations</span>
            </label>
          </div>
        </CollapsibleContent>
      </Collapsible>
    </section>
  )
}
