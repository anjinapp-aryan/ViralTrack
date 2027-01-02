import { useEffect, useState } from 'react'
import {
  CloudOff,
  Hourglass,
  RefreshCw,
  SearchX,
  TriangleAlert,
} from 'lucide-react'
import { ApiError } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { RESULTS_GRID } from './grid'

export function ResultsSkeleton({ count = 12 }: { count?: number }) {
  return (
    <div role='status' aria-label='Loading videos' className={RESULTS_GRID}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className='overflow-hidden rounded-xl border bg-card'>
          <Skeleton className='aspect-video w-full rounded-none' />
          <div className='flex flex-col gap-2 p-3.5'>
            <Skeleton className='h-4 w-11/12' />
            <Skeleton className='h-4 w-2/3' />
            <Skeleton className='h-3 w-1/3' />
            <Skeleton className='mt-2 h-4 w-1/2' />
          </div>
        </div>
      ))}
    </div>
  )
}

function Panel({
  icon,
  title,
  children,
  action,
}: {
  icon: React.ReactNode
  title: string
  children: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <div className='flex flex-col items-center rounded-xl border border-dashed px-6 py-14 text-center'>
      <div className='grid size-11 place-items-center rounded-full bg-muted text-muted-foreground'>
        {icon}
      </div>
      <h2 className='mt-4 text-base font-semibold'>{title}</h2>
      <div className='mt-1 max-w-md text-sm text-muted-foreground'>
        {children}
      </div>
      {action && <div className='mt-5'>{action}</div>}
    </div>
  )
}

export function EmptyResults({ onReset }: { onReset: () => void }) {
  return (
    <Panel
      icon={<SearchX aria-hidden className='size-5' />}
      title='No videos match these filters'
      action={
        <Button variant='outline' onClick={onReset}>
          Reset filters
        </Button>
      }
    >
      Nothing was hidden: this is what the collected data contains. Try a longer
      period, a larger creator size or a different search.
    </Panel>
  )
}

const MESSAGES: Record<string, { title: string; body: string }> = {
  api_unreachable: {
    title: 'The ViralTrack API is not running',
    body: 'Start it with `python -m viraltrack.api` (port 8000), then retry. See web/README.md.',
  },
  provider_unavailable: {
    title: 'The data source is unavailable',
    body: 'The API is running but cannot reach the local foundation. Start the foundation, then retry.',
  },
  provider_timeout: {
    title: 'The data source did not answer in time',
    body: 'The local foundation is slow or busy. Retry in a moment.',
  },
  provider_error: {
    title: 'The data source returned something unusable',
    body: 'The answer was rejected by the API. Details are in the API log.',
  },
  page_out_of_range: {
    title: 'That page is beyond the result window',
    body: 'Results are limited to the first 1,000 videos. Narrow the filters instead.',
  },
  platform_unavailable: {
    title: 'This platform is not available',
    body: 'There is no approved data source for it yet.',
  },
}

type ErrorProps = {
  error: unknown
  onRetry: () => void
  retrying: boolean
}

/** Whole seconds left until `error`'s Retry-After ends; 0 when there is none or it has passed. */
function useSecondsLeft(error: unknown): number {
  const retryAt = error instanceof ApiError ? error.retryAt : undefined
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (retryAt === undefined) return
    const tick = () => {
      const t = Date.now()
      setNow(t)
      if (t >= retryAt) clearInterval(id)
    }
    const id = setInterval(tick, 250)
    tick()
    return () => clearInterval(id)
  }, [retryAt])
  if (retryAt === undefined) return 0
  return Math.max(0, Math.ceil((retryAt - now) / 1000))
}

function isRateLimited(error: unknown) {
  return error instanceof ApiError && error.code === 'rate_limited'
}

/**
 * A one-line notice for a failed request: used for a rate limit (which is a pause, not a failure or an
 * empty result) and above results that are still shown from an earlier answer. Retry is always a click;
 * after a rate limit it stays disabled until the server's Retry-After has passed.
 */
export function ErrorBanner({ error, onRetry, retrying }: ErrorProps) {
  const limited = isRateLimited(error)
  const left = useSecondsLeft(error)
  const known = MESSAGES[error instanceof ApiError ? error.code : 'unknown']
  const title = limited
    ? 'Paused — the data service asked us to wait'
    : (known?.title ?? 'The latest request failed')
  const body = limited
    ? 'Too many requests reached the data service in a short time. Nothing was hidden or lost.'
    : (known?.body ??
      (error instanceof Error ? error.message : 'The request failed.'))
  return (
    <div
      data-testid='error-banner'
      className={cn(
        'flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border px-3 py-2 text-sm',
        limited
          ? 'border-amber-500/50 bg-amber-500/10'
          : 'border-destructive/40 bg-destructive/5'
      )}
    >
      <div role='alert' className='flex min-w-0 flex-1 items-start gap-2'>
        {limited ? (
          <Hourglass aria-hidden className='mt-0.5 size-4 shrink-0' />
        ) : (
          <TriangleAlert aria-hidden className='mt-0.5 size-4 shrink-0' />
        )}
        <p className='min-w-0'>
          <span className='font-medium'>{title}.</span>{' '}
          <span className='text-muted-foreground'>{body}</span>
        </p>
      </div>
      <div className='flex shrink-0 items-center gap-2'>
        {left > 0 && (
          <span className='text-muted-foreground tabular-nums'>
            Retry in {left}s
          </span>
        )}
        <Button
          variant='outline'
          size='sm'
          onClick={onRetry}
          disabled={retrying || left > 0}
        >
          <RefreshCw aria-hidden className={retrying ? 'animate-spin' : ''} />
          Retry
        </Button>
      </div>
    </div>
  )
}

/** Retry is always a click: nothing is repeated automatically. */
export function ErrorResults({ error, onRetry, retrying }: ErrorProps) {
  if (isRateLimited(error))
    return <ErrorBanner error={error} onRetry={onRetry} retrying={retrying} />
  const code = error instanceof ApiError ? error.code : 'unknown'
  const known = MESSAGES[code]
  const unreachable = code === 'api_unreachable'
  return (
    <Panel
      icon={
        unreachable ? (
          <CloudOff aria-hidden className='size-5' />
        ) : (
          <TriangleAlert aria-hidden className='size-5' />
        )
      }
      title={known?.title ?? 'Something went wrong'}
      action={
        <Button variant='outline' onClick={onRetry} disabled={retrying}>
          <RefreshCw aria-hidden className={retrying ? 'animate-spin' : ''} />
          Retry
        </Button>
      }
    >
      <p>
        {known?.body ??
          (error instanceof Error ? error.message : 'The request failed.')}
      </p>
      {error instanceof ApiError && error.status > 0 && (
        <p className='mt-2 font-mono text-xs'>
          {error.status} · {error.code}
        </p>
      )}
    </Panel>
  )
}
