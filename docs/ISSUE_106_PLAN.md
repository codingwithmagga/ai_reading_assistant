# Issue 106: Book series

Status: implemented (steps 1 to 6). Open follow-ups are listed under "Known
gaps" below and in the issues named there.

## Goal

Books can be grouped into a series with a reading order. While reading volume N,
lookup, chapter overview, persons, events, recap, and export also show what is
known from volumes 1 to N-1. Extraction of volume N receives the entities of
the earlier volumes as context. Books without a series behave as before.

## Decisions

1. **Earlier volumes count as completely read.** Reading volume N may show
   everything extracted from volumes with a lower volume number. The saved
   reading position of an earlier volume is not used. Volumes with a higher
   number are never visible.
2. **Notes stay per book; linking happens when querying.** Entities, aliases,
   facts, and relationships keep belonging to exactly one book. Entries of
   different volumes are shown as one when they share an unambiguous name or
   alias of the same type. This needs no new extraction and no API cost, and a
   wrong link is corrected by changing the rule, not the stored data.
3. **Extraction uses earlier volumes as context.** The entities of earlier
   volumes join the known entities of a block. This is a separate step (see
   below) because it changes what is sent to the model.
4. **No manual correction in the first version.** Ambiguous names stay
   separate, as in extraction today. Manual merge and split are tracked in a
   separate issue.
5. **One series per book, unique volume numbers.** A book has at most one
   series and one whole-number volume number, unique within the series. Other
   reading orders and prequels are handled by choosing the numbers.
6. **No switch for "include earlier volumes".** Series books always include
   them. Revisit only if reading with the notes of the current volume alone
   turns out to be needed.
7. **No jump into another volume in the first version.** Added later with #108:
   "Zur Stelle im Buch" shows the passage of an earlier volume in place of the
   book being read, without changing any reading position. There is no route for
   it; the visit is state of the reader (`VolumeVisit.tsx`), which stays mounted
   and is shown again on return. Lookup during a visit has the scope of the
   visited volume, completely read.

## Spoiler rule

The visible scope of book B at reading position `p`:

- B itself: `position <= p` (inclusive, as today).
- every earlier volume of B's series: all of it.
- nothing else.

This is computed in the backend from the series and volume numbers of the
stored books, before any entity, alias, fact, relationship, or event is read.
Counts, names, and aliases of later volumes must not appear anywhere, also not
in suggestions, errors, or the export. An alias from the current book counts only
from its position, as today.

## Linking entries across volumes

Each entity has link keys: its normalized canonical name and its aliases that
are visible within the scope (see the spoiler rule), normalized with
`normalize_entity_name`. Two entities of the same type are linked when they
share a key that is unambiguous. A key is ambiguous if more than one entity of
the same book carries it. Links combine transitively, so a character known by
"Liora" in volume 1 and by her alias in volume 3 is one entry when volume 2
joins both names.

Risks of this rule, accepted for the first version: two different characters
with the same name in different volumes are merged; a character who is named
differently without a shared alias is not. A manual fix is the follow-up issue.

The merged entry shows the aliases and facts of all linked entities, each
labelled with its volume.

## Data model

- Table `series`: `id`, `name` (unique regardless of case), `created_at`.
- Table `series_volumes`: `book_id` (primary key, so a book has at most one
  series), `series_id`, `volume` (whole number from 1, unique within the
  series). Deleting a series or a book removes the entry only. It is a separate
  table because SQLite can only add columns with foreign keys to `books` by
  rebuilding it, which cascades deletes into the notes of every book.
- One Alembic migration; existing books stay without a series.
- Backup: the library backup gets the series names and, per book, its series
  name and volume. The fields are optional, so backups made before this change
  can still be restored. Restoring keeps the restore rules: books are matched by
  source hash, and a restore replaces a restored book's series assignment.

## API

- `GET /series`, `POST /series`, `PATCH /series/{id}` (rename),
  `DELETE /series/{id}` (books stay, without a series).
- `PUT /books/{id}/series` with `{series_id, volume}` and `DELETE` to leave the
  series. Errors are explicit and stable: unknown series or book, duplicate
  volume number, invalid number.
- `BookResponse` gains `series_id`, `series_name`, and `series_volume`.
- Lookup, entity list, chapter overview, recap, and export keep their paths and
  parameters. Their items gain optional `book_id`, `book_title`, and
  `series_volume`, which are set only for entries of earlier volumes (empty for
  the current book), so existing clients and books without series are unaffected.
  Chapter overview groups earlier volumes' chapters before those of the current
  book, ordered by volume number and chapter index.
- Position fields keep meaning the position within their own book.
  `position` in a response and the validation of the requested position
  concern the current book only.

## Extraction context

- `known_entities_at_position` additionally returns entities and aliases of
  earlier volumes. They count as known before the first paragraph of the book,
  so every validator and the persistence layer treat them as available at any
  position of the volume being extracted.
