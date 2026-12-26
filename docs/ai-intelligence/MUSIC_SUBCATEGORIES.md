# AI music subcategories: rules `ai-music-rules/1.1.0`

**Code:** `viraltrack/intelligence/music.py`. Tests: section J of `tests/test_ai_intelligence.py`.

**API:**
- Each AI video carries an `AIVideo.music` field.
- The summary adds `by_vocal` and `by_music_style`.
- Every `/api/v1/ai/*` route accepts the `vocal[]` and `music_style[]` filters.

## Scope

The profile applies only to items that the AI classifier has already labelled `AI_MUSIC_VIDEO` or
`AI_MUSIC_AUDIO`. Those two categories stay separate: the music profile adds to the category and never
replaces it.

The music rules never decide whether an item is AI.

`AI_VIDEO_WITH_MUSIC` has no profile, because its music only supports the visuals. Every other category has
`music: null`, which means *not applicable*.

## Evidence sources

The rules use only:

- the title
- the hashtags in the title
- the creator's tags, as the data source stored them

They do not use:

- audio
- transcripts
- descriptions (the data source does not expose them)
- thumbnails
- deity, artist or film names

## Dimension 1: vocal presence

| Value | Inclusion criterion |
|---|---|
| VOCAL | Explicit vocal wording: lyrics, lyrical, vocals, singer, sung by, duet, rap, qawwali, ghazal, lullaby, a cappella. |
| INSTRUMENTAL | "instrumental", "no vocals" or "without vocals". Or a named instrument (piano, flute, violin, cello, guitar, sitar, veena, santoor, tabla, shehnai, bansuri), but only when the title does not call the item a song. |
| UNKNOWN | No such wording, or both kinds of wording at once. A contradiction is never resolved by guessing. |

"Song" alone is **not** evidence of vocals, because creators call instrumentals songs too.

## Dimension 2: style (multi-label, can be empty)

| Style | Inclusion criterion (one explicit term) |
|---|---|
| DEVOTIONAL | devotional, bhajan, bhakti, aarti, mantra, kirtan, stotram, chalisa, shloka, worship, gospel, hymn, praise song, sufi, naat, qawwali. Native-script terms: भजन, भक्ति, ಭಕ್ತಿ, ಭಜನೆ, பக்தி, భక్తి, ഭക്തി. |
| ROMANTIC_EMOTIONAL | romantic, romance, love song, sad song, sad music, heartbreak, heart touching, breakup song, emotional. Transliterated terms: ishq, pyaar, prema, preethi, mohabbat, kadhal. Native-script terms: 사랑, प्यार, ಪ್ರೀತಿ, காதல், ప్రేమ. |
| CINEMATIC | cinematic, epic music, epic orchestral, orchestral, trailer music, film score, movie score, OST. On an AI_MUSIC_VIDEO, "cinematic" alone does not count: it must describe the music ("cinematic music", "cinematic score", "cinematic soundtrack"). |
| BACKGROUND_AMBIENT | lo-fi, background music, BGM, ambient, relaxing music, sleep music, study music, meditation music, chill beats, chillhop, no copyright music, royalty free music, calm music. |

- **No style term:** `styles` is empty. Counts and filters call this `UNSPECIFIED`, and the UI shows "Style not
  stated". It means the wording does not say. It does not mean the style is absent.
- **Several terms:** each matching style is listed. A summary counts the item once in each style.
- **Evidence:** every assignment records the matched term and where it was found (`style_evidence`,
  `vocal_reason`).

## Change in 1.1.0 (2026-12-26)

Both changes remove a claim the wording did not support. Neither adds a new style.

- **An instrument name no longer makes a song instrumental.** "Romantic guitar love song" was INSTRUMENTAL. It
  is now UNKNOWN, and the reason says the title calls it a song, which may be sung. "Instrumental" and "no
  vocals" still decide on their own.
- **"Cinematic" on a music video no longer describes the music.** The AI classifier reads "cinematic" as visual
  evidence, so the same word both made an item a music video and gave its music the CINEMATIC style.

**Known limit.** An instrument name in the title of a sung song that never says "song" still reads as
INSTRUMENTAL, for example "Piano Man cover".

## How the requested subcategories map to the two dimensions

| Requested | How to select it |
|---|---|
| AI vocal songs | vocal = VOCAL |
| AI instrumental music | vocal = INSTRUMENTAL |
| AI devotional music | style = DEVOTIONAL |
| AI romantic or emotional music | style = ROMANTIC_EMOTIONAL |
| AI cinematic music | style = CINEMATIC |
| AI background music | style = BACKGROUND_AMBIENT |
| AI music videos | category = AI_MUSIC_VIDEO |
| AI audio-only content | category = AI_MUSIC_AUDIO: audio is the product. The metadata cannot prove that a file has no picture. |

## Confidence

There is no probability. A style or a vocal value is reported only when its term is present, and anything
else stays unknown or unspecified. The confidence of the underlying AI status still comes from the AI
classifier.

## Why no instrumental-genre or mood model

The open-source review for this milestone checked these options:

- **MusicBrainz genres (CC0):** a vocabulary reference only. No text was copied from it, and its tags data
  is CC BY-NC-SA.
- **Zero-shot NLI models:** about 0.5 GB to download, probabilistic, and missing Kannada and Telugu.
- **essentia:** AGPL and audio-only.

None of them fits classifying metadata only, offline, with no model and with evidence. Hand-written lexicons
keep every decision explainable.

## Changing the rules

Changing any lexicon is a method change:

1. Bump `MUSIC_RULES_VERSION`.
2. Update this file.
3. Add a regression test for the new term.
