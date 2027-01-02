# Retention compliance report

Date: 2026-12-26. Written from repository files only. No database was opened, no command was run against
`vt_real`, and nothing was deleted. This is an engineering assessment, not legal advice.

The rule applied is the project's own: YouTube text and statistics are kept for at most 30 days unless
refreshed (`docs/phase-1/DATA_RETENTION_POLICY.md`, `viraltrack/retention/policy.py`).

## Summary

| Data | Covered by the 30-day policy? | Assessment |
|---|---|---|
| Raw records (videos, channels, statistics) | Yes, by policy and by the retention job | Covered only where the job runs. Nothing runs it for `vt_real` |
| Derived records in the foundation database | Yes | Same condition |
| AI classification evidence | Nothing is persisted | No gap |
| Opportunity assessments and briefs | Nothing is persisted by ViralTrack | A brief the user copies out is outside every control |
| Test fixtures | **No** | Gap. Real titles were found in one test file and are now replaced |
| Screenshots in the repository | **No** | All 20 were viewed. They show demo data, no collected content |
| Exported files | No export feature writes a file | Copied briefs only |
| Documentation and evidence files | **No** | One real channel name and id remains, see finding 3 |
| Git history and GitHub | **No** | The replaced titles remain in earlier commits, see finding 2 |

## How each kind of data is handled

**Raw records.** `videos` and `channels` rows are deleted once their text has not been refreshed for 30 days.
Statistics history, chart rows, title and thumbnail changes and category names are deleted by age. Every table of the
pinned foundation schema is classified, and a test fails if one is not.

**Derived records.** Insights, sponsors, clusters, cached model output and alert payloads are deleted by age. Tags and
niche links are deleted with their video. Text embeddings are columns of `videos` and go with the row.

**AI classification evidence.** Statuses, categories, evidence, music style and vocal presence are computed for each
request. The provider holds the stored tags, disclosure flag, channel country and live status in process memory for at
most 10 minutes, and the API shares a loaded corpus for 60 seconds. A restart clears both.

**Opportunity assessments and briefs.** They are computed for each request. "Copy brief as text" puts a brief on the
user's clipboard. ViralTrack does not know where the user pastes it.

**The job itself.** It works on the one database that `DATABASE_URL` names, and only when it runs. The Compose
`retention` service runs every hour. A native local database such as `vt_real` has no such service.

## Findings

### 1. `vt_real` is probably past the limit

- The collection ran on 2026-11-25, so the 30 days ended on 2026-12-25.
- No worker refreshes that database, and no scheduled job purges it.
- Its last recorded retention report (0 rows affected) dates from the collection day.
- The current contents were **not verified**, because access was not authorised.

Until the owner decides, treat the data as expired and do not use it.

### 2. Real titles were committed

Commit `8395427` (2026-11-29) added titles taken from the collected corpus to `tests/test_ai_intelligence.py`, and
fragments of them to `AI_CONTENT_INTELLIGENCE.md`. This contradicts `LIVE_VALIDATION_PLAN.md`, which says no titles,
ids or tags are kept beyond the database retention.

- All of them are replaced with invented titles in the current files. The invented titles were compared with the old
  ones under rules 1.0.0 and 1.1.0, and both sets give the same statuses, categories and evidence counts.
- **The earlier commits still contain them**, on this machine and on GitHub, where the repository is public. Replacing
  the text in a new commit does not remove it from history. Removing it needs a history rewrite and a force-push, and
  possibly a request to GitHub to clear cached views. That was not authorised and was not done.
- The local, ignored file `.pytest_cache/v/cache/nodeids` may also hold the old titles as test names. It was not
  deleted.

### 3. One real channel name and id is in a report

`docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md`, section 2, names the channel collected on 2026-11-04 and gives
its id. The database it came from was dropped on 2026-11-05. The report is a historical record, so it was left as it
is. `DATA_RETENTION_POLICY.md` already lists bare ids as an open question.

`tests/test_youtube_provider.py` uses one well-known public video id and one channel id to test id formats. No record
shows that ViralTrack collected them, and no title or statistic is stored with them.

### 4. The policy covered the database only

Tests, documents, screenshots and pasted briefs were not mentioned. `DATA_RETENTION_POLICY.md` now states the working
rule for repository files. No automatic check enforces it.

## Owner decisions

| # | Decision | Options |
|---|---|---|
| 1 | `vt_real` | Run the retention job in report mode, then with `--apply`; or drop the database. Both need approval |
| 2 | Titles in Git history | Accept them, or approve a history rewrite and force-push |
| 3 | Channel name and id in the Batch 5 report | Keep as a record, or replace with a neutral description |
| 4 | Legal reading | Whether titles in a public test file, or bare ids, count as stored API data is a question for counsel |
