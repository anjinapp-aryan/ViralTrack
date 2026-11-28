import { Music2 } from 'lucide-react'
import type { AiVideo } from '@/lib/api/client'
import { Badge } from '@/components/ui/badge'
import {
  MUSIC_RULES_HINT,
  MUSIC_STYLE_LABEL,
  VOCAL_LABEL,
  label,
} from '../labels'

type Music = NonNullable<AiVideo['music']>

/** Vocal presence and styles of one AI music item, exactly as the backend's rules found them. */
export function MusicBadges({ music }: { music: Music }) {
  return (
    <div
      role='group'
      aria-label='AI music profile'
      className='flex flex-wrap items-center gap-1.5'
    >
      <Music2 aria-hidden className='size-3.5 text-muted-foreground' />
      <Badge
        variant='outline'
        className={
          music.vocal === 'UNKNOWN'
            ? 'border-dashed text-muted-foreground'
            : undefined
        }
      >
        {label(VOCAL_LABEL, music.vocal)}
      </Badge>
      {music.styles.length > 0 ? (
        music.styles.map((s) => (
          <Badge key={s} variant='outline'>
            {label(MUSIC_STYLE_LABEL, s)}
          </Badge>
        ))
      ) : (
        <Badge
          variant='outline'
          className='border-dashed text-muted-foreground'
        >
          {MUSIC_STYLE_LABEL.UNSPECIFIED}
        </Badge>
      )}
    </div>
  )
}

/** The wording behind the music labels. */
export function MusicWhy({ music }: { music: Music }) {
  return (
    <details className='text-xs'>
      <summary className='cursor-pointer text-muted-foreground hover:text-foreground'>
        Why these music labels
      </summary>
      <div className='mt-1.5 flex flex-col gap-1'>
        <p>
          <span className='font-medium'>Vocals: </span>
          {music.vocal_reason}
        </p>
        {music.style_evidence.length > 0 ? (
          <ul className='list-disc ps-4 text-muted-foreground'>
            {music.style_evidence.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        ) : (
          <p className='text-muted-foreground'>
            Style: no style term in the title or creator tags.
          </p>
        )}
        <p className='text-muted-foreground'>
          {MUSIC_RULES_HINT} Rules {music.rules_version}.
        </p>
      </div>
    </details>
  )
}
