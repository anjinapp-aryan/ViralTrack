"""Pure, deterministic, multilingual theme extraction from creator-provided metadata.

Extracts recurring words, title bigrams (phrases), hashtags, and creator tags from a cluster of
classified items. Never stores or inspects transcripts, descriptions, or media, and never claims
semantic understanding beyond what is literally present in titles, hashtags, and creator tags.

Unicode handling normalizes text to NFC and groups letter (L*) and combining-mark (M*) runs together
(keeping internal ZWNJ/ZWJ only when flanked by letters/marks) so abugida and abjad scripts such as
Devanagari (Hindi/Marathi), Kannada, Tamil, Telugu, Malayalam, Bengali, Gujarati, Punjabi, and Arabic
remain intact instead of splitting at vowel signs or combining marks.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from viraltrack.intelligence.classifier import labels_of
from viraltrack.intelligence.corpus import ClassifiedItem

THEME_METHOD_VERSION = "themes-rules/1.0.0"

_HASHTAG_RE = re.compile(r"#\S+", re.UNICODE)
_JOINERS = frozenset({"\u200c", "\u200d"})

_RAW_STOPWORDS = (
    # English filler and function words
    "a", "an", "and", "the", "of", "to", "in", "on", "for", "with", "by", "from", "at", "is", "are",
    "was", "were", "be", "been", "this", "that", "these", "those", "it", "its", "my", "your", "our",
    "their", "you", "me", "we", "he", "she", "they", "them", "his", "her", "or", "as", "but", "not",
    "no", "all", "one", "out", "up", "so", "if", "do", "how", "what", "when", "where", "why", "who",
    "into", "over", "about", "after", "before", "more", "most", "just", "only", "very", "now", "here",
    "there", "will", "can", "get", "got", "has", "have", "had",
    # Format, platform, engagement, and restricted-metric boilerplate
    "new", "full", "hd", "4k", "8k", "official", "video", "videos", "song", "songs", "music", "audio",
    "shorts", "short", "reels", "reel", "status", "viral", "trending", "trend", "explore", "fyp",
    "foryou", "foryoupage", "subscribe", "subscriber", "subscribers", "like", "share", "channel", "youtube", "ytshorts",
    "youtubeshorts", "instagram", "tiktok", "facebook", "whatsapp", "clip", "clips", "feed",
    "ft", "feat", "featuring", "vs", "part", "ep", "episode", "version", "latest", "best", "top",
    "free", "mv", "cover", "remix", "lyrics", "lyrical", "live", "mix", "edit", "edits", "update",
    "outlier", "rpm", "vsr", "acceleration", "breakout", "score", "velocity",
    # AI and generation tool boilerplate
    "ai", "aimusic", "aisong", "aisongs", "aivideo", "aivideos", "aianimation", "aiart",
    "aigenerated", "generated", "made", "created", "using", "suno", "udio", "sora", "kling", "veo",
    "runway", "runwayml", "midjourney", "luma", "pika", "hailuo", "pixverse", "elevenlabs", "heygen",
    "synthesia", "riffusion", "mubert", "soundraw", "dalle", "vidu", "viggle", "hedra", "minimax",
    # Language names
    "hindi", "english", "kannada", "tamil", "telugu", "malayalam", "bengali", "marathi", "gujarati",
    "punjabi", "bhojpuri", "spanish", "french", "german", "japanese", "korean", "urdu", "nepali",
    "arabic", "portuguese", "russian", "indonesian", "italian", "thai", "turkish", "chinese",
    # Years
    "2023", "2024", "2025", "2026", "2027", "2028",
    # Compacted multi-word boilerplate (hashtags and creator tags)
    "newsong", "fullsong", "officialvideo", "latestvideo", "musicvideo", "fullvideo", "lyricalvideo",
    "statusvideo", "whatsappstatus", "hdvideo", "4kvideo", "8kvideo", "shortsfeed", "reelsindia",
    "newvideo", "bestvideo", "topvideo", "hindisong", "kannadasong", "tamilsong", "telugusong",
    "malayalamsong", "bengalisong", "marathisong", "gujaratisong", "punjabisong", "bhojpurisong",
    "englishsong", "officialaudio", "fullaudio", "videosong", "audiosong", "officialmusicvideo",
    "latestmusicvideo", "newmusicvideo", "shortfilm", "shortsvideo", "shortvideo", "aimusicvideo",
    "aishorts", "aistory", "aistories", "aimovie", "aifilm", "aicover", "airemix", "aivocals",
    "aisinger", "aigeneratedmusic", "aigeneratedvideo", "aigeneratedsong", "madewithai",
    "createdwithai", "generatedbyai", "lyricvideo", "musicvideos", "newsongs", "latestnews",
    # Common Hindi (Devanagari) boilerplate
    "गाना", "गीत", "वीडियो", "नया", "नई", "नए", "फुल", "सॉन्ग", "ऑफिशियल", "शॉर्ट्स",
    "और", "का", "की", "के", "में", "से", "को", "है", "हैं", "पर", "ने", "यह", "वो", "एक",
    # Common Kannada boilerplate
    "ಹಾಡು", "ಹಾಡುಗಳು", "ಗೀತೆ", "ವಿಡಿಯೋ", "ಹೊಸ", "ಮತ್ತು", "ಒಂದು", "ಶಾರ್ಟ್ಸ್",
    # Common Tamil boilerplate
    "பாடல்", "பாடல்கள்", "வீடியோ", "புதிய", "மற்றும்", "ஒரு", "இந்த", "அந்த",
    # Common Telugu boilerplate
    "పాట", "పాటలు", "వీడియో", "కొత్త", "మరియు", "ఒక",
    # Common Spanish boilerplate
    "nuevo", "nueva", "cancion", "canción", "oficial", "para", "con", "por", "una", "uno",
    "las", "los", "del", "que", "como", "más", "mas",
    # Common French boilerplate
    "nouveau", "nouvelle", "chanson", "officiel", "officielle", "pour", "avec", "dans",
    "les", "des", "une", "sur", "pas", "qui",
)

STOPWORDS: frozenset[str] = frozenset(
    unicodedata.normalize("NFC", word).lower() for word in _RAW_STOPWORDS
)

BANNED_PHRASES: frozenset[str] = frozenset(
    {"per subscriber", "per subscribers", "market share"}
)

_SOURCE_ORDER = ("hashtag", "tag", "title")
_KIND_PRIORITY = {"phrase": 0, "word": 1, "tag": 2}


@dataclass(frozen=True)
class ThemeDetail:
    """A single recurring theme extracted from cluster metadata."""

    term: str
    items: int
    share: float
    strength: str  # "strong" | "moderate" | "weak"
    kind: str      # "word" | "phrase" | "tag"
    sources: tuple[str, ...]  # subset of ("title", "hashtag", "tag"), sorted

    def to_dict(self) -> dict[str, object]:
        return {
            "term": self.term,
            "items": self.items,
            "share": round(self.share, 4),
            "strength": self.strength,
            "kind": self.kind,
            "sources": list(self.sources),
        }


def _is_word_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return bool(cat) and cat[0] in ("L", "M")


def _tokenize(text: str) -> list[str]:
    """Split text into NFC-normalized lowercase word tokens preserving combining marks.

    Groups consecutive Unicode letters (L*) and combining marks (M*). Internal ZWNJ (U+200C) and
    ZWJ (U+200D) joiners are preserved only when flanked on both sides by a letter or mark.
    """
    normalized = unicodedata.normalize("NFC", text or "")
    tokens: list[str] = []
    buf: list[str] = []
    length = len(normalized)

    for idx, ch in enumerate(normalized):
        if _is_word_char(ch):
            buf.append(ch)
        elif ch in _JOINERS and buf and idx + 1 < length and _is_word_char(normalized[idx + 1]):
            buf.append(ch)
        else:
            if buf:
                tokens.append(unicodedata.normalize("NFC", "".join(buf)).lower())
                buf.clear()

    if buf:
        tokens.append(unicodedata.normalize("NFC", "".join(buf)).lower())
    return tokens


def _normalize_label(raw: str) -> str:
    """Normalize a compacted hashtag or creator tag and trim surrounding non-word punctuation."""
    norm = unicodedata.normalize("NFC", raw).lower()
    start = 0
    end = len(norm)
    while start < end and not _is_word_char(norm[start]) and not norm[start].isdigit():
        start += 1
    while end > start and not _is_word_char(norm[end - 1]) and not norm[end - 1].isdigit():
        end -= 1
    return norm[start:end]


def _has_letter(term: str) -> bool:
    return any(unicodedata.category(ch).startswith("L") for ch in term)


def _is_valid_term(term: str) -> bool:
    if not term or term in STOPWORDS or term.isdigit() or not _has_letter(term):
        return False
    min_len = 3 if term.isascii() else 2
    return len(term) >= min_len


def strength_of(count: int, total_items: int) -> str:
    """Classify recurrence strength from item count and share of the cluster."""
    share = count / total_items if total_items > 0 else 0.0
    if count >= max(3, math.ceil(total_items * 0.5)):
        return "strong"
    if count >= 2 and share >= 0.25:
        return "moderate"
    return "weak"


def extract_item_terms(item: ClassifiedItem) -> dict[str, tuple[str, set[str]]]:
    """Extract deduplicated candidate terms from one item's title, hashtags, and creator tags.

    Returns a mapping ``term -> (kind, sources)`` where ``kind`` is ``"word"``, ``"phrase"``, or
    ``"tag"`` and ``sources`` is a non-empty subset of ``{"title", "hashtag", "tag"}``.
    """
    out: dict[str, tuple[str, set[str]]] = {}

    def _record(term: str, kind: str, source: str) -> None:
        existing = out.get(term)
        if existing is None:
            out[term] = (kind, {source})
            return
        prev_kind, prev_sources = existing
        prev_sources.add(source)
        # Prefer "phrase" > "word" > "tag" when the same term appears in multiple roles.
        if _KIND_PRIORITY[kind] < _KIND_PRIORITY[prev_kind]:
            out[term] = (kind, prev_sources)

    raw_title = item.content.title or ""
    hashtags, tags = labels_of(raw_title, item.tags)

    for raw_tag in hashtags:
        term = _normalize_label(raw_tag)
        if _is_valid_term(term):
            _record(term, "tag", "hashtag")

    for raw_tag in tags:
        term = _normalize_label(raw_tag)
        if _is_valid_term(term):
            _record(term, "tag", "tag")

    title_no_hashtags = _HASHTAG_RE.sub(" ", raw_title)
    tokens = _tokenize(title_no_hashtags)

    for token in tokens:
        if _is_valid_term(token):
            _record(token, "word", "title")

    for idx in range(len(tokens) - 1):
        w1, w2 = tokens[idx], tokens[idx + 1]
        if w1 == w2:
            continue
        if _is_valid_term(w1) and _is_valid_term(w2):
            phrase = f"{w1} {w2}"
            if phrase not in BANNED_PHRASES and phrase not in STOPWORDS:
                _record(phrase, "phrase", "title")

    return out


def extract_theme_details(
    items: Sequence[ClassifiedItem],
    *,
    min_items: int = 2,
    max_themes: int = 6,
    include_phrases: bool = True,
) -> tuple[ThemeDetail, ...]:
    """Return recurring theme details with counts, shares, recurrence strength, and provenance.

    Each term is counted at most once per item. Only terms appearing in at least ``min_items``
    items are returned.
    """
    total_items = len(items)
    if total_items == 0 or max_themes <= 0:
        return ()

    counts: Counter[str] = Counter()
    kinds: dict[str, str] = {}
    sources_by_term: dict[str, set[str]] = {}

    for item in items:
        item_terms = extract_item_terms(item)
        for term, (kind, sources) in item_terms.items():
            if not include_phrases and kind == "phrase":
                continue
            counts[term] += 1
            prev_kind = kinds.get(term)
            if prev_kind is None or _KIND_PRIORITY[kind] < _KIND_PRIORITY[prev_kind]:
                kinds[term] = kind
            sources_by_term.setdefault(term, set()).update(sources)

    threshold = max(1, min_items)
    candidates = [term for term, count in counts.items() if count >= threshold]

    if include_phrases:
        candidates.sort(key=lambda t: (-counts[t], 0 if kinds[t] == "phrase" else 1, t))
    else:
        candidates.sort(key=lambda t: (-counts[t], t))

    details: list[ThemeDetail] = []
    for term in candidates[:max_themes]:
        count = counts[term]
        share = count / total_items
        ordered_sources = tuple(s for s in _SOURCE_ORDER if s in sources_by_term[term])
        details.append(
            ThemeDetail(
                term=term,
                items=count,
                share=share,
                strength=strength_of(count, total_items),
                kind=kinds[term],
                sources=ordered_sources,
            )
        )
    return tuple(details)


def extract_themes(
    items: Sequence[ClassifiedItem],
    *,
    min_items: int = 2,
    max_themes: int = 6,
    include_phrases: bool = False,
) -> tuple[tuple[str, int], ...]:
    """Return ``((term, item_count), ...)`` for recurring themes.

    Defaults to ``include_phrases=False`` to remain backward-compatible with unigram/tag theme
    tuples ordered by ``(-count, term)``.
    """
    details = extract_theme_details(
        items,
        min_items=min_items,
        max_themes=max_themes,
        include_phrases=include_phrases,
    )
    return tuple((d.term, d.items) for d in details)
