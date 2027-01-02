# Country Intelligence and AI Music Intelligence

Date: 2026-12-26. Tested offline with synthetic data only: no YouTube request, no quota, no worker, no database
change. The submodule is unchanged at `d872014`.

Most of this milestone was already in commit `6235cfe`. This change is the result of checking that commit
against the milestone's requirements and fixing what did not hold.

## What was wrong, and the fix

| Problem | Fix |
|---|---|
| The worldwide panel's "AI status" list counted the whole classified corpus, while every other number counted matching items | `/api/v1/ai/countries` returns `worldwide`, and every list in it counts the same matching items |
| No worldwide trend by discovery market, because market rows cannot be added up (one video can be in several) | `worldwide` counts each video once, so the trend works on both bases |
| Music style and vocal filters carried to AI Video Intelligence returned nothing, and the page called it "a real zero" | The filters stay in the URL for the other pages, are not sent there, and are marked "not applied on this page" |
| "Recently discovered opportunities" was ordered by group size | Ordered by the newest supporting video, unknown dates last |
| Two music rules claimed more than the wording said | `ai-music-rules/1.1.0`, see `MUSIC_SUBCATEGORIES.md` |
| The comparison table could not be scrolled with a keyboard on a phone | The table is a focusable, labelled region |
| Browse and AI Video jumped from the page title to the video card headings, skipping a level | The result count is a second-level heading, and a test checks heading order on every AI page |
| Every assessment region on the opportunities page had the same name | Each region is named after its opportunity |

Country rows and the comparison also gained vocal presence. In the comparison, music shares are taken within a
country's AI music items, and a country with none shows a dash. Country panels gained classification evidence, a link
to the matching opportunities, and a statement that audience country is unavailable.

## API change

Additive, on `GET /api/v1/ai/countries` only:

- `worldwide` (`CorpusBreakdown`): every matching item once. The `country[]` parameter does not limit it.
- Each row gains `by_confidence` and `by_vocal`.

No table, migration or stored value was added. The Country Explorer now makes one request fewer.

## Reuse audit (2026-12-26)

Licences and activity were read from the GitHub API on that date.

| Candidate | Licence | Finding | Decision |
|---|---|---|---|
| This repository: corpus cache, filters, `BarList`, `CountryTrend`, `Intl.DisplayNames` | own code | Covers country names, search, counts, bars and trends | **REUSE** |
| recharts/recharts | MIT, active | Full chart library | Not added: the existing bars and strip also work as accessible lists and tables |
| airbnb/visx | MIT, active | Chart primitives | Not added, same reason |
| zcreativelabs/react-simple-maps | MIT, active | World map | Not added: a shaded map of a small collected sample would look like market share |
| umpirsky/country-list | MIT, active | Country names | Not needed: the browser provides them |
| lukes/ISO-3166-Countries-with-Regional-Codes | CC BY-SA 4.0 | Country and region codes | Rejected: share-alike licence, and no region grouping is needed |
| pemistahl/lingua-py | Apache-2.0, active | Language detection | Not added: the foundation already stores a language, and language must never decide a country |
| akurihara/musictaxonomy | MIT, last push 2022 | Per its README, a web app that visualises a listener's own taste | Not adopted: a different purpose |
| Chaolei98/MusicDET, Intrect-io/artifactbench | MIT, active | Per their READMEs, an AI music detector that preprocesses audio, and a benchmark for such detectors | Not adopted: they need the audio, which ViralTrack may not download |
| MTG/essentia | AGPL-3.0 | Audio analysis | Rejected: licence, and it needs audio |

Result: no new dependency.

## Known limits

- Counts describe the collected corpus: at most the 500 most viewed videos of the period.
- Creator country is declared by the channel and unverified. Discovery market exists only for ViralTrack's own
  regional collections. Audience country has no approved source.
- "Recent discoveries" uses the publication day, not the day ViralTrack collected the video.
- The page orders opportunities among the 20 best-supported groups the API returns by default.
- Music rules 1.1.0 have not been measured on real data.
