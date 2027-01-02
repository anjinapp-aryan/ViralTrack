import { useRef, useState } from 'react'
import { Check, Copy, Sparkles, Upload, XCircle } from 'lucide-react'
import type { AiOpportunity, ProductionManifest } from '@/lib/api/client'
import { useAiOpportunities, useAiSummary } from '@/lib/api/queries'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { briefText } from '../brief-text'
import { AiFilters } from '../components/ai-filters'
import { CreativeStudioWorkspace } from '../components/creative-studio-workspace'
import { Loaded } from '../components/loaded'
import { Brief, NoOpportunities } from '../components/opportunity-list'
import { CorpusStrip } from '../components/parts'
import {
  MAX_MANIFEST_BYTES,
  parseImportedManifestJson,
} from '../manifest-schema'
import { opportunitiesParams, optionParams } from '../search-params'
import { useAiSearch } from '../use-ai-search'

function CopyBrief({ o }: { o: AiOpportunity }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      variant='outline'
      size='sm'
      onClick={async () => {
        await navigator.clipboard?.writeText(briefText(o))
        setDone(true)
      }}
    >
      {done ? <Check aria-hidden /> : <Copy aria-hidden />}
      {done ? 'Copied' : 'Copy brief as text'}
    </Button>
  )
}

export function BriefsPage() {
  const { search, update, reset } = useAiSearch()
  const [importedManifest, setImportedManifest] =
    useState<ProductionManifest | null>(null)
  const [importErrors, setImportErrors] = useState<string[] | null>(null)
  const [prevOpp, setPrevOpp] = useState(search.opp)
  if (prevOpp !== search.opp) {
    setPrevOpp(search.opp)
    setImportedManifest(null)
    setImportErrors(null)
  }
  const fileInputRef = useRef<HTMLInputElement>(null)

  const basis = search.basis ?? 'creator'
  const showStudio = Boolean(search.opp) || Boolean(importedManifest)
  const options = useAiSummary(optionParams(search), !showStudio)
  const opps = useAiOpportunities(opportunitiesParams(search), !showStudio)
  const o = options.data

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setImportErrors(null)
    if (file.size > MAX_MANIFEST_BYTES) {
      setImportErrors([
        `Imported file exceeds maximum size (${file.size} bytes > ${MAX_MANIFEST_BYTES} bytes).`,
      ])
      return
    }
    const text = await file.text()
    const result = parseImportedManifestJson(text)
    if (!result.valid || !result.manifest) {
      setImportErrors(result.errors)
      return
    }
    setImportedManifest(result.manifest)
  }

  if (importedManifest) {
    return (
      <CreativeStudioWorkspace
        oppKey={null}
        search={search}
        importedManifest={importedManifest}
        onBack={() => {
          setImportedManifest(null)
          setImportErrors(null)
        }}
      />
    )
  }

  if (search.opp) {
    return (
      <CreativeStudioWorkspace
        key={search.opp}
        oppKey={search.opp}
        search={search}
        onBack={() => update({ opp: undefined })}
      />
    )
  }

  return (
    <>
      <input
        ref={fileInputRef}
        type='file'
        accept='.json,application/json'
        className='sr-only'
        aria-label='Import production manifest JSON'
        onChange={handleImportFile}
      />

      <AiFilters
        search={search}
        countries={
          basis === 'creator' ? o?.by_creator_country : o?.by_discovery_country
        }
        languages={o?.by_language}
        onChange={update}
        onReset={reset}
      />

      <div className='flex flex-wrap items-center justify-between gap-2'>
        <p className='text-xs text-muted-foreground'>
          Open an opportunity to build an editable script, audio, visual, and
          rights package, or import an existing manifest JSON file.
        </p>
        <Button
          variant='outline'
          size='sm'
          onClick={() => fileInputRef.current?.click()}
        >
          <Upload aria-hidden />
          Import Manifest JSON
        </Button>
      </div>

      {importErrors && (
        <Alert variant='destructive'>
          <XCircle aria-hidden />
          <AlertTitle>Manifest import rejected</AlertTitle>
          <AlertDescription>
            <ul className='list-disc ps-4 text-xs'>
              {importErrors.map((err) => (
                <li key={err}>{err}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <Loaded q={opps} label='Creative briefs'>
        {(d) => (
          <>
            <CorpusStrip meta={d.meta} showNotes={false} />
            {d.data.length === 0 ? (
              <NoOpportunities min={d.min_items} />
            ) : (
              <ol className='flex flex-col gap-4'>
                {d.data.map((op) => (
                  <li
                    key={op.key}
                    className='flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs'
                  >
                    <div className='flex flex-wrap items-center justify-between gap-2'>
                      <h2 className='text-base font-semibold'>
                        {op.brief.opportunity_title}
                      </h2>
                      <div className='flex flex-wrap items-center gap-2'>
                        <Button
                          size='sm'
                          onClick={() => update({ opp: op.key })}
                        >
                          <Sparkles aria-hidden />
                          Open in Creative Studio
                        </Button>
                        <CopyBrief o={op} />
                      </div>
                    </div>
                    <p className='text-xs text-muted-foreground'>
                      Based on {op.item_count} collected videos. {op.summary}
                    </p>
                    <Brief o={op} open />
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </Loaded>
    </>
  )
}
