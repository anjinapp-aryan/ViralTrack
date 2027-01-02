/**
 * Phase 3D Creative Studio workspace.
 *
 * Strictly read-only against the API (`useAiCreativePackage` GET). Editable drafts stay in browser
 * localStorage only, validated client-side with Zod v4 before export or after import. Never claims
 * legal clearance, never renders raw HTML, and never mixes observed evidence with creative suggestions.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ClipboardCopy,
  Database,
  Download,
  FileJson,
  FileText,
  FlaskConical,
  HardDrive,
  Info,
  Music,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Upload,
  Video,
  XCircle,
} from 'lucide-react'
import type {
  AiCreativePackageResponse,
  ChecklistItem,
  CreativeDirection,
  ProductionManifest,
} from '@/lib/api/client'
import { useAiCreativePackage } from '@/lib/api/queries'
import { cn } from '@/lib/utils'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  CATEGORY_LABEL,
  FORMAT_LABEL,
  HISTORICAL_EVIDENCE_LABEL,
  LEVEL_TEXT,
  LIFECYCLE_LABEL,
  VOCAL_LABEL,
  countryName,
  label,
  languageName,
} from '../labels'
import {
  MANIFEST_SCHEMA_VERSION,
  MAX_MANIFEST_BYTES,
  clearLocalDraft,
  formatTagNote,
  loadLocalDraft,
  manifestToMarkdown,
  parseImportedManifestJson,
  recomputeSceneTimings,
  saveLocalDraft,
  validateManifestClient,
} from '../manifest-schema'
import type { AiSearch } from '../search-params'
import { Loaded } from './loaded'

type TabId =
  | 'evidence'
  | 'concepts'
  | 'script'
  | 'audio'
  | 'visual'
  | 'rights'
  | 'manifest'

const TABS: readonly { id: TabId; label: string }[] = [
  { id: 'evidence', label: 'Evidence & Dimensions' },
  { id: 'concepts', label: 'Concepts' },
  { id: 'script', label: 'Script & Storyboard' },
  { id: 'audio', label: 'Audio / Music' },
  { id: 'visual', label: 'Visual Direction' },
  { id: 'rights', label: 'Originality & Rights' },
  { id: 'manifest', label: 'Manifest & Export' },
]

const STATUS_BADGE: Record<
  'draft' | 'needs_review' | 'validated' | 'invalid',
  { label: string; className: string }
> = {
  draft: {
    label: 'Draft',
    className: 'border-muted-foreground/40 text-muted-foreground',
  },
  needs_review: {
    label: 'Needs review',
    className:
      'border-amber-600/50 bg-amber-500/10 text-amber-800 dark:text-amber-200',
  },
  validated: {
    label: 'Validated (structurally)',
    className:
      'border-emerald-600/50 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200',
  },
  invalid: {
    label: 'Invalid',
    className: 'border-destructive/60 bg-destructive/10 text-destructive',
  },
}

const RISK_BADGE: Record<'low' | 'moderate' | 'high', string> = {
  low: 'border-muted-foreground/40 text-muted-foreground',
  moderate:
    'border-amber-600/50 bg-amber-500/10 text-amber-800 dark:text-amber-200',
  high: 'border-destructive/60 bg-destructive/10 text-destructive',
}

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function safeSlug(text: string): string {
  return (
    text
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 48) || 'creative-manifest'
  )
}

function DataOriginBadge({
  origin,
}: {
  origin: 'real_provider_data' | 'demo' | 'test'
}) {
  if (origin === 'real_provider_data') {
    return (
      <Badge variant='outline'>
        <Database aria-hidden />
        Real collected data
      </Badge>
    )
  }
  return (
    <Badge
      variant='outline'
      className='border-violet-600/50 bg-violet-500/10 text-violet-800 dark:text-violet-200'
    >
      <FlaskConical aria-hidden />
      {origin === 'test' ? 'TEST data' : 'DEMO data'}
    </Badge>
  )
}

function deepClone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function selectClassName(): string {
  return 'flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50'
}

function buildExportPayload(
  manifest: ProductionManifest,
  status: 'validated' | 'needs_review' | 'invalid'
): ProductionManifest {
  return {
    ...manifest,
    status,
    originality_and_rights: {
      ...manifest.originality_and_rights,
      overall_status: status,
    },
  }
}

type EditorProps = {
  oppKey: string | null
  packageData: AiCreativePackageResponse | null
  initialManifest: ProductionManifest
  alternativeDirections: CreativeDirection[]
  bypassLocalDraft?: boolean
  selectedStrategyId?: string
  onSelectStrategy?: (strategyId: string) => void
  onRegenerateDuration?: (seconds: number) => void
  onSelectAspectRatio?: (ratio: '16:9' | '9:16' | '1:1') => void
  onBack: () => void
  isFetching?: boolean
}

function CreativeStudioEditor({
  oppKey,
  packageData,
  initialManifest,
  alternativeDirections,
  bypassLocalDraft = false,
  selectedStrategyId,
  onSelectStrategy,
  onRegenerateDuration,
  onSelectAspectRatio,
  onBack,
  isFetching,
}: EditorProps) {
  const storageKey = oppKey ?? `imported:${initialManifest.package_id}`

  const [initialState] = useState<{
    manifest: ProductionManifest
    hasLocalEdits: boolean
  }>(() => {
    const saved = bypassLocalDraft ? null : loadLocalDraft(storageKey)
    return saved
      ? { manifest: saved, hasLocalEdits: true }
      : { manifest: deepClone(initialManifest), hasLocalEdits: false }
  })
  const [manifest, setManifest] = useState<ProductionManifest>(
    initialState.manifest
  )
  const [hasLocalEdits, setHasLocalEdits] = useState<boolean>(
    initialState.hasLocalEdits
  )
  const [draftSavedNotice, setDraftSavedNotice] = useState<
    'none' | 'saved' | 'failed'
  >('none')
  const [activeTab, setActiveTab] = useState<TabId>('evidence')
  const [importError, setImportError] = useState<string[] | null>(null)
  const [importSuccess, setImportSuccess] = useState<string | null>(null)
  const [exportWarning, setExportWarning] = useState<string | null>(null)
  const [durationError, setDurationError] = useState<string | null>(null)
  const [aspectRatioNotice, setAspectRatioNotice] = useState<string | null>(
    null
  )
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>(
    'idle'
  )
  const [pendingStrategyId, setPendingStrategyId] = useState<string | null>(
    null
  )
  const [durationDraft, setDurationDraft] = useState<string>(
    String(initialState.manifest.target_duration_seconds)
  )
  const fileInputRef = useRef<HTMLInputElement>(null)
  const tabRefs = useRef<Record<TabId, HTMLButtonElement | null>>({
    evidence: null,
    concepts: null,
    script: null,
    audio: null,
    visual: null,
    rights: null,
    manifest: null,
  })

  // Keep synced when API package changes (unless the user already has local edits for this key)
  const prevPackageIdRef = useRef(
    `${initialManifest.package_id}|${initialManifest.creative_direction_id}|${initialManifest.aspect_ratio}|${initialManifest.target_duration_seconds}`
  )
  useEffect(() => {
    const nextSig = `${initialManifest.package_id}|${initialManifest.creative_direction_id}|${initialManifest.aspect_ratio}|${initialManifest.target_duration_seconds}`
    if (prevPackageIdRef.current !== nextSig) {
      prevPackageIdRef.current = nextSig
      setManifest(deepClone(initialManifest))
      setDurationDraft(String(initialManifest.target_duration_seconds))
      setDurationError(null)
      setAspectRatioNotice(null)
      setExportWarning(null)
      setHasLocalEdits(false)
      clearLocalDraft(storageKey)
    }
  }, [initialManifest, storageKey])

  const validation = useMemo(() => validateManifestClient(manifest), [manifest])

  const updateManifest = (
    updater: (prev: ProductionManifest) => ProductionManifest
  ) => {
    setManifest((prev) => {
      const next = updater(prev)
      const saved = saveLocalDraft(storageKey, next)
      setDraftSavedNotice(saved ? 'saved' : 'failed')
      setHasLocalEdits(true)
      return next
    })
  }

  const handleResetToTemplate = () => {
    clearLocalDraft(storageKey)
    const fresh = deepClone(initialManifest)
    setManifest(fresh)
    setDurationDraft(String(fresh.target_duration_seconds))
    setDurationError(null)
    setAspectRatioNotice(null)
    setExportWarning(null)
    setHasLocalEdits(false)
    setDraftSavedNotice('none')
    setImportError(null)
    setImportSuccess(null)
  }

  const recordInvalidExportWarning = () => {
    if (validation.status === 'invalid') {
      setExportWarning(
        `Exported an invalid manifest (${validation.errors.length} error${validation.errors.length === 1 ? '' : 's'}). Fix all validation errors before importing or running Phase 4.`
      )
    } else {
      setExportWarning(null)
    }
  }

  const handleExportJson = () => {
    recordInvalidExportWarning()
    const exportPayload = buildExportPayload(manifest, validation.status)
    triggerDownload(
      `${safeSlug(manifest.creative_direction_title)}.manifest.json`,
      JSON.stringify(exportPayload, null, 2),
      'application/json'
    )
  }

  const handleExportMarkdown = () => {
    recordInvalidExportWarning()
    const exportPayload = buildExportPayload(manifest, validation.status)
    triggerDownload(
      `${safeSlug(manifest.creative_direction_title)}.manifest.md`,
      manifestToMarkdown(exportPayload),
      'text/markdown'
    )
  }

  const handleCopyJson = async () => {
    try {
      if (!navigator.clipboard?.writeText) {
        setCopyState('failed')
        return
      }
      recordInvalidExportWarning()
      const exportPayload = buildExportPayload(manifest, validation.status)
      await navigator.clipboard.writeText(
        JSON.stringify(exportPayload, null, 2)
      )
      setCopyState('copied')
    } catch {
      setCopyState('failed')
    }
  }

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setImportError(null)
    setImportSuccess(null)
    if (file.size > MAX_MANIFEST_BYTES) {
      setImportError([
        `Imported file exceeds maximum size (${file.size} bytes > ${MAX_MANIFEST_BYTES} bytes).`,
      ])
      setActiveTab('manifest')
      return
    }
    const text = await file.text()
    const result = parseImportedManifestJson(text)
    if (!result.valid || !result.manifest) {
      setImportError(result.errors)
      setActiveTab('manifest')
      return
    }
    const imported = result.manifest
    setManifest(imported)
    setDurationDraft(String(imported.target_duration_seconds))
    setDurationError(null)
    setAspectRatioNotice(null)
    setExportWarning(null)
    setHasLocalEdits(true)
    const saved = saveLocalDraft(storageKey, imported)
    setDraftSavedNotice(saved ? 'saved' : 'failed')
    setImportSuccess(
      `Imported "${imported.creative_direction_title}" (${result.status}).`
    )
  }

  const handleTabKeyDown = (
    e: React.KeyboardEvent<HTMLButtonElement>,
    idx: number
  ) => {
    let nextIdx: number | null = null
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % TABS.length
    else if (e.key === 'ArrowLeft')
      nextIdx = (idx - 1 + TABS.length) % TABS.length
    else if (e.key === 'Home') nextIdx = 0
    else if (e.key === 'End') nextIdx = TABS.length - 1
    if (nextIdx !== null) {
      e.preventDefault()
      const nextTab = TABS[nextIdx].id
      setActiveTab(nextTab)
      tabRefs.current[nextTab]?.focus()
    }
  }

  const handleSceneChange = (
    index: number,
    patch: Partial<ProductionManifest['script']['scenes'][number]>
  ) => {
    updateManifest((prev) => {
      const updatedScenes = prev.script.scenes.map((scene, i) =>
        i === index ? { ...scene, ...patch } : scene
      )
      const retimed = recomputeSceneTimings(updatedScenes)
      const beatCountByScene = new Map<number, number>()
      for (const b of prev.script.beats) {
        beatCountByScene.set(
          b.scene_number,
          (beatCountByScene.get(b.scene_number) ?? 0) + 1
        )
      }
      const updatedBeats = prev.script.beats.map((beat, i) => {
        const scene =
          retimed[i]?.scene_number === beat.scene_number
            ? retimed[i]
            : retimed.find((s) => s.scene_number === beat.scene_number)
        if (!scene || (beatCountByScene.get(beat.scene_number) ?? 0) !== 1) {
          return beat
        }
        return {
          ...beat,
          start_second: scene.start_second,
          end_second: scene.end_second,
          duration_seconds: scene.duration_seconds,
        }
      })
      const updatedMusicCues = prev.audio_direction.scene_music_cues.map(
        (cue, i) => {
          const scene =
            retimed[i]?.scene_number === cue.scene_number
              ? retimed[i]
              : retimed.find((s) => s.scene_number === cue.scene_number)
          if (!scene) return cue
          return {
            ...cue,
            start_second: scene.start_second,
            end_second: scene.end_second,
          }
        }
      )
      const updatedVisualScenes = prev.visual_direction.scenes.map((vs, i) => {
        if (i !== index) return vs
        return {
          ...vs,
          ...(patch.duration_seconds !== undefined
            ? { duration_seconds: retimed[i].duration_seconds }
            : {}),
          ...(patch.transition !== undefined
            ? { transition_to_next: retimed[i].transition }
            : {}),
        }
      })
      return {
        ...prev,
        script: {
          ...prev.script,
          beats: updatedBeats,
          scenes: retimed,
        },
        audio_direction: {
          ...prev.audio_direction,
          scene_music_cues: updatedMusicCues,
        },
        visual_direction: {
          ...prev.visual_direction,
          scenes: updatedVisualScenes,
        },
      }
    })
  }

  const handleAspectRatioChange = (ratio: '16:9' | '9:16' | '1:1') => {
    if (hasLocalEdits) {
      setAspectRatioNotice(
        'Aspect ratio updated on structured fields. Prose framing guidance reflects the previous aspect ratio unless regenerated from the API.'
      )
    } else {
      setAspectRatioNotice(null)
    }
    updateManifest((prev) => ({
      ...prev,
      aspect_ratio: ratio,
      visual_direction: {
        ...prev.visual_direction,
        aspect_ratio: ratio,
      },
      asset_requirements: prev.asset_requirements.map((a) => ({
        ...a,
        aspect_ratio: ratio,
      })),
      generation_instructions: {
        ...prev.generation_instructions,
        image_generation: {
          ...prev.generation_instructions.image_generation,
          aspect_ratio: ratio,
        },
        video_generation: {
          ...prev.generation_instructions.video_generation,
          aspect_ratio: ratio,
        },
        ffmpeg_render: {
          ...prev.generation_instructions.ffmpeg_render,
          aspect_ratio: ratio,
        },
      },
    }))
    if (!hasLocalEdits && onSelectAspectRatio) {
      onSelectAspectRatio(ratio)
    }
  }

  const handleChecklistStatus = (
    itemId: string,
    status: ChecklistItem['status']
  ) => {
    updateManifest((prev) => {
      const checklist = prev.originality_and_rights.checklist.map((item) =>
        item.id === itemId ? { ...item, status } : item
      )
      const nextBase: ProductionManifest = {
        ...prev,
        status: 'needs_review',
        originality_and_rights: {
          ...prev.originality_and_rights,
          overall_status: 'needs_review',
          checklist,
        },
      }
      const checked = validateManifestClient(nextBase)
      return {
        ...nextBase,
        status: checked.status,
        originality_and_rights: {
          ...nextBase.originality_and_rights,
          overall_status: checked.status,
        },
      }
    })
  }

  const handleDirectionSelect = (directionId: string) => {
    if (!onSelectStrategy || directionId === selectedStrategyId) return
    if (hasLocalEdits) {
      setPendingStrategyId(directionId)
      return
    }
    onSelectStrategy(directionId)
  }

  const ev = manifest.evidence_and_provenance
  const sceneDurationSum = Math.round(
    manifest.script.scenes.reduce(
      (acc, s) => acc + (Number.isFinite(s.duration_seconds) ? s.duration_seconds : 0),
      0
    ) * 100
  ) / 100
  const durationMismatch =
    Math.abs(sceneDurationSum - manifest.target_duration_seconds) > 0.05
  const statusInfo = STATUS_BADGE[validation.status]

  return (
    <div className='flex flex-col gap-4'>
      {/* Hidden file input shared by header & manifest tab import buttons */}
      <input
        ref={fileInputRef}
        type='file'
        accept='.json,application/json'
        className='sr-only'
        aria-label='Import manifest JSON file'
        onChange={handleImportFile}
      />

      {/* Header bar */}
      <div className='flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs'>
        <div className='flex flex-wrap items-start justify-between gap-3'>
          <div className='flex min-w-0 flex-col gap-1.5'>
            <div className='flex flex-wrap items-center gap-2'>
              <Button variant='ghost' size='sm' onClick={onBack}>
                <ArrowLeft aria-hidden />
                Back to opportunities
              </Button>
              <Badge variant='outline' className={statusInfo.className}>
                {statusInfo.label}
              </Badge>
              <DataOriginBadge origin={ev.data_origin} />
              <Badge variant='secondary'>
                <Sparkles aria-hidden />
                Deterministic template
              </Badge>
              {hasLocalEdits && (
                <Badge variant='outline'>Edited locally</Badge>
              )}
              {isFetching && (
                <span className='inline-flex items-center gap-1 text-xs text-muted-foreground'>
                  <RefreshCw aria-hidden className='size-3 animate-spin' />
                  Refreshing…
                </span>
              )}
            </div>
            <h2 className='text-lg font-semibold leading-snug'>
              {manifest.creative_direction_title}
            </h2>
            <p className='text-xs text-muted-foreground'>
              {label(CATEGORY_LABEL, manifest.category)} ·{' '}
              {label(FORMAT_LABEL, manifest.format_type)} (
              {formatTagNote(manifest.format_type, ev.format_note)}) ·{' '}
              {languageName(manifest.language_code)} ·{' '}
              {manifest.creator_country
                ? `${countryName(manifest.creator_country)} (creator)`
                : manifest.discovery_country
                  ? `${countryName(manifest.discovery_country)} (market)`
                  : 'Country unknown'}{' '}
              · {manifest.aspect_ratio} · {manifest.target_duration_seconds}s
            </p>
          </div>

          <div className='flex flex-wrap items-center gap-2'>
            <Button
              variant='outline'
              size='sm'
              onClick={handleResetToTemplate}
            >
              <RotateCcw aria-hidden />
              Reset to template
            </Button>
            <Button
              variant='outline'
              size='sm'
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload aria-hidden />
              Import JSON
            </Button>
            <Button
              variant='outline'
              size='sm'
              onClick={handleExportMarkdown}
            >
              <FileText aria-hidden />
              Export Markdown
            </Button>
            <Button size='sm' onClick={handleExportJson}>
              <Download aria-hidden />
              Export JSON
            </Button>
          </div>
        </div>

        {/* Honest local-only persistence notice */}
        <Alert>
          <HardDrive aria-hidden />
          <AlertTitle>Browser-local draft storage only</AlertTitle>
          <AlertDescription>
            <p>
              Drafts are saved locally in this browser only — no server or
              cross-device persistence. Export JSON to preserve or pass to Phase
              4.
              {draftSavedNotice === 'saved' && (
                <span className='ms-1 font-medium text-foreground'>
                  Latest edit saved locally.
                </span>
              )}
              {draftSavedNotice === 'failed' && (
                <span className='ms-1 font-medium text-destructive'>
                  Local storage is unavailable or full — export JSON to keep
                  your changes.
                </span>
              )}
            </p>
            {packageData?.persistence_note && (
              <p className='text-xs'>{packageData.persistence_note}</p>
            )}
          </AlertDescription>
        </Alert>

        {importError && (
          <Alert variant='destructive'>
            <XCircle aria-hidden />
            <AlertTitle>Manifest import rejected</AlertTitle>
            <AlertDescription>
              <ul className='list-disc ps-4 text-xs'>
                {importError.map((err) => (
                  <li key={err}>{err}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        )}

        {exportWarning && (
          <Alert variant='destructive'>
            <AlertTriangle aria-hidden />
            <AlertTitle>Exported invalid manifest</AlertTitle>
            <AlertDescription>{exportWarning}</AlertDescription>
          </Alert>
        )}

        {importSuccess && (
          <Alert>
            <CheckCircle2 aria-hidden />
            <AlertTitle>Manifest imported</AlertTitle>
            <AlertDescription>{importSuccess}</AlertDescription>
          </Alert>
        )}
      </div>

      {/* Keyboard-navigable tab list */}
      <div
        role='tablist'
        aria-label='Creative Studio sections'
        className='flex gap-1 overflow-x-auto rounded-lg border bg-muted/40 p-1'
      >
        {TABS.map((tab, idx) => {
          const active = activeTab === tab.id
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el
              }}
              type='button'
              role='tab'
              id={`cs-tab-${tab.id}`}
              aria-selected={active}
              aria-controls={`cs-panel-${tab.id}`}
              tabIndex={active ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              className={cn(
                'shrink-0 rounded-md px-3 py-1.5 text-sm font-medium whitespace-nowrap transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring',
                active
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:bg-background/60 hover:text-foreground'
              )}
            >
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Tab panels */}
      <div
        role='tabpanel'
        id={`cs-panel-${activeTab}`}
        aria-labelledby={`cs-tab-${activeTab}`}
        className='flex flex-col gap-4'
      >
        {/* 1. Evidence & Dimensions */}
        {activeTab === 'evidence' && (
          <>
            <Card>
              <CardHeader>
                <div className='flex flex-wrap items-center justify-between gap-2'>
                  <CardTitle className='text-base'>
                    Observed evidence (reference)
                  </CardTitle>
                  <Badge variant='outline'>Read-only snapshot</Badge>
                </div>
                <CardDescription>
                  Observed corpus counts and dimensions — kept strictly separate
                  from editable creative suggestions. No composite rating is
                  computed.
                </CardDescription>
              </CardHeader>
              <CardContent className='flex flex-col gap-4'>
                <div className='grid gap-3 sm:grid-cols-2 lg:grid-cols-4'>
                  <div className='rounded-lg border p-3'>
                    <div className='text-xs text-muted-foreground'>
                      Supporting items
                    </div>
                    <div className='text-xl font-semibold tabular-nums'>
                      {ev.supporting_item_count}
                    </div>
                    <div className='text-xs text-muted-foreground'>
                      {ev.distinct_creator_count} distinct creators
                    </div>
                  </div>
                  <div className='rounded-lg border p-3'>
                    <div className='text-xs text-muted-foreground'>
                      Lifecycle stage
                    </div>
                    <div className='text-base font-semibold'>
                      {label(LIFECYCLE_LABEL, ev.lifecycle_stage)}
                    </div>
                    <div className='text-xs text-muted-foreground'>
                      Method {ev.lifecycle_method_version}
                    </div>
                  </div>
                  <div className='rounded-lg border p-3'>
                    <div className='text-xs text-muted-foreground'>
                      Format classification
                    </div>
                    <div className='text-base font-semibold'>
                      {label(FORMAT_LABEL, ev.format_type)}
                    </div>
                    <div className='text-xs text-muted-foreground'>
                      {formatTagNote(ev.format_type, ev.format_note)}
                    </div>
                  </div>
                  <div className='rounded-lg border p-3'>
                    <div className='text-xs text-muted-foreground'>
                      Observation source
                    </div>
                    <div className='text-base font-semibold'>
                      {ev.observation_source_status}
                    </div>
                    <div className='text-xs text-muted-foreground'>
                      {ev.classifier_version}
                    </div>
                  </div>
                </div>

                <div>
                  <h3 className='mb-2 text-sm font-semibold'>
                    Five independent assessment dimensions
                  </h3>
                  <div className='grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5'>
                    <div className='rounded-lg border p-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        Momentum
                      </div>
                      <div className='mt-0.5 text-sm font-semibold'>
                        {label(LEVEL_TEXT, ev.dimensions.momentum.level)}
                      </div>
                      <div className='text-[11px] text-muted-foreground'>
                        {label(
                          HISTORICAL_EVIDENCE_LABEL,
                          ev.dimensions.momentum.evidence_label
                        )}
                      </div>
                      <p className='mt-1 text-xs text-muted-foreground'>
                        {ev.dimensions.momentum.reason}
                      </p>
                    </div>
                    <div className='rounded-lg border p-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        Freshness
                      </div>
                      <div className='mt-0.5 text-sm font-semibold'>
                        {label(LEVEL_TEXT, ev.dimensions.freshness.level)}
                      </div>
                      <p className='mt-1 text-xs text-muted-foreground'>
                        {ev.dimensions.freshness.reason}
                      </p>
                    </div>
                    <div className='rounded-lg border p-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        Competition
                      </div>
                      <div className='mt-0.5 text-sm font-semibold'>
                        {label(LEVEL_TEXT, ev.dimensions.competition.level)}
                      </div>
                      <p className='mt-1 text-xs text-muted-foreground'>
                        {ev.dimensions.competition.group_items} items ·{' '}
                        {ev.dimensions.competition.distinct_creators} creators.{' '}
                        {ev.dimensions.competition.reason}
                      </p>
                    </div>
                    <div className='rounded-lg border p-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        Evidence confidence
                      </div>
                      <div className='mt-0.5 text-sm font-semibold'>
                        {label(
                          LEVEL_TEXT,
                          ev.dimensions.evidence_confidence.level
                        )}
                      </div>
                      <ul className='mt-1 flex flex-col gap-0.5 text-xs text-muted-foreground'>
                        {ev.dimensions.evidence_confidence.factors.map((f) => (
                          <li key={f}>{f}</li>
                        ))}
                      </ul>
                    </div>
                    <div className='rounded-lg border p-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        Reproducibility
                      </div>
                      <div className='mt-0.5 text-sm font-semibold'>
                        {label(LEVEL_TEXT, ev.dimensions.reproducibility.level)}
                      </div>
                      <div className='text-[11px] text-muted-foreground'>
                        Difficulty:{' '}
                        {ev.dimensions.reproducibility.production_difficulty}
                      </div>
                      <p className='mt-1 text-xs text-muted-foreground'>
                        {ev.dimensions.reproducibility.reason}
                      </p>
                    </div>
                  </div>
                </div>

                {ev.recurring_themes.length > 0 && (
                  <div className='flex flex-wrap items-center gap-1.5 text-xs'>
                    <span className='font-medium text-muted-foreground'>
                      Recurring themes:
                    </span>
                    {ev.recurring_themes.map((t) => (
                      <Badge key={t.term} variant='outline'>
                        {t.term} ×{t.items}
                      </Badge>
                    ))}
                  </div>
                )}

                <div className='rounded-lg border border-dashed p-3 text-xs text-muted-foreground'>
                  <h3 className='mb-1 font-semibold text-foreground'>
                    Evidence notes &amp; limitations
                  </h3>
                  <ul className='flex list-disc flex-col gap-1 ps-4'>
                    <li>{ev.format_note}</li>
                    <li>{ev.country_note}</li>
                    {ev.limitations.map((lim) => (
                      <li key={lim}>{lim}</li>
                    ))}
                    <li>{ev.evidence_retention_note}</li>
                  </ul>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className='flex flex-wrap items-center justify-between gap-2'>
                  <CardTitle className='text-base'>
                    Creative suggestions (editable)
                  </CardTitle>
                  <Badge variant='secondary'>Template starting point</Badge>
                </div>
                <CardDescription>
                  Suggestions generated from deterministic templates. Edit them
                  across the Concepts, Script, Audio, Visual, and Rights tabs
                  before exporting.
                </CardDescription>
              </CardHeader>
              <CardContent className='grid gap-3 sm:grid-cols-2'>
                <div className='rounded-lg border bg-muted/20 p-3 text-sm'>
                  <div className='text-xs font-medium text-muted-foreground'>
                    Selected direction
                  </div>
                  <div className='mt-0.5 font-medium'>
                    {manifest.creative_direction_title}
                  </div>
                  <p className='mt-1 text-xs text-muted-foreground'>
                    {manifest.script.synopsis}
                  </p>
                </div>
                <div className='rounded-lg border bg-muted/20 p-3 text-sm'>
                  <div className='text-xs font-medium text-muted-foreground'>
                    Production target
                  </div>
                  <div className='mt-0.5 font-medium'>
                    {manifest.script.scenes.length} scenes ·{' '}
                    {manifest.target_duration_seconds}s ·{' '}
                    {manifest.aspect_ratio}
                  </div>
                  <p className='mt-1 text-xs text-muted-foreground'>
                    Audio target: {label(VOCAL_LABEL, manifest.audio_direction.vocal_target)}{' '}
                    · {manifest.audio_direction.mood}
                  </p>
                </div>
              </CardContent>
            </Card>
          </>
        )}

        {/* 2. Concepts */}
        {activeTab === 'concepts' && (
          <Card>
            <CardHeader>
              <CardTitle className='text-base'>
                Creative concepts ({alternativeDirections.length})
              </CardTitle>
              <CardDescription>
                Original directions built from deterministic templates. Choose
                one to reload the package around that concept.
              </CardDescription>
            </CardHeader>
            <CardContent className='flex flex-col gap-4'>
              {pendingStrategyId && (
                <Alert variant='destructive'>
                  <AlertTriangle aria-hidden />
                  <AlertTitle>Discard local edits?</AlertTitle>
                  <AlertDescription className='flex flex-wrap items-center gap-2'>
                    <span>
                      Switching creative direction reloads the template from the
                      API and replaces your local edits.
                    </span>
                    <Button
                      size='sm'
                      variant='destructive'
                      onClick={() => {
                        const target = pendingStrategyId
                        setPendingStrategyId(null)
                        clearLocalDraft(storageKey)
                        setHasLocalEdits(false)
                        onSelectStrategy?.(target)
                      }}
                    >
                      Switch &amp; discard edits
                    </Button>
                    <Button
                      size='sm'
                      variant='outline'
                      onClick={() => setPendingStrategyId(null)}
                    >
                      Keep editing
                    </Button>
                  </AlertDescription>
                </Alert>
              )}

              {alternativeDirections.length === 0 ? (
                <p className='text-sm text-muted-foreground'>
                  Standalone imported manifest — active concept is{' '}
                  <strong>{manifest.creative_direction_title}</strong>.
                </p>
              ) : (
                <div className='grid gap-4 lg:grid-cols-3'>
                  {alternativeDirections.map((dir) => {
                    const isSelected =
                      dir.direction_id === manifest.creative_direction_id
                    return (
                      <div
                        key={dir.direction_id}
                        className={cn(
                          'flex flex-col gap-3 rounded-xl border p-4',
                          isSelected && 'border-primary bg-primary/5'
                        )}
                      >
                        <div className='flex flex-wrap items-center justify-between gap-2'>
                          <Badge variant='outline'>
                            {dir.production_complexity} complexity
                          </Badge>
                          {dir.is_cautious_fallback && (
                            <Badge variant='secondary'>Cautious fallback</Badge>
                          )}
                          {isSelected && <Badge>Selected</Badge>}
                        </div>
                        <h3 className='text-sm font-semibold'>{dir.title}</h3>
                        <p className='text-xs text-muted-foreground'>
                          {dir.core_premise}
                        </p>
                        <dl className='flex flex-col gap-1.5 text-xs'>
                          <div>
                            <dt className='font-medium text-foreground'>
                              Audience need
                            </dt>
                            <dd className='text-muted-foreground'>
                              {dir.audience_need}
                            </dd>
                          </div>
                          <div>
                            <dt className='font-medium text-foreground'>
                              Opportunity relevance
                            </dt>
                            <dd className='text-muted-foreground'>
                              {dir.opportunity_relevance}
                            </dd>
                          </div>
                          <div>
                            <dt className='font-medium text-foreground'>
                              Originality thesis
                            </dt>
                            <dd className='text-muted-foreground'>
                              {dir.originality_thesis}
                            </dd>
                          </div>
                          <div>
                            <dt className='font-medium text-foreground'>
                              Differentiation
                            </dt>
                            <dd className='text-muted-foreground'>
                              {dir.differentiation_strategy}
                            </dd>
                          </div>
                          {dir.assumptions.length > 0 && (
                            <div>
                              <dt className='font-medium text-foreground'>
                                Assumptions
                              </dt>
                              <dd className='text-muted-foreground'>
                                {dir.assumptions.join(' · ')}
                              </dd>
                            </div>
                          )}
                          {dir.evidence_limitations.length > 0 && (
                            <div>
                              <dt className='font-medium text-foreground'>
                                Limitations
                              </dt>
                              <dd className='text-muted-foreground'>
                                {dir.evidence_limitations.join(' · ')}
                              </dd>
                            </div>
                          )}
                        </dl>
                        <div className='mt-auto pt-2'>
                          <Button
                            size='sm'
                            variant={isSelected ? 'secondary' : 'outline'}
                            disabled={isSelected || !onSelectStrategy}
                            onClick={() =>
                              handleDirectionSelect(dir.direction_id)
                            }
                            className='w-full'
                          >
                            {isSelected ? 'Active direction' : 'Use this direction'}
                          </Button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* 3. Script & Storyboard */}
        {activeTab === 'script' && (
          <Card>
            <CardHeader>
              <div className='flex flex-wrap items-start justify-between gap-3'>
                <div>
                  <CardTitle className='text-base'>
                    Script &amp; Scene Timing (editable)
                  </CardTitle>
                  <CardDescription>
                    Edit story text and scene durations. Scene start/end times
                    recompute automatically from durations.
                  </CardDescription>
                </div>
                <div className='flex flex-col items-end gap-1.5'>
                  <div className='flex flex-wrap items-end gap-2'>
                    <div className='flex flex-col gap-1'>
                      <Label htmlFor='cs-target-duration' className='text-xs'>
                        Target duration (s)
                      </Label>
                      <Input
                        id='cs-target-duration'
                        type='number'
                        min={manifest.format_type === 'long_form' ? 181 : 15}
                        max={manifest.format_type === 'short_form' ? 180 : 3600}
                        step={1}
                        value={durationDraft}
                        onChange={(e) => {
                          setDurationDraft(e.target.value)
                          setDurationError(null)
                        }}
                        className='h-8 w-24'
                      />
                    </div>
                    {onRegenerateDuration && (
                      <Button
                        variant='outline'
                        size='sm'
                        onClick={() => {
                          const raw = durationDraft.trim()
                          const val = Number(raw)
                          if (
                            raw === '' ||
                            !Number.isInteger(val) ||
                            val < 15 ||
                            val > 3600
                          ) {
                            setDurationError(
                              'Target duration must be an integer between 15 and 3600 seconds.'
                            )
                            return
                          }
                          if (
                            manifest.format_type === 'short_form' &&
                            val > 180
                          ) {
                            setDurationError(
                              'Short-form target duration must be between 15 and 180 seconds.'
                            )
                            return
                          }
                          if (
                            manifest.format_type === 'long_form' &&
                            val <= 180
                          ) {
                            setDurationError(
                              'Long-form target duration must be between 181 and 3600 seconds.'
                            )
                            return
                          }
                          setDurationError(null)
                          onRegenerateDuration(val)
                        }}
                      >
                        Regenerate
                      </Button>
                    )}
                  </div>
                  {durationError && (
                    <p role='alert' className='text-xs text-destructive'>
                      {durationError}
                    </p>
                  )}
                </div>
              </div>
            </CardHeader>
            <CardContent className='flex flex-col gap-5'>
              {durationMismatch && (
                <Alert variant='destructive'>
                  <AlertTriangle aria-hidden />
                  <AlertTitle>Scene duration mismatch</AlertTitle>
                  <AlertDescription>
                    Scene durations sum to <strong>{sceneDurationSum}s</strong>,
                    but target duration is{' '}
                    <strong>{manifest.target_duration_seconds}s</strong>. Adjust
                    scene lengths so the total matches before exporting.
                  </AlertDescription>
                </Alert>
              )}

              <div className='grid gap-4 md:grid-cols-2'>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-synopsis'>Synopsis</Label>
                  <Textarea
                    id='cs-synopsis'
                    value={manifest.script.synopsis}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        script: { ...prev.script, synopsis: e.target.value },
                      }))
                    }
                  />
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-hook'>
                    Hook ({manifest.script.hook_window_seconds}s window)
                  </Label>
                  <Textarea
                    id='cs-hook'
                    value={manifest.script.hook_concept}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        script: {
                          ...prev.script,
                          hook_concept: e.target.value,
                        },
                      }))
                    }
                  />
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-ending'>Ending</Label>
                  <Textarea
                    id='cs-ending'
                    value={manifest.script.ending}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        script: { ...prev.script, ending: e.target.value },
                      }))
                    }
                  />
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-cta'>Call to action (optional)</Label>
                  <Textarea
                    id='cs-cta'
                    value={manifest.script.cta ?? ''}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        script: {
                          ...prev.script,
                          cta: e.target.value || null,
                        },
                      }))
                    }
                  />
                </div>
              </div>

              <Separator />

              <div className='flex items-center justify-between gap-2'>
                <h3 className='text-sm font-semibold'>
                  Scenes ({manifest.script.scenes.length})
                </h3>
                <span
                  data-testid='scene-duration-sum'
                  className={cn(
                    'text-xs font-medium tabular-nums',
                    durationMismatch
                      ? 'text-destructive'
                      : 'text-muted-foreground'
                  )}
                >
                  Total: {sceneDurationSum}s / {manifest.target_duration_seconds}s
                </span>
              </div>

              <div className='flex flex-col gap-4'>
                {manifest.script.scenes.map((scene, idx) => (
                  <div
                    key={scene.scene_number}
                    className='flex flex-col gap-3 rounded-lg border p-4'
                  >
                    <div className='flex flex-wrap items-center justify-between gap-2'>
                      <div className='flex flex-wrap items-center gap-2'>
                        <Badge variant='secondary'>
                          Scene {scene.scene_number}
                        </Badge>
                        <span className='text-xs text-muted-foreground tabular-nums'>
                          {scene.start_second}s – {scene.end_second}s
                        </span>
                      </div>
                      <div className='flex items-center gap-2'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-duration`}
                          className='text-xs'
                        >
                          Duration (s)
                        </Label>
                        <Input
                          id={`cs-scene-${scene.scene_number}-duration`}
                          type='number'
                          min={1}
                          step={1}
                          value={scene.duration_seconds}
                          onChange={(e) => {
                            const num = Number(e.target.value)
                            handleSceneChange(idx, {
                              duration_seconds: Number.isFinite(num) ? num : 0,
                            })
                          }}
                          className='h-8 w-20'
                        />
                      </div>
                    </div>

                    <div className='grid gap-3 md:grid-cols-2'>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-label`}
                          className='text-xs'
                        >
                          Scene label
                        </Label>
                        <Input
                          id={`cs-scene-${scene.scene_number}-label`}
                          value={scene.label}
                          onChange={(e) =>
                            handleSceneChange(idx, { label: e.target.value })
                          }
                        />
                      </div>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-transition`}
                          className='text-xs'
                        >
                          Transition
                        </Label>
                        <Input
                          id={`cs-scene-${scene.scene_number}-transition`}
                          value={scene.transition}
                          onChange={(e) =>
                            handleSceneChange(idx, {
                              transition: e.target.value,
                            })
                          }
                        />
                      </div>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-vo`}
                          className='text-xs'
                        >
                          Voiceover
                        </Label>
                        <Textarea
                          id={`cs-scene-${scene.scene_number}-vo`}
                          value={scene.voiceover}
                          onChange={(e) =>
                            handleSceneChange(idx, {
                              voiceover: e.target.value,
                            })
                          }
                        />
                      </div>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-dialogue`}
                          className='text-xs'
                        >
                          Dialogue (optional)
                        </Label>
                        <Textarea
                          id={`cs-scene-${scene.scene_number}-dialogue`}
                          value={scene.dialogue ?? ''}
                          onChange={(e) =>
                            handleSceneChange(idx, {
                              dialogue: e.target.value || null,
                            })
                          }
                        />
                      </div>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-visual`}
                          className='text-xs'
                        >
                          Visual action
                        </Label>
                        <Textarea
                          id={`cs-scene-${scene.scene_number}-visual`}
                          value={scene.visual_action}
                          onChange={(e) =>
                            handleSceneChange(idx, {
                              visual_action: e.target.value,
                            })
                          }
                        />
                      </div>
                      <div className='flex flex-col gap-1'>
                        <Label
                          htmlFor={`cs-scene-${scene.scene_number}-audio`}
                          className='text-xs'
                        >
                          Audio / music cue
                        </Label>
                        <Textarea
                          id={`cs-scene-${scene.scene_number}-audio`}
                          value={scene.audio_music_cue}
                          onChange={(e) =>
                            handleSceneChange(idx, {
                              audio_music_cue: e.target.value,
                            })
                          }
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        )}

        {/* 4. Audio / Music */}
        {activeTab === 'audio' && (
          <Card>
            <CardHeader>
              <div className='flex flex-wrap items-center justify-between gap-2'>
                <CardTitle className='flex items-center gap-2 text-base'>
                  <Music aria-hidden className='size-4' />
                  Audio &amp; Music Direction
                </CardTitle>
                <Badge variant='outline'>
                  {label(VOCAL_LABEL, manifest.audio_direction.vocal_target)}
                </Badge>
              </div>
              <CardDescription>
                Original composition guidance. {manifest.audio_direction.rights_note}
              </CardDescription>
            </CardHeader>
            <CardContent className='flex flex-col gap-5'>
              <div className='grid gap-4 md:grid-cols-2'>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-vocal-target'>Vocal target</Label>
                  <select
                    id='cs-vocal-target'
                    className={selectClassName()}
                    value={manifest.audio_direction.vocal_target}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        audio_direction: {
                          ...prev.audio_direction,
                          vocal_target: e.target.value as
                            | 'VOCAL'
                            | 'INSTRUMENTAL'
                            | 'UNKNOWN',
                        },
                      }))
                    }
                  >
                    <option value='VOCAL'>Vocal</option>
                    <option value='INSTRUMENTAL'>Instrumental</option>
                    <option value='UNKNOWN'>Unknown / unspecified</option>
                  </select>
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-audio-mood'>Mood</Label>
                  <Input
                    id='cs-audio-mood'
                    value={manifest.audio_direction.mood}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        audio_direction: {
                          ...prev.audio_direction,
                          mood: e.target.value,
                        },
                      }))
                    }
                  />
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-audio-genre'>Genre direction</Label>
                  <Input
                    id='cs-audio-genre'
                    value={manifest.audio_direction.genre_direction}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        audio_direction: {
                          ...prev.audio_direction,
                          genre_direction: e.target.value,
                        },
                      }))
                    }
                  />
                </div>
                <div className='flex flex-col gap-1.5'>
                  <Label htmlFor='cs-audio-vo'>Voiceover requirements</Label>
                  <Input
                    id='cs-audio-vo'
                    value={manifest.audio_direction.voiceover_requirements}
                    onChange={(e) =>
                      updateManifest((prev) => ({
                        ...prev,
                        audio_direction: {
                          ...prev.audio_direction,
                          voiceover_requirements: e.target.value,
                        },
                      }))
                    }
                  />
                </div>
              </div>

              <div className='grid gap-3 sm:grid-cols-3'>
                <div className='rounded-lg border p-3 text-xs'>
                  <div className='font-medium text-muted-foreground'>
                    Tempo (BPM range)
                  </div>
                  <div className='mt-0.5 text-sm font-semibold'>
                    {manifest.audio_direction.tempo_bpm_min ?? '—'} –{' '}
                    {manifest.audio_direction.tempo_bpm_max ?? '—'} BPM
                  </div>
                </div>
                <div className='rounded-lg border p-3 text-xs'>
                  <div className='font-medium text-muted-foreground'>
                    Style targets
                  </div>
                  <div className='mt-1 flex flex-wrap gap-1'>
                    {manifest.audio_direction.style_targets.length > 0 ? (
                      manifest.audio_direction.style_targets.map((s) => (
                        <Badge key={s} variant='secondary'>
                          {s}
                        </Badge>
                      ))
                    ) : (
                      <span className='text-muted-foreground'>None</span>
                    )}
                  </div>
                </div>
                <div className='rounded-lg border p-3 text-xs'>
                  <div className='font-medium text-muted-foreground'>
                    Instrumentation
                  </div>
                  <div className='mt-0.5 text-foreground'>
                    {manifest.audio_direction.instrumentation.join(', ') || '—'}
                  </div>
                </div>
              </div>

              {manifest.audio_direction.arrangement_sections.length > 0 && (
                <div>
                  <h3 className='mb-2 text-sm font-semibold'>
                    Arrangement sections
                  </h3>
                  <div className='overflow-x-auto rounded-lg border'>
                    <Table aria-label='Arrangement sections'>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Section</TableHead>
                          <TableHead>Timing</TableHead>
                          <TableHead>Energy</TableHead>
                          <TableHead>Description</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {manifest.audio_direction.arrangement_sections.map(
                          (sec) => (
                            <TableRow key={`${sec.section}-${sec.start_second}`}>
                              <TableCell className='font-medium'>
                                {sec.section}
                              </TableCell>
                              <TableCell className='tabular-nums'>
                                {sec.start_second}s – {sec.end_second}s
                              </TableCell>
                              <TableCell>{sec.energy}</TableCell>
                              <TableCell className='whitespace-normal'>
                                {sec.description}
                              </TableCell>
                            </TableRow>
                          )
                        )}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}

              {manifest.audio_direction.scene_music_cues.length > 0 && (
                <div>
                  <h3 className='mb-2 text-sm font-semibold'>
                    Scene music cues
                  </h3>
                  <div className='overflow-x-auto rounded-lg border'>
                    <Table aria-label='Scene music cues'>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Scene</TableHead>
                          <TableHead>Cue type</TableHead>
                          <TableHead>Energy</TableHead>
                          <TableHead>Music cue</TableHead>
                          <TableHead>SFX / ambience</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {manifest.audio_direction.scene_music_cues.map(
                          (cue) => (
                            <TableRow key={cue.scene_number}>
                              <TableCell className='tabular-nums'>
                                {cue.scene_number}
                              </TableCell>
                              <TableCell>{cue.cue_type}</TableCell>
                              <TableCell>{cue.energy_level}</TableCell>
                              <TableCell className='whitespace-normal'>
                                {cue.music_cue}
                              </TableCell>
                              <TableCell className='whitespace-normal'>
                                {cue.sfx_cue}
                              </TableCell>
                            </TableRow>
                          )
                        )}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}

              <div className='grid gap-3 md:grid-cols-2'>
                <div className='rounded-lg border p-3 text-xs'>
                  <h3 className='mb-1 font-semibold text-foreground'>
                    SFX &amp; ambience
                  </h3>
                  <ul className='list-disc ps-4 text-muted-foreground'>
                    {manifest.audio_direction.sound_effects_and_ambience.map(
                      (item) => (
                        <li key={item}>{item}</li>
                      )
                    )}
                  </ul>
                </div>
                <div className='rounded-lg border p-3 text-xs'>
                  <h3 className='mb-1 font-semibold text-foreground'>
                    Mixing considerations
                  </h3>
                  <ul className='list-disc ps-4 text-muted-foreground'>
                    {manifest.audio_direction.mixing_considerations.map(
                      (item) => (
                        <li key={item}>{item}</li>
                      )
                    )}
                  </ul>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* 5. Visual Direction */}
        {activeTab === 'visual' && (
          <Card>
            <CardHeader>
              <div className='flex flex-wrap items-start justify-between gap-3'>
                <div>
                  <CardTitle className='flex items-center gap-2 text-base'>
                    <Video aria-hidden className='size-4' />
                    Visual Direction &amp; Storyboard
                  </CardTitle>
                  <CardDescription>
                    {manifest.visual_direction.style_summary}
                  </CardDescription>
                </div>
                <div className='flex items-center gap-2'>
                  <Label htmlFor='cs-aspect-ratio' className='text-xs'>
                    Aspect ratio
                  </Label>
                  <select
                    id='cs-aspect-ratio'
                    className={cn(selectClassName(), 'h-8 w-24')}
                    value={manifest.aspect_ratio}
                    onChange={(e) =>
                      handleAspectRatioChange(
                        e.target.value as '16:9' | '9:16' | '1:1'
                      )
                    }
                  >
                    <option value='9:16'>9:16</option>
                    <option value='16:9'>16:9</option>
                    <option value='1:1'>1:1</option>
                  </select>
                </div>
              </div>
            </CardHeader>
            <CardContent className='flex flex-col gap-5'>
              {aspectRatioNotice && (
                <Alert>
                  <Info aria-hidden />
                  <AlertTitle>Prose framing note</AlertTitle>
                  <AlertDescription>{aspectRatioNotice}</AlertDescription>
                </Alert>
              )}

              <div className='grid gap-3 md:grid-cols-3 text-xs'>
                <div className='rounded-lg border p-3'>
                  <div className='font-semibold'>Color script</div>
                  <p className='mt-1 text-muted-foreground'>
                    {manifest.visual_direction.color_script}
                  </p>
                </div>
                <div className='rounded-lg border p-3'>
                  <div className='font-semibold'>Character consistency</div>
                  <p className='mt-1 text-muted-foreground'>
                    {manifest.visual_direction.character_consistency_note}
                  </p>
                </div>
                <div className='rounded-lg border p-3'>
                  <div className='font-semibold'>Disclosure reminder</div>
                  <p className='mt-1 text-muted-foreground'>
                    {manifest.visual_direction.disclosure_reminder}
                  </p>
                </div>
              </div>

              <div>
                <h3 className='mb-2 text-sm font-semibold'>
                  Scene storyboard ({manifest.visual_direction.scenes.length})
                </h3>
                <div className='overflow-x-auto rounded-lg border'>
                  <Table aria-label='Visual storyboard scenes'>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Scene</TableHead>
                        <TableHead>Shot / Camera</TableHead>
                        <TableHead>Composition &amp; Lighting</TableHead>
                        <TableHead>Motion / Transition</TableHead>
                        <TableHead>Assets &amp; Captions</TableHead>
                        <TableHead>Audio sync</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {manifest.visual_direction.scenes.map((vs) => (
                        <TableRow key={vs.scene_number}>
                          <TableCell className='align-top tabular-nums'>
                            <div className='font-medium'>#{vs.scene_number}</div>
                            <div className='text-xs text-muted-foreground'>
                              {vs.duration_seconds}s
                            </div>
                          </TableCell>
                          <TableCell className='align-top whitespace-normal text-xs'>
                            <div className='font-medium'>{vs.shot_type}</div>
                            <div className='text-muted-foreground'>
                              {vs.camera_movement}
                            </div>
                          </TableCell>
                          <TableCell className='align-top whitespace-normal text-xs'>
                            <div>{vs.composition_and_framing}</div>
                            <div className='text-muted-foreground'>
                              {vs.lighting_and_atmosphere}
                            </div>
                          </TableCell>
                          <TableCell className='align-top whitespace-normal text-xs'>
                            <div>{vs.animation_or_motion}</div>
                            <div className='text-muted-foreground'>
                              → {vs.transition_to_next}
                            </div>
                          </TableCell>
                          <TableCell className='align-top whitespace-normal text-xs'>
                            <div>{vs.required_asset_types.join(', ')}</div>
                            {vs.text_or_captions && (
                              <div className='text-muted-foreground'>
                                Captions: {vs.text_or_captions}
                              </div>
                            )}
                          </TableCell>
                          <TableCell className='align-top whitespace-normal text-xs'>
                            {vs.audio_sync_cue}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>

              <div>
                <h3 className='mb-2 text-sm font-semibold'>
                  Aggregated asset requirements (
                  {manifest.asset_requirements.length})
                </h3>
                <div className='overflow-x-auto rounded-lg border'>
                  <Table aria-label='Asset requirements'>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Asset ID</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>Aspect</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Scenes</TableHead>
                        <TableHead>Specification</TableHead>
                        <TableHead>License check</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {manifest.asset_requirements.map((asset) => (
                        <TableRow key={asset.asset_id}>
                          <TableCell className='font-mono text-xs'>
                            {asset.asset_id}
                          </TableCell>
                          <TableCell>{asset.asset_type}</TableCell>
                          <TableCell>{asset.aspect_ratio}</TableCell>
                          <TableCell className='tabular-nums'>
                            {asset.quantity}
                          </TableCell>
                          <TableCell className='tabular-nums'>
                            {asset.scene_numbers.join(', ')}
                          </TableCell>
                          <TableCell className='whitespace-normal text-xs'>
                            {asset.specification}
                          </TableCell>
                          <TableCell>
                            <Badge variant='outline'>
                              {asset.license_check_required
                                ? 'Required'
                                : 'Optional'}
                            </Badge>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* 6. Originality & Rights */}
        {activeTab === 'rights' && (
          <Card>
            <CardHeader>
              <CardTitle className='flex items-center gap-2 text-base'>
                <ShieldAlert aria-hidden className='size-4' />
                Originality &amp; Rights Checklist
              </CardTitle>
              <CardDescription>
                Human review is mandatory before publishing or running Phase 4
                generation.
              </CardDescription>
            </CardHeader>
            <CardContent className='flex flex-col gap-4'>
              <Alert variant='destructive'>
                <AlertTriangle aria-hidden />
                <AlertTitle>
                  Not legal advice. A completed checklist is not proof of
                  copyright clearance.
                </AlertTitle>
                <AlertDescription>
                  <p>{manifest.originality_and_rights.disclaimer}</p>
                </AlertDescription>
              </Alert>

              {manifest.originality_and_rights.risk_warnings.length > 0 && (
                <div className='rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-100'>
                  <h3 className='mb-1 font-semibold'>Risk warnings</h3>
                  <ul className='list-disc ps-4'>
                    {manifest.originality_and_rights.risk_warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              <ul className='flex flex-col gap-3'>
                {manifest.originality_and_rights.checklist.map((item) => (
                  <li
                    key={item.id}
                    className='flex flex-col gap-2 rounded-lg border p-3 sm:flex-row sm:items-start sm:justify-between'
                  >
                    <div className='flex flex-col gap-1'>
                      <div className='flex flex-wrap items-center gap-2'>
                        <span className='font-mono text-xs text-muted-foreground'>
                          {item.id}
                        </span>
                        <Badge
                          variant='outline'
                          className={RISK_BADGE[item.risk_level]}
                        >
                          {item.risk_level} risk
                        </Badge>
                      </div>
                      <p className='text-sm font-medium'>{item.statement}</p>
                      <p className='text-xs text-muted-foreground'>
                        {item.review_guidance}
                      </p>
                    </div>
                    <div className='flex shrink-0 flex-col gap-1 sm:w-44'>
                      <Label
                        htmlFor={`cs-check-${item.id}`}
                        className='text-xs'
                      >
                        Review status
                      </Label>
                      <select
                        id={`cs-check-${item.id}`}
                        className={selectClassName()}
                        value={item.status}
                        onChange={(e) =>
                          handleChecklistStatus(
                            item.id,
                            e.target.value as ChecklistItem['status']
                          )
                        }
                      >
                        <option value='pending'>Pending</option>
                        <option value='confirmed'>Confirmed</option>
                        <option value='not_applicable'>Not applicable</option>
                      </select>
                    </div>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        )}

        {/* 7. Manifest & Export */}
        {activeTab === 'manifest' && (
          <Card>
            <CardHeader>
              <div className='flex flex-wrap items-start justify-between gap-3'>
                <div>
                  <CardTitle className='flex items-center gap-2 text-base'>
                    <FileJson aria-hidden className='size-4' />
                    Production Manifest ({MANIFEST_SCHEMA_VERSION})
                  </CardTitle>
                  <CardDescription>
                    Live client-side Zod v4 validation. Structurally valid does
                    not imply legal clearance.
                  </CardDescription>
                </div>
                <div className='flex flex-wrap items-center gap-2'>
                  <Button
                    variant='outline'
                    size='sm'
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload aria-hidden />
                    Import JSON
                  </Button>
                  <Button
                    variant='outline'
                    size='sm'
                    onClick={handleCopyJson}
                  >
                    {copyState === 'copied' ? (
                      <Check aria-hidden />
                    ) : (
                      <ClipboardCopy aria-hidden />
                    )}
                    {copyState === 'copied'
                      ? 'Copied JSON'
                      : copyState === 'failed'
                        ? 'Copy failed'
                        : 'Copy JSON'}
                  </Button>
                  <Button
                    variant='outline'
                    size='sm'
                    onClick={handleExportMarkdown}
                  >
                    <FileText aria-hidden />
                    Download Markdown
                  </Button>
                  <Button size='sm' onClick={handleExportJson}>
                    <Download aria-hidden />
                    Download JSON
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className='flex flex-col gap-4'>
              <div className='flex flex-wrap items-center gap-2'>
                <Badge variant='outline' className={statusInfo.className}>
                  Validation status: {statusInfo.label}
                </Badge>
                <span className='text-xs text-muted-foreground'>
                  {validation.errors.length} error(s) ·{' '}
                  {validation.warnings.length} warning(s)
                </span>
              </div>

              {validation.errors.length > 0 && (
                <Alert variant='destructive'>
                  <XCircle aria-hidden />
                  <AlertTitle>Validation errors</AlertTitle>
                  <AlertDescription>
                    <ul className='list-disc ps-4 text-xs'>
                      {validation.errors.map((err) => (
                        <li key={err}>{err}</li>
                      ))}
                    </ul>
                  </AlertDescription>
                </Alert>
              )}

              {validation.warnings.length > 0 && (
                <Alert>
                  <Info aria-hidden />
                  <AlertTitle>Notes &amp; warnings</AlertTitle>
                  <AlertDescription>
                    <ul className='list-disc ps-4 text-xs'>
                      {validation.warnings.map((warn) => (
                        <li key={warn}>{warn}</li>
                      ))}
                    </ul>
                  </AlertDescription>
                </Alert>
              )}

              <pre
                aria-label='Production manifest JSON preview'
                className='max-h-[32rem] overflow-auto rounded-lg border bg-muted/40 p-3 font-mono text-xs leading-relaxed'
              >
                {JSON.stringify(
                  buildExportPayload(manifest, validation.status),
                  null,
                  2
                )}
              </pre>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}

export function CreativeStudioWorkspace({
  oppKey,
  search,
  importedManifest,
  onBack,
}: {
  oppKey: string | null
  search: AiSearch
  importedManifest?: ProductionManifest | null
  onBack: () => void
}) {
  const [strategyId, setStrategyId] = useState<string | undefined>(undefined)
  const [aspectRatio, setAspectRatio] = useState<
    '16:9' | '9:16' | '1:1' | undefined
  >(undefined)
  const [targetDuration, setTargetDuration] = useState<number | undefined>(
    undefined
  )

  const pkgQuery = useAiCreativePackage(
    oppKey,
    {
      basis: search.basis ?? 'creator',
      period: search.period,
      status: search.status,
      min_items: search.min_items,
      include_observations: search.include_obs,
      ...(strategyId ? { strategy_id: strategyId } : {}),
      ...(aspectRatio ? { aspect_ratio: aspectRatio } : {}),
      ...(targetDuration !== undefined
        ? { target_duration_seconds: targetDuration }
        : {}),
    },
    Boolean(oppKey) && !importedManifest
  )

  if (importedManifest) {
    return (
      <CreativeStudioEditor
        key={`imported:${importedManifest.package_id}`}
        oppKey={null}
        packageData={null}
        initialManifest={importedManifest}
        alternativeDirections={[]}
        bypassLocalDraft
        onBack={onBack}
      />
    )
  }

  return (
    <Loaded q={pkgQuery} label='Creative Studio package'>
      {(res) => (
        <CreativeStudioEditor
          key={oppKey ?? `imported:${res.data.manifest.package_id}`}
          oppKey={oppKey}
          packageData={res}
          initialManifest={res.data.manifest}
          alternativeDirections={res.data.alternative_directions}
          selectedStrategyId={res.data.selected_direction.direction_id}
          onSelectStrategy={(id) => setStrategyId(id)}
          onSelectAspectRatio={(ratio) => setAspectRatio(ratio)}
          onRegenerateDuration={(secs) => setTargetDuration(secs)}
          onBack={onBack}
          isFetching={pkgQuery.isFetching}
        />
      )}
    </Loaded>
  )
}
