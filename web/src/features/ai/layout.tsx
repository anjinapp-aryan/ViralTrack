import { Outlet, useLocation } from '@tanstack/react-router'
import { AppHeader } from '@/components/layout/app-header'
import { Main } from '@/components/layout/main'
import { SECTIONS } from './sections'

/**
 * The AI workspace frame: the page heading and the page. Moving between sections is the sidebar's job
 * (it keeps the shared filters), so there is one navigation, not two.
 */
export function AiLayout() {
  const { pathname } = useLocation()
  const path = pathname.replace(/\/$/, '') || '/'
  const current = SECTIONS.find((s) => s.to === path) ?? SECTIONS[0]
  return (
    <>
      <AppHeader />
      <Main
        fluid
        className='mx-auto flex w-full max-w-[1680px] flex-col gap-5 px-4 py-6 lg:px-6'
      >
        <header>
          <p className='text-xs font-medium tracking-wide text-primary uppercase'>
            AI Content Intelligence
          </p>
          <h1 className='text-2xl font-bold tracking-tight lg:text-[1.7rem]'>
            {current.title}
          </h1>
          <p className='mt-1 max-w-3xl text-sm text-muted-foreground'>
            {current.description} Counts describe the collected corpus only. Use
            them to find themes for original work, never to copy.
          </p>
        </header>
        <Outlet />
      </Main>
    </>
  )
}
