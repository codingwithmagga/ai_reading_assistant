# Summary Rework Plan

Status: step 1 implemented (PR #136); step 2 implemented without the length
tiers and series context, which follow as step 2b (PR #138); step 3
implemented. Findings describe the state
on `origin/main` at commit `707f8ef`.

## Goal and scope

Refocus the app on what a reader needs while reading: a compact, readable
summary of each person (and of places and the story so far) up to the current
chapter, instead of a long list of single facts with source excerpts.

1. **Reliable extraction.** A single invalid model answer must no longer stop
   a whole extraction job.
2. **Rolling summaries.** After each chapter, a further AI call merges the
   previous summary with the new facts of that chapter:
   `summary(chapters 1–4) + facts(chapter 5) → summary(chapters 1–5)`.
   Summaries read roughly chronologically.
3. **Summary-first UI.** The summary is the main content; facts with source
   excerpts stay stored and can be shown on demand.
4. **Merging entities.** The reader can merge two entities that describe the
   same person or place. Later extractions and summaries respect the merge.
5. **Relationship graph** (low priority).

The same mechanism covers persons, places, and "Was bisher geschah" (story
recap).

Unchanged: spoiler protection by backend filtering, server-side positions,
evidence-based facts, private book text, German as default output language.

## Findings

### Why extractions abort

Every error inside one text block ends the whole job in `error`
(`process_extraction_job`, `except Exception`). Resuming retries the same
block, which often fails again for the same reason. Strictness that turns into
job aborts:

| Where | Condition | Effect |
|---|---|---|
| `openai_extractor.extract_with_usage` | Pydantic or normalization error after `OPENAI_MAX_ATTEMPTS` (3) answers, e.g. duplicate canonical names in one answer | `InvalidExtractionOutputError`, job aborts |
| `entity_resolution.persist_block_extraction` | Alias already belongs to another entity at this position | `ValueError`, job aborts |
| `EntityResolver.find` / `find_alias` | Name or alias matches two entities | `ValueError`, job aborts |
| `EntityResolver.require` | Fact or relationship references an unknown entity | `ValueError`, job aborts |

Most of these concern a single item (one alias, one fact), yet they discard
the whole block. `validate_chapter_references` already shows the better
pattern: it drops items it cannot verify and keeps the rest.

### Why the notes are hard to use

- Facts are stored one by one (`facts` table) and shown one by one with
  excerpt and chapter. A main character collects dozens of facts.
- There is no stored summary; the persons view, lookup, and recap list raw
  facts.
- Entity identity is the hash of type and normalized canonical name
  (`_entity_id`). When the model uses two names for one person without an
  alias, two entities remain, and there is no way to fix this.
- Entity types `object` and `concept` add volume but little value for the
  stated goal.

## Decisions (proposed, to confirm)

1. **Graceful degradation over strict aborts.** Invalid single items are
   dropped and counted; a block whose model answer stays invalid after all
   attempts is recorded as skipped, and the job continues. Only infrastructure
   errors (configuration, exhausted connection/rate-limit retries, lease loss)
   still abort a job.
2. **Summaries are built from stored facts, not from book text.** The
   summarization call receives the previous summary and the new facts of the
   chapter (text, kind, chapter). This keeps it cheap, keeps book text out of
   the call, and makes rebuilding possible without re-extraction.
   Revised by step 7: facts alone lack context, so summaries also get the
   block narrations that the extraction call writes from the block text it
   already receives; they are stored with the extraction checkpoints.
3. **One summarization call per chapter**, covering all entities with new
   facts in that chapter plus the story recap, with a structured JSON answer.
   Large chapters are split into several calls by a configurable entity limit.
4. **Summary position = end position of its chapter.** A query at position
   `p` uses the latest summary with `position <= p` and adds the raw facts of
   the current, unfinished chapter up to `p` ("Neu in diesem Kapitel"). This
   keeps the inclusive spoiler rule exact within a chapter.
5. **Merges are stored decisions**, not only data changes, so re-extraction
   and later chapters apply them again.
6. **Facts and excerpts are kept** and remain the evidence for summaries.

## Data model changes

- `entity_summaries`: `id`, `book_id`, `entity_id` (nullable; `NULL` = story
  recap), `chapter_id`, `position` (chapter end), `text`, `created_at`.
  Unique on (`entity_id`, `chapter_id`) and on (`book_id`, `chapter_id`) for
  the story recap. Only chapters in which an entity got new facts produce a
  new row; the query takes the latest one.
- `entity_merges`: `id`, `book_id`, `source_name` (normalized),
  `source_type`, `target_entity_id`, `created_at`. Applied by the resolver
  before an entity is created.
- `jobs.type` gains `summary` (rebuild summaries from stored facts after a
  merge, unmerge, or manual repair).
- `extraction_issues` (step 6): dropped items with reason, block, and
  resolution.
- Job/checkpoint bookkeeping gains skipped blocks (either a
  `skipped` flag on `extraction_checkpoints` or a separate table) so the UI
  can show and retry them.
- Backup schema: add summaries and merges; restore validates their references.

## Implementation steps

Each step is a separate branch and pull request and leaves the app usable.

### Step 1 – Tolerant extraction (highest priority)

- Regression tests first: one test per abort cause in the table above,
  asserting that the job completes and the invalid item is dropped.
- `persist_block_extraction`: replace item-level `raise ValueError` for
  ambiguous names/aliases and unknown entities with skipping the item and
  counting it.
- `extract_with_usage`: duplicate canonical names in one answer are merged
  during normalization instead of rejected.
- A block that stays invalid after all attempts is stored as a skipped
  checkpoint (no notes), the job continues, and the job reports
  `skipped_blocks`. A later "retry skipped blocks" run re-extracts only those.
  Spoiler rule: a skipped block produces no data, so later blocks only miss
  context, never leak it.
- Frontend: show "x Abschnitte übersprungen" with a retry action on the book
  card.
- Extraction prompt: short definition for each entity type (see "Entity
  types").
- Docs: architecture (extraction errors), testing.

### Step 2 – Summary storage and summarization call

- Migration for `entity_summaries`; models and backup support.
- New prompt `prompts/summary_system.txt`: write in the output language,
  chronological, compress older developments, never add knowledge beyond the
  supplied facts, length limit (configurable, e.g. `SUMMARY_MAX_WORDS`).
- `summarizer.py`: input = previous summaries + new facts of the chapter for
  each changed entity + chapter events for the story recap; output schema
  validated with Pydantic; one retry loop like extraction; on failure the
  previous summary stays valid and the chapter is marked for retry instead of
  aborting the job.
- Extraction job: after the last block of a chapter, run the summarization
  for that chapter inside the same job, with its own checkpoint.
- Tests with a fake summarizer: chain correctness, spoiler boundary
  (no fact with `position > chapter end` in the input), retry, resume.

- Length budget per entity (see "Summary length" below) is part of the input.
- Series: for an entity linked to earlier volumes, the input also contains its
  final summary of each earlier volume, marked as already known, with the
  instruction not to repeat content from it. The new summary belongs to this volume only;
  the UI shows the summaries per volume, clearly labeled.
- Re-extraction of a chapter range deletes summaries from the first affected
  chapter on and rebuilds them in the same job (later summaries depend on
  earlier ones).

Implemented as step 2 (deviations from the plan above):

- Summary bookkeeping belongs to the book (`summary_checkpoints`, one row per
  chapter), not to a job, because summaries chain across jobs and a
  re-extraction must rebuild chapters that another job extracted.
- The input for chapter `n` is every fact newer than the entity's latest
  summary before chapter `n`, so a skipped chapter is caught up by the next one
  instead of being marked for a separate retry; `retry-skipped` also repeats
  skipped summary steps.
- The answer identifies entities by server-issued references (`e0`, …) rather
  than names.

### Step 2b – Summary length and series context

- Length budget per entity from local importance (see "Summary length").
- Series: earlier volumes' final summaries as already-known context, as
  described in step 2.

### Step 3 – Summary-first API and UI

- API: persons, places, and recap responses include `summary` (latest at the
  position, with its chapter) and `current_chapter_facts` (raw facts after the
  summary up to the position). Existing fact lists stay available for the
  evidence toggle. Frontend validators updated.
- Persons view: compact list (name, aliases, first sentence of the summary);
  opening a person shows the summary, "Neu in diesem Kapitel", and a
  collapsed "Textbelege anzeigen" section with the existing facts and source
  jumps.
- Same pattern for places and for "Was bisher geschah".
- Lookup panel: summary first, evidence collapsed.
- German and English UI texts.

Implemented as step 3 (deviations from the plan above):

- Responses carry `summaries` (one per linked entry and volume, earlier volumes
  first) instead of a single `summary`, so a series shows each volume's summary
  labeled. The recap carries `story_summaries`.
- No `current_chapter_facts` field: the frontend already receives the
  position-filtered facts and shows those of the current book after its
  summary as "Neu seit der Zusammenfassung". After a skipped summary step this
  also covers the skipped chapter.
- There is no places view yet; places get the pattern in lookup results.

### Step 4 – Merge entities

- API `POST /books/{id}/entities/{target}/merge` with `source_entity_id`:
  moves facts, aliases, and relationships to the target; the source canonical
  name becomes an alias at the source's `first_position`; target
  `first_position = min(...)`; self-relationships are dropped; the decision is
  stored in `entity_merges`; affected summaries are deleted from the earliest
  chapter of either entity and a `summary` job rebuilds them from the stored
  facts (no re-extraction).
- Unmerge: the merge record keeps which facts, aliases, and relationships
  came from the source, so a merge can be undone; summaries are rebuilt
  again. The action may sit in a secondary menu.
- Resolver: before creating an entity, check `entity_merges`; known-entity
  context lists the merged name as an alias, so the model also uses the target.
- Re-extraction keeps `entity_merges` and applies them again.
- UI: "Zusammenführen" in the person/place detail with a search for the
  other entity of the same type and a confirmation that names both.
- Tests: merge, re-extraction after merge, spoiler boundary of the new alias,
  backup round trip.

### Step 5 – Relationship graph (low priority)

- Position-filtered graph endpoint (nodes = persons known at the position,
  edges = relationships with both ends known).
- Simple SVG graph in a new reader view; decide on a dependency only if a
  plain layout is not good enough.

### Step 6 – Manual repair of dropped items

Step 1 drops invalid items. This step keeps them, with the reason, and lets
the reader decide instead of losing them silently.

- Store dropped items with their reason and block (`extraction_issues`).
- Reasons and actions:
  - *Entity not known yet at this paragraph* (referenced too early): move the
    item to the first paragraph where the entity is known, or delete it.
  - *Duplicate or ambiguous name/alias*: merge the entities (step 4), keep
    them separate (stored as a decision so the item is attached to the chosen
    entity), or delete one item.
  - *Unknown entity*: create the entity at the item's paragraph, attach it to
    an existing one, or delete it.
- Positions are still computed by the server from the chosen paragraph; the
  UI never sends a free position.
- Resolving an issue triggers a summary rebuild from the affected chapter.
- UI: list of open issues per book (e.g. in the book card menu), each with
  the source excerpt and the possible actions.

### Step 7 – Chapter summaries as context (issue #139)

Status: implemented. The block narrations themselves are the context of the
chapter's summarization call (the same call writes the chapter summary), so no
separate combination call is needed; a chapter without narrations falls back to
its event facts.

Built from facts alone, summaries contain unexplained jumps ("ein Schlag" without
who or why), and there is no summary per chapter. Contextual facts and larger
extraction blocks (branch `feature/MJS/contextual-facts`) reduce this first;
this step closes the remaining gap.

- Extraction answer gains `block_summary`: a short narration of the supplied
  block, from that block only (the text is already sent for extraction).
- After the last block of a chapter, the block narrations become one chapter
  summary, stored at the chapter end position, so the inclusive spoiler rule
  holds. Block narrations are never returned on their own.
- The per-chapter summarization call receives the chapter summary as context;
  the story recap is built from chapter summaries instead of loose `event`
  facts.
- UI: summary of each completed chapter (e.g. collapsible in the recap view),
  German and English texts.
- Rebuilding after a merge still needs no re-extraction, because chapter
  summaries are stored. Backup/restore, re-extraction of a chapter range, and
  retry-skipped cover the new data.
- Tests: chain with a fake summarizer, spoiler boundary, re-extraction, backup
  round trip.

### Deferred – Summaries for existing books

A `summary` job that builds summaries for books extracted before step 2,
without re-extraction. Not needed now (no such books); the rebuild logic from
step 4 makes it a small addition if needed later.

## Acceptance criteria

- An extraction over a full book completes even when single model answers are
  invalid; skipped blocks are visible and retryable.
- For a position in chapter `n`, a person shows the summary up to chapter
  `n-1` (or `n` if the position is its last paragraph) plus the new facts of
  chapter `n` up to the position; no data after the position is returned.
- Facts and excerpts remain available behind a toggle.
- A merge survives later extraction and re-extraction; the merged name does
  not create a new entity again; a merge can be undone.
- In a series, each volume's summary is separate and labeled; earlier volumes
  are context only.

## Summary length

Length follows the importance of an entity, up to about one page
(roughly 400 words) per volume for main characters, far less for minor ones.
Importance is derived locally, without an AI call:

- **Chapter presence:** number of chapters with facts about the entity
  (already in the database).
- **Mentions:** count of the canonical name and aliases in the paragraphs up
  to the chapter end (simple text search, word boundaries).
- **Narrator:** a first-person narrator is rarely named. Extraction gets an
  optional `narrator` flag for a person, and the reader can set it manually.

These map to tiers (e.g. main / secondary / minor) with a word budget each;
thresholds are relative to the book (share of chapters) and configurable. A
manual "Hauptfigur" override is possible later.

## Entity types

All types stay. `concept` is currently not defined anywhere: the prompt only
lists the type names, so the model decides on its own. The extraction prompt
gets a short definition for each type (step 1):

- `object`: a concrete thing that matters for the story (a ring, a letter, a
  ship).
- `concept`: an in-world term the reader needs to understand: invented words,
  magic or technology systems, institutions without members, rituals,
  diseases, titles, prophecies. Not general themes such as "love" or "guilt".
