"""AI music subcategories from metadata: two independent dimensions. Pure: no I/O, no model, no audio.

This applies only to items already classified as AI_MUSIC_VIDEO or AI_MUSIC_AUDIO. It never decides whether
something is AI; the AI classifier does that. Other categories get no music profile (None, not applicable).
AI_VIDEO_WITH_MUSIC is excluded because its music only supports the visuals.

1. Vocal presence: VOCAL, INSTRUMENTAL or UNKNOWN.
   - VOCAL needs explicit wording: lyrics, lyrical, vocals, singer, sung, duet, rap, qawwali, ghazal or
     lullaby.
   - INSTRUMENTAL needs "instrumental" or "no vocals", or a named instrument (piano, flute, violin, guitar,
     sitar, veena ...) when the title does not call the item a song. A "guitar love song" is usually sung,
     so an instrument name alone decides nothing there.
   - Evidence for both is contradictory, so the result is UNKNOWN. No evidence is also UNKNOWN. "Song" alone
     is not evidence of vocals, because creators call instrumentals songs too.
2. Style: any of DEVOTIONAL, ROMANTIC_EMOTIONAL, CINEMATIC and BACKGROUND_AMBIENT, or none.
   - Each style needs one explicit term from its lexicon in the title, a hashtag or a creator tag.
   - On an AI_MUSIC_VIDEO, "cinematic" alone usually describes the picture (the classifier itself reads it
     as visual evidence), so CINEMATIC needs wording about the music: "cinematic music", "film score" ...
   - Deity, artist and film names are not used, so a style is never inferred from who or what a song is
     about.
   - No match means no style (an empty list), shown as "Unspecified". It is never guessed.

Every assignment records the term that matched and where it was found (title or creator_tags).

The lexicons are hand-written English terms plus common transliterated Indic terms, and a few native-script
words. Genre vocabulary was checked against the CC0 MusicBrainz genre list; no text was copied from it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from viraltrack.intelligence.classifier import labels_of
from viraltrack.intelligence.taxonomy import ContentCategory

MUSIC_RULES_VERSION = "ai-music-rules/1.1.0"
MUSIC_CATEGORIES = (ContentCategory.AI_MUSIC_VIDEO, ContentCategory.AI_MUSIC_AUDIO)

_F = re.IGNORECASE | re.UNICODE


class Vocal(str, Enum):
    VOCAL = "VOCAL"
    INSTRUMENTAL = "INSTRUMENTAL"
    UNKNOWN = "UNKNOWN"


class MusicStyle(str, Enum):
    DEVOTIONAL = "DEVOTIONAL"
    ROMANTIC_EMOTIONAL = "ROMANTIC_EMOTIONAL"
    CINEMATIC = "CINEMATIC"
    BACKGROUND_AMBIENT = "BACKGROUND_AMBIENT"


@dataclass(frozen=True)
class MusicProfile:
    vocal: Vocal
    vocal_reason: str
    styles: tuple[MusicStyle, ...]
    style_evidence: tuple[str, ...]
    rules_version: str = MUSIC_RULES_VERSION


def _rx(words: str) -> re.Pattern:
    return re.compile(rf"(?<![\w-])(?:{words})(?![\w-])", _F)


_VOCAL_RX = _rx(
    r"lyrics?|lyrical|vocals?|singers?|sung by|duet|rap|qawwali|ghazal|lullaby|a cappella|acapella"
)
_VOCAL_LABELS = frozenset({"lyrics", "lyrical", "vocals", "aivocals", "aisinger", "singer", "duet", "rap"})
_INSTRUMENTAL_RX = _rx(r"instrumentals?|no vocals|without vocals")
_INSTRUMENTAL_LABELS = frozenset({"instrumental", "aiinstrumental", "novocals"})
# A named instrument is weaker evidence: it is ignored when the title calls the item a song (1.1.0).
_INSTRUMENT_RX = _rx(
    r"piano|flute|violin|cello|guitar|sitar|veena|santoor|tabla|shehnai|bansuri"
)
_INSTRUMENT_LABELS = frozenset({
    "piano", "pianomusic", "flute", "flutemusic", "violin", "guitar", "sitar", "veena",
})
# Not song words: "no singing", संगीत (music, contains गीत) and বাগান (garden, contains গান).
_SONG_RX = re.compile(
    r"(?<![\w-])(?:songs?|(?<!no )(?<!without )singing)(?![\w-])"
    r"|ಹಾಡು|ಗೀತೆ|गाना|(?<!सं)गीत|பாடல்|పాట|ഗാനം|(?:^|(?<=[\s|,.:;!?#()\[\]/-]))গান|노래|歌",
    _F,
)

_STYLE_RX = {
    MusicStyle.DEVOTIONAL: re.compile(
        r"(?<![\w-])(?:devotional|bhajans?|bhakti|aarti|arati|mantras?|kirtan|keerthane|stotram|stotra|"
        r"chalisa|shlokas?|slokas?|worship|gospel|hymns?|praise song|sufi|naat|qawwali)(?![\w-])"
        r"|भजन|भक्ति|ಭಕ್ತಿ|ಭಜನೆ|பக்தி|భక్తి|ഭക്തി",
        _F,
    ),
    MusicStyle.ROMANTIC_EMOTIONAL: re.compile(
        r"(?<![\w-])(?:romantic|romance|love songs?|sad songs?|sad music|heartbreak|heart touching|"
        r"breakup songs?|emotional|ishq|pyaar|pyar|prema|preethi|mohabbat|kadhal)(?![\w-])"
        r"|사랑|प्यार|ಪ್ರೀತಿ|காதல்|ప్రేమ",
        _F,
    ),
    MusicStyle.CINEMATIC: _rx(
        r"cinematic|epic music|epic orchestral|orchestral|trailer music|film score|movie score|ost"
    ),
    MusicStyle.BACKGROUND_AMBIENT: _rx(
        r"lo-?fi|background music|bgm|ambient|relaxing music|sleep music|study music|meditation music|"
        r"chill beats|chillhop|no copyright music|royalty free music|calm music"
    ),
}
_STYLE_LABELS = {
    MusicStyle.DEVOTIONAL: frozenset({
        "devotional", "aidevotional", "bhajan", "aibhajan", "bhakti", "aarti", "mantra", "kirtan",
        "worship", "gospel", "hymn", "devotionalsong", "bhaktisong", "sufi",
    }),
    MusicStyle.ROMANTIC_EMOTIONAL: frozenset({
        "romantic", "romanticsong", "lovesong", "sadsong", "heartbreak", "emotional", "emotionalsong",
        "breakupsong",
    }),
    MusicStyle.CINEMATIC: frozenset({
        "cinematic", "aicinematic", "cinematicmusic", "epicmusic", "orchestral", "trailermusic", "filmscore",
    }),
    MusicStyle.BACKGROUND_AMBIENT: frozenset({
        "lofi", "lofimusic", "backgroundmusic", "bgm", "ambient", "ambientmusic", "relaxingmusic",
        "sleepmusic", "studymusic", "meditationmusic", "chillbeats", "nocopyrightmusic",
    }),
}

# On a music video, "cinematic" must be said of the music, not of the picture (1.1.0).
_CINEMATIC_VIDEO_RX = _rx(
    r"(?:cinematic[\s-]+(?:background\s+)?|epic\s+|trailer\s+)music(?!\s+videos?(?![\w-]))|"
    r"cinematic[\s-]+(?:score|soundtrack|instrumental)|orchestral|film score|movie score|ost"
)
_CINEMATIC_VIDEO_LABELS = _STYLE_LABELS[MusicStyle.CINEMATIC] - {"cinematic", "aicinematic"}


def _style_rules(category: ContentCategory, style: MusicStyle) -> tuple[re.Pattern, frozenset[str]]:
    if style is MusicStyle.CINEMATIC and category is ContentCategory.AI_MUSIC_VIDEO:
        return _CINEMATIC_VIDEO_RX, _CINEMATIC_VIDEO_LABELS
    return _STYLE_RX[style], _STYLE_LABELS[style]


def _find(rx: re.Pattern, labels_set: frozenset[str], title: str, tag_text: str, hashtags: set[str],
          tag_labels: set[str]) -> str | None:
    """The first matching term with where it was found, or None."""
    m = rx.search(title)
    if m:
        return f'"{m.group(0).strip().lower()}" in the title'
    hit = sorted(hashtags & labels_set)
    if hit:
        return f"#{hit[0]} in the title"
    m = rx.search(tag_text)
    if m:
        return f'"{m.group(0).strip().lower()}" in the creator\'s tags'
    hit = sorted(tag_labels & labels_set)
    if hit:
        return f"{hit[0]} in the creator's tags"
    return None


def profile(category: ContentCategory, title: str | None, tags: tuple[str, ...]) -> MusicProfile | None:
    if category not in MUSIC_CATEGORIES:
        return None
    title_text = (title or "").lower()
    tag_text = " | ".join(t.lower() for t in tags)
    hashtags, tag_labels = labels_of(title, tags)
    where = (title_text, tag_text, hashtags, tag_labels)

    sung = _find(_VOCAL_RX, _VOCAL_LABELS, *where)
    played = _find(_INSTRUMENTAL_RX, _INSTRUMENTAL_LABELS, *where)
    named = None if played else _find(_INSTRUMENT_RX, _INSTRUMENT_LABELS, *where)
    maybe_sung = bool(named and _SONG_RX.search(title_text))
    if named and not maybe_sung:
        played = named
    if sung and played:
        vocal = Vocal.UNKNOWN
        vocal_reason = f"contradictory: vocal wording ({sung}) and instrumental ({played})"
    elif sung:
        vocal, vocal_reason = Vocal.VOCAL, f"vocal wording: {sung}"
    elif played:
        vocal, vocal_reason = Vocal.INSTRUMENTAL, f"instrumental wording: {played}"
    elif maybe_sung:
        vocal = Vocal.UNKNOWN
        vocal_reason = f"an instrument is named ({named}), but the title calls it a song, which may be sung"
    else:
        vocal, vocal_reason = Vocal.UNKNOWN, "no wording says whether it is sung or instrumental"

    styles, evidence = [], []
    for style in MusicStyle:
        hit = _find(*_style_rules(category, style), *where)
        if hit:
            styles.append(style)
            evidence.append(f"{style.value}: {hit}")
    return MusicProfile(vocal, vocal_reason, tuple(styles), tuple(evidence))


def by_vocal(music: MusicProfile | None) -> list[str]:
    return [music.vocal.value] if music else []


def by_style(music: MusicProfile | None) -> list[str]:
    if music is None:
        return []
    return [s.value for s in music.styles] or [UNSPECIFIED]


UNSPECIFIED = "UNSPECIFIED"   # a music item with no style evidence; a filter and count value, not a style