- The model still references them by canonical name. When a fact refers to one,
  persistence creates the entity in the current book (first position: its first
  use here) under the canonical name of the earlier volume. Linking at query time
  then merges both. Aliases of earlier volumes resolve to that canonical name.
- The shared limits (`EXTRACTION_CONTEXT_ENTITY_LIMIT`,
  `EXTRACTION_CONTEXT_MAIN_ENTITY_LIMIT`) apply to the combined list. Mentions
  in the block text rank first, then main characters by fact count over all
  visible volumes.
- Only earlier volumes are used, whatever order the volumes were extracted in.
  Extracting an earlier volume later does not change the notes of a later one;
  re-extracting it is the user's decision. The prompt rules and the rule
  "supplied text only" stay unchanged. The system prompt describes the earlier
  entities as already known names, not as text of the book.
- Changing a volume number after extraction does not rewrite stored notes.
  Names that only came from a volume that is now later could remain in the
  notes of a book. They are names, never facts; document this as a known
  limitation.

## Frontend

- Library: series are created and assigned from the book card menu (a dialog
  with the series, new or existing, and the volume number); the series name and
  volume show on the card, and books of one series are listed together.
- Reader: notes of earlier volumes are labelled with the volume (title or number);
  position labels of such entries name the volume, so a position of volume 1 is
  never mistaken for one of the current book. The source jump was not offered
  for them until #108. The Markdown and JSON export label the volume.
- Runtime validation of the new optional fields in `src/api/`, UI text in
  German and English.

## Steps

Each step is a separate branch and pull request, in this order. Steps with API
changes include the matching frontend contract (types, validation, display) and
tests on both sides.

1. **Series data and management API (backend, M).** Migration, models,
   endpoints, `BookResponse` fields, backup fields.
   *Done when:* a test migrates the database, assigns and removes volumes, rejects
   duplicates, deletes a series without deleting books, and restores a backup
   with and without series data.
2. **Series in the library (frontend, M) — done.** Dialog, card label, grouped list.
   *Done when:* all existing library actions remain and a series can be
   created, assigned, changed, and left by a user.
3. **Cross-volume lookup and persons (backend and frontend, L) — done.** The visible
   scope, linking, lookup, entity list and suggestions, with volume labels.
   *Done when:* tests at every position of a three-volume series find no fact,
   alias, relationship, or name of a later volume or later position of the
   current book, linked entries appear once, ambiguous names stay separate, and
   a book without series is unchanged.
4. **Cross-volume overview, events, recap, and export (backend and frontend,
   M) — done.** The same scope for the remaining reads.
   *Done when:* the spoiler tests of step 3 also cover these responses, the
   export names the volume, and the content views label earlier volumes.
5. **Extraction context (backend, L) — done.** Context from earlier volumes, resolution,
   limits, prompt text.
   *Done when:* tests with a fake model show that earlier entities are offered
   only from volumes with a lower number, can be referenced and are stored in the
   current book, never expose later volumes, and respect the limits.
6. **Documentation and wrap-up (S) — done.** `PROJECT_SPEC.md`, `architecture.md`,
   README, and the limitations of this plan, if not already done in the steps.

Every step updates the documentation it affects. Real model calls are not
needed for any automated test; step 5 uses the fake extractor. A manual check
with a real series is done after step 5.

## Known gaps

- `GET /books/{id}/events` (the separate events table) is not series-aware and
  not used by the UI.
- Linking is transitive, so two entities of one book can end up in one entry
  through a chain of unambiguous names in other volumes. Manual merge and split
  correct this (#107, `ISSUE_107_PLAN.md`).
- Different characters with the same name in different volumes are merged;
  one character with different names and no shared alias is not. Both can be
  corrected manually since #107.
- Changing a volume number after extraction does not rewrite stored notes. Names
  that only came from a volume that is now later can remain in the notes of a
  book (names, never facts). Extracting an earlier volume later does not change
  a later volume; re-extracting it is the user's decision.
- A series can be renamed and deleted through the API only, not in the UI.
- Names shared by several entries of the context stay ambiguous, as in
  extraction today; a block can fail validation because of that.
- A manual check with a real series (two extracted volumes) was done after step 5.

## Risks

- **Spoilers across volumes** are the central risk. The scope is computed in one
  place and every read path must use it; the tests of steps 3 and 4 run the
  same boundary checks against every endpoint.
- **Wrong links** from the name rule (see above). Mitigation: unambiguous keys
  only, and the follow-up issue for manual correction.
- **Prompt cost and quality** in step 5: more context per block. The shared
  limits keep it bounded; the evaluation work of issue 39 can measure the effect.
- **Backups**: new optional fields must not break restoring older backups or the
  checks that restore already makes.
