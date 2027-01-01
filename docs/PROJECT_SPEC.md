# Project Specification: Spoiler-Free Reading Assistant

This document is the authoritative reference for product scope, architecture,
and phased implementation.

## 1. Goal

A web app, also usable on a phone as a PWA, where users upload an EPUB. The app
generates notes from the book about characters, places, groups, and concepts.
While reading, users can look something up (for example, "Who is Marta?") and
get **only information up to their current reading position**. Spoilers are
prevented by the architecture, not merely by prompt instructions.

Typical use case: A character appears midway through a novel, after last
appearing on page 10. The reader quickly looks them up and continues reading.

## 2. Scope

### In scope (MVP)

- Upload DRM-free EPUB files.
- Split books into chapters and paragraphs with fixed positions.
- Use AI to extract entities (characters, places, groups, objects, concepts)
  and facts, each tagged with a position.
- Provide a built-in browser reader that saves the reading position.
- Provide a lookup view strictly filtered by reading position.
- Allow manual position selection (chapter/paragraph or percentage) as an
  alternative to the reader.
- Support a library containing multiple books.
- Group books into a series with a reading order: while reading volume N, the
  notes also show what is known from volumes 1 to N-1 (see section 4).
- Provide a PWA usable in the browser and installable on a phone.

### Out of scope (deliberately deferred)

- Live synchronization with external readers (Kindle, Kobo/KOReader sync).
- Access through the Kindle browser.
- Go backend (the backend is Python).
- Native app shells (iOS/Android), multi-user accounts, or paid features.
- Uploading or distributing copyrighted content to third parties (personal use
  only with the user's own copy).

### Access for self-hosted deployments

- The MVP has no user sign-in or API authorization. The Compose port mapping
  is not suitable for unprotected internet access.
- Before running on a server, restrict access to the owner. A private VPN with
  a host firewall is preferred; public HTTPS access requires at least trusted
  reverse-proxy authentication and TLS.
- Any future in-app sign-in must protect API endpoints and book data, not just
  frontend access.

## 3. Technology stack

| Area | Choice |
|---|---|
| Backend | Python 3.12+, FastAPI, Pydantic |
| Database | SQLite (SQLAlchemy 2.x, Alembic migrations); PostgreSQL may be used later |
| EPUB processing | `ebooklib`, `beautifulsoup4` (lxml) |
| AI | Claude through the Claude Code program and the owner's plan (default), or the OpenAI API through the official Python SDK; structured JSON output |
| Frontend | React + TypeScript, Vite, PWA (`vite-plugin-pwa`) |
| Reader | `epub.js` or `react-reader` |
| Tests | pytest (backend), Vitest (frontend) |
| Configuration | `.env` (provider, credentials, model name); no keys in the repository |

Monorepo structure:

```text
/backend   FastAPI app, pipeline, tests
/frontend  React app (Vite)
/docs      Roadmap, decisions, and project specification
```

## 4. Core principle: spoiler protection by architecture

1. **Every text passage has a fixed, monotonically increasing position** (see
   the position model).
2. **Extraction runs chapter by chapter in reading order.** While processing
   chapter N, the model sees only chapters 1..N and the entities known so far,
   never later chapters.
3. **Every fact has the position at which it becomes known in the book**
   (`position`, sourced from a chapter/paragraph in the text).
4. **Queries are hard-filtered in the database:** only facts with
   `position <= current_position` are returned. Summaries are generated at
   query time from these facts or are themselves versioned by position.
5. **Series:** the visible scope of a book in a series is the book itself up to
   the reading position plus every earlier volume (lower volume number)
   completely; the saved reading position of an earlier volume is not used and
   later volumes are never read. The scope is computed in the backend before
   any entity, alias, fact, relationship, or event is read, and applies to
   lookup, entity list, chapter overview, recap, and export. Extraction of
   volume N only receives names from earlier volumes, never their text.
6. As an additional safeguard, instruct the model to use only supplied text
   and not rely on prior knowledge of the book (important for well-known
   novels whose endings may be in the model's training data).

## 5. Position model

- Read documents in EPUB spine order. When EPUB 3 navigation or an EPUB 2 NCX
  table of contents resolves unambiguously to spine documents and paragraph
  anchors, use its labels and targets to set chapter titles and boundaries,
  including multiple targets in one document. Otherwise fall back to one
  chapter per readable spine document. Retain all spine text in reading order.
- Split the book into `chapters` and `paragraphs`.
- Give each paragraph a global, contiguous `position` (integer, 0..n).
  Chapter boundaries are ranges within these positions.
- Page numbers vary by edition and are not used as primary keys. Instead:
  - Reader supplies chapter + paragraph → position.
  - Manual "percentage through the book" input → position based on character
    or paragraph share.
  - Optional approximate "page X" input → position based on paragraph share
    (must be labeled approximate).
- Save reading progress per book (`reading_progress`).

## 6. Data model (SQLite)

- `books`: id, title, author, language, created_at, status
  (`uploaded|parsing|extracting|ready|error`), source_hash, kind
  (`fiction|nonfiction`, default `fiction`), subject (`programming|finance|parenting`;
  required for non-fiction, `null` for fiction; the list lives in the
  `BookSubject` enum). Both are plain added columns, so existing books are
  fiction; a CHECK keeps kind and subject consistent. See `NONFICTION_PLAN.md`.
  whole_book_lookup (default false): the notes of a non-fiction book cover the
  whole book; a CHECK keeps it false for fiction.
- `chapters`: id, book_id, index, title, start_position, end_position
- `paragraphs`: id, book_id, chapter_id, position, text (empty only for an image
  without alt text or caption), rich_text
- `book_images`: id, book_id, path (within the EPUB, unique per book), media_type,
  content; only images the text shows, deleted with their book
- `entities`: id, book_id, type
  (`person|place|group|object|concept|term|tool|work`), canonical_name,
  first_position. Each kind of book allows its own types: a novel
  `person|place|group|object|concept`; non-fiction
  `person|group|place|term|tool|work`. The CHECK holds the union; the
  allowed set per kind is `allowed_entity_types` in `extraction_schemas.py`.
- `entity_aliases`: id, entity_id, alias, first_position (aliases such as
  "the innkeeper" or "Mrs Keller" are valid only from their introduction),
  reveals_name (the alias is the proper name of an entity stored under a
  description, such as "Clara Berg" for "Tramp")
- `facts`: id, book_id, entity_id, text, position, chapter_id, source_excerpt
  (short excerpt for verification, max. approx. 200 characters), kind
  (`description|relationship|event|motivation|definition|example|claim`; a
  novel allows `description|relationship|event|motivation`, non-fiction
  `definition|description|example|claim|relationship|event`; see
  `allowed_fact_kinds`), image_position (nullable: the paragraph of the same chapter
  whose image illustrates the fact). Changing the CHECKs rebuilds `entities` and `facts`;
  the migration turns SQLite foreign keys off for the rebuild so the cascades
  do not delete the notes, and verifies `PRAGMA foreign_key_check` afterwards.
- `relationships`: id, book_id, entity_a_id, entity_b_id, label, position
- `reading_progress`: id, book_id, position, updated_at
- `jobs`: id, book_id, type, status, progress, error, created_at
  (background processing)
- `series`: id, name (unique regardless of case), created_at
- `series_volumes`: book_id (primary key, so a book belongs to at most one
  series), series_id, volume (whole number from 1, unique within the series).
  Deleting a series or a book removes the entry, never the other books. A
  separate table, because SQLite cannot add this to `books` without rebuilding
  it, which would cascade deletes into the notes.
- `entity_links`: id, kind (`merge` or `split`), entity_type, book_a_id,
  name_a, book_b_id, name_b, position, created_at. Manual corrections of linked
  entries across volumes, and merges within one book that the extraction found
  or the reader accepted as a suggestion, which alone carry the position they apply from; entities are referenced by book, type, and canonical name so
  corrections survive re-extraction and restore. A pair is stored in a fixed
  order and carries one correction; deleting a book deletes its corrections
  (see `ISSUE_107_PLAN.md`).
- `entity_merge_proposals`: id, book_id, entity_type, name_a, name_b, position,
  created_at. A merge within one book that one extraction block proposed; a
  later block confirming it creates the merge in `entity_links`. Part of the
  book in the backup.

Important indexes: `(book_id, position)` on `facts`, `paragraphs`, and
`relationships`; `(book_id, canonical_name)` on `entities`; full-text search
(FTS5) on aliases and facts.

## 7. Processing pipeline

1. **Upload and parsing:** Unpack EPUB, read the spine, and locally inspect
   EPUB 3 navigation or EPUB 2 NCX data to refine chapter titles and boundaries
   when all targets resolve unambiguously. Missing, invalid, or ambiguous
   navigation falls back to spine-based chapters and is recorded in backend
   diagnostics. Clean HTML into text and store all spine paragraphs with
   contiguous positions. This parsing step makes no AI calls. Reject malformed
   or DRM-protected files with a clear message.
2. **Chapter-by-chapter extraction (sequential):**
   - Model input: chapter text (split into ordered blocks if needed) plus a
     compact list of previously known entities and aliases, for non-fiction also
     with the definitions this book gave them so far, so that no term is defined
     twice. For a book in a series this list also contains the entities and aliases of every earlier volume
     (lower volume number; never later ones), linked across volumes like the
     lookup; the shared limits apply to the combined list. The model still
     references them by canonical name, and persistence creates such an
     entity in the current book at its first use there. Earlier volumes are
     names only, never text. A block that does not start its chapter is sent with
     the chapter's last few paragraphs before it, for understanding only: every
     fact still needs evidence in the block itself, and text after the block is
     never sent.
   - Validated JSON output (Pydantic schema): new entities, aliases, facts
     (with paragraph reference and short source excerpt), and relationships.
     An entity type or fact kind that the book's kind does not allow fails
     validation like an unknown value (the output schema offers only the
     allowed values), and persistence refuses it with an explicit error.
     A relationship is a lasting bond (kinship, romance, friendship, enmity,
     teacher/student, employer, membership) with a label of at most three
     words; actions and events between entities are facts, not relationships.
     The block must name both entities by a name known at that point; the
     relationship is shown from the last paragraph naming either of them. The
     same bond (same entities, direction, and label) stated again later is
     stored only once, where it first appears.
   - Entity resolution: match new names against existing entities and aliases
     only by exact normalized canonical names or documented aliases. Shared
     individual words are not sufficient for a match. Ambiguous exact names and
     entity-type conflicts must remain unresolved instead of guessing.
   - Calculate fact positions server-side from paragraph references; never
     accept positions invented by the model. Reject invalid references.
   - Before persistence, validate that entities and aliases are available by
     each fact, alias, and relationship's paragraph. Retry invalid model
     output with reference-specific feedback, and skip the block after the
     configured attempts (see below). The persistence layer independently enforces the same boundary.
3. **Progress and resumption:** Save job status per chapter so interrupted
   runs can resume. Users can select an inclusive start and end section to
   exclude front or back matter from extraction without changing reader text.
   A completed partial run remains parsed and can be extended from its saved
   checkpoints. Changing the start or narrowing the end creates a new job;
   existing notes and checkpoints remain, and earlier known entities can still
   be used as context. Show
   safe, localized extraction error categories and a job reference. Diagnostic
   logs must not include book text, model output, exception messages, or keys.
   A crashed or restarted worker is detected through a stale lease, or on
   backend startup through a lease held by a worker of an earlier process, and
   its job is requeued from the last completed checkpoint without waiting for
   the lease to expire. Live leases of running workers remain protected against
   concurrent workers, and the UI offers an explicit resume action once a
   running lease is expired.
   Invalid single items (ambiguous or unknown entity or alias references) are
   dropped and counted; duplicate entity names within one answer are merged. A
   text block whose answer stays invalid after all attempts is skipped (no notes
   for it) and the job continues; the job reports `skipped_blocks` and
   `dropped_items`, and the book card offers retrying only the skipped blocks.
   Each checkpoint also records, without book text, how many items of each kind
   the model returned, how many were kept, and how many were dropped for which
   reason (missing or ambiguous evidence, unknown or ambiguous entity, alias
   conflict, duplicate); items whose evidence is in no paragraph are further
   counted by how close the evidence came (found once typography is unified,
   shortened with an ellipsis, a near match, or not in the text); a
   command-line report sums them per book.
   After the last block of each chapter, the job merges each entity's previous
   summary with its new facts into a new summary stored at the chapter's end
   position; a glossary entry of a non-fiction book is written afresh from all
   facts up to there instead. Each extraction answer also narrates its block (`block_summary`,
   from that block's text only); the summarization call gets these narrations as
   chapter context, merges them into the story recap, and writes one chapter
   summary per chapter. It gets only stored facts, block narrations, and previous
   summaries, never book text directly or anything after the chapter end; every
   summary must be understandable on its own. A summary answer that stays invalid is skipped (reported as
   `skipped_summaries`, retryable with the skipped blocks) and the next chapter
   catches up on its facts.
4. **Quality checks:** Schema validation, retry invalid JSON, and track token
   costs per book.

Extraction prompt rules (in summary): use only the supplied text; do not
speculate about later events; avoid value judgments; keep facts concise and
evidence-based. Output language is configurable (default: German).

For extraction, paragraph references are model input and must be resolved and
validated server-side against the supplied block text. Repeated names or
mentions do not prove that a later fact was already known. Missing or ambiguous
evidence is omitted; existing stored data is not silently re-positioned or
reclassified as verified. Resumable checkpoints and backups remain subject to
block-setting compatibility checks. A book's checkpoints always belong to its
current kind: the kind changes only for a book without notes, checkpoints, and
active job, or together with a whole-book re-extraction that discards them, and
a backup restores kind and checkpoints together, so no checkpoint is checked
against a kind.

The extraction system prompt is composed per book: a shared core (evidence,
untrusted text, known entities, names, aliases, self-contained facts) whose
slots are filled by the section of the book's kind (`fiction` or `nonfiction`),
followed for non-fiction by the section of its subject. The instruction of the
second pass is worded per kind in the same way. The composed novel prompts of
both passes are guarded by tests against frozen copies, so novel extraction
stays unchanged. For non-fiction, a term is recorded where the book introduces
or explains it, not where it only uses it; advice without a named concept is a
claim about the term it serves, and something shown only to illustrate a term is
an example of that term, not an entry of its own; a principle, rule, or warning
sign the book gives a name is an entry. The authors, their companies and other
books, what the book says about itself, and people named only as a source get no
entry, and introductions and conclusions add only what is not yet noted. Names are written as in running text,
and a term explained by means of another gets a relationship to it. Its first
fact is its definition in the book's sense; claims and recommendations are
reported as the author's: by last name when the book's metadata names one person,
so that every block names them alike, and as the authors' when it names several
(`book_author`, sent only for non-fiction, also to the summaries); and `block_summary` states what the passage explains.
The section of `finance` asks for numbers exactly as the book gives them, with
the period and basis they refer to, for formulas only as the book states them,
and for recommendations and forecasts as those of the author or the cited
source, without any advice of its own. The section of `parenting` asks for the
age or stage of development a statement applies to, for methods with their steps
in the book's order, for findings of a study kept apart from the author's own
experience and single cases kept recognizable as such, and for no entries of children who only serve as examples; it adds no
advice, warning, or diagnosis either.
All subjects, `programming`, `finance`, and `parenting`, have a section. For a
subject added without one, extraction work for its books is refused: `POST
/books/{id}/extraction-jobs`, `/re-extraction` (also with a new `kind` and
`subject`, before anything is discarded), `.../resume`, and `.../retry-skipped`
answer HTTP 409 `book_kind_not_supported`, and a worker that meets such a book
(for example from a restored backup) ends the job in `error` with the code
`UnsupportedBookKindError`.

The summary system prompt is composed the same way (`fiction`, `nonfiction`),
and the composed novel prompt and input are guarded by frozen copies too.
Summaries of non-fiction books use the same storage and calls with other
content: the summary of a term or tool is a glossary entry whose first sentence
is its definition in the book's sense, followed by its two or three main points,
a typical example, and related terms, in at most 150 words, with a translation
of a foreign-language name in parentheses; the story recap is the overview
"covered so far" (topics and line of argument); and the chapter summary comes
with up to five key takeaways, stored as a list in
`chapter_summaries.key_points`. Novels have no key takeaways (`NULL`).

## 7a. Query API

- `GET /books/{id}/lookup?q=Marta&position=1234`: finds an entity by
  normalized exact name or alias (only aliases with
  `first_position <= position`) and returns matches ordered by
  `first_position`, canonical name, then ID. Matches include aliases
  introduced up to the position, facts with `position <= position` (type,
  position, chapter ID/index/title, and source excerpt), and relationships
  with `position <= position`. A relationship is included only if both
  entities are also known by that position. Facts and relationships are sorted
  deterministically by position and then type/label and ID; fuzzy search is
  not supported.
- An entry stored under a description is shown under its proper name from the
  position that reveals it: `canonical_name` in every response is the first
  alias with `reveals_name` and `first_position <= position`, else the stored
  name. The earlier name is then listed among the aliases, and both names find
  the entry. Before the reveal, no response contains the later name.
- Series: for a book in a series, `lookup` and `entities` also cover every
  earlier volume (lower volume number) completely, whatever the saved reading
  position of that volume; volumes with a higher number are never read.
  `position` and its validation concern the current book only. Entities of
  the same type that share an unambiguous normalized name or alias are shown
  as one entry (a key is ambiguous if more than one entity of the same book
  carries it; links combine transitively). Manual corrections (`entity_links`)
  apply first when both entities are visible: a merge joins two entities, a
  split keeps two entities out of one entry, also against chains of other
  links; corrections naming an invisible entity are ignored. A merge the
  extraction found within the current book applies only from its position on. Entity list items
  and lookup matches list every linked entity in `members`, with its volume
  label. The entry belongs to its earliest
  volume; its aliases, facts, and relationships are listed volume by volume.
  Aliases, entity summaries, facts, and relationships gain optional
  `book_id`, `book_title`, and `series_volume`, set only for earlier volumes
  (`null` for the current book and for books without a series); positions of
  such entries are positions within that volume. Chapter overview, recap, and
  export use the same scope and linking: the overview lists the chapters of
  earlier volumes first (by volume and chapter index), labelled with the
  volume; facts and relationships name the linked entry; recap events and
  persons and the export (entities, aliases, facts, relationships, events)
  carry the labels. The separate `GET /books/{id}/events` list is not part of
  this and covers the current book only.
- `GET /books/{id}/entities?position=1234&type=person`: returns entities with
  `first_position <= position`; optional types are `person`, `place`, `group`,
  `object`, `concept`, `term`, `tool`, and `work`. Aliases are also included only up to their
  `first_position`. Ordering: first position, canonical name, ID; aliases:
  first position, name, ID.
- Minor entries (issue #166): `entities` items and export entities carry `minor`.
  It is true for a place or object with at most one fact and no relationship at
  the requested position, counted over all linked entries. Entries of other types
  are never minor. Only visible notes count, so an entry moves up when the reader
  reaches its second fact. The search suggestions and the Markdown export list
  minor entries last under "More entries"; lookup, the chapter overview, and the
  JSON export treat them like all others, and nothing is deleted.
- Summaries: `entities` items, `lookup` matches, and `recap` characters carry
  `summaries`, the latest summary with `position <= position` of each linked
  entry (text, position, chapter ID/index/title, volume labels; earlier
  volumes first, each with its final summary). `recap` carries
  `story_summaries` the same way for the story recap, and `chapter_summaries`,
  the summary of each completed chapter of the current book. A chapter's summary sits
  at the chapter's last paragraph, so inside a chapter the previous chapter's
  summary is returned. The model that writes summaries receives only already
  stored facts, block narrations, and previous summaries; it can be configured separately
  (`CLAUDE_SUMMARY_MODEL` or `OPENAI_SUMMARY_MODEL`, falling back to the extraction model).
- UI: persons, lookup results, and "What has happened so far" show the
  summaries first, then the notes of the current book after its summary ("New
  since the summary"), and keep all facts or events with source excerpts in a
  collapsed "Show text evidence" block. Without notes after the summary, a novel says
  so and non-fiction leaves the section out. Entries without a summary keep the
  plain fact list. A collapsed person shows the first sentence of its
  summary. "What has happened so far" also lists the chapter summaries as
  collapsible blocks, the latest one open.
- Chapter overview (issue #150): each chapter carries `summary`, its chapter
  summary with `position <= position` (otherwise `null`), filtered in the
  backend like the recap; earlier volumes count as completely read and show
  theirs too. Each chapter also carries `key_points`, the key takeaways stored with
  that summary and filtered with it (an empty list for novels and whenever
  `summary` is `null`). A chapter with a summary shows it first and keeps its facts and
  relationships, with source excerpts, in a collapsed "Show all entries (N)"
  block. Chapters without a summary (not yet summarized, skipped, or an older
  extraction) list their entries directly.
- Also provide "What has happened so far" as a chronological list of supported
  `event` facts up to the position, each with chapter and source excerpt, plus
  a spoiler-filtered list of characters seen so far. The MVP uses no
  additional model and sends no extra book text to the provider. Events are ordered
  by position, entity name, and ID; the character list follows entity-list
  ordering.
- Provide a chapter overview grouped by chapter. It contains only extracted
  facts whose positions and entities are known at the requested reading
  position. Chapters without facts are omitted unless they have a visible
  chapter summary. Relationships are included only
  when both endpoints are known and are assigned to the chapter containing
  their relationship position. Source excerpts and positions remain available
  for jumping back to the evidence. The overview reuses the stored chapter
  summaries and sends no extra book text to the provider.
- `GET /books/{id}/export?position=1234`: returns book metadata and the
  position-filtered entities, aliases, facts, relationships, recap events, and
  summaries (`story_summaries`, `chapters` with `summary` and `key_points`, and
  `summaries` per entity) for JSON/Markdown downloads. A chapter and its summary
  appear only once the chapter's last paragraph is read. The position is inclusive. Do not include
  chapter or paragraph text, future-derived counts, or data whose introduction
  position exceeds the requested position. Relationships require both
  endpoints to be known. Invalid positions and unknown books use the standard
  `invalid_reading_position` and `book_not_found` error details.
- Position is inclusive and must fall within the book's stored paragraph
  positions. An out-of-range position or a book with no readable paragraphs
  returns HTTP 422 with `invalid_reading_position`; an unknown book returns
  HTTP 404 with `book_not_found`. An empty lookup query returns HTTP 422 with
  `empty_lookup_query`. No matches or empty extraction return successful
  responses with empty lists. Missing or syntactically invalid query
  parameters return FastAPI's HTTP 422 validation response.

## 8. API overview (FastAPI)

- `POST /books` (EPUB upload) → parses the EPUB and stores chapters and
  paragraphs. Identical uploads reuse the existing record. The optional
  multipart `retry_failed=true` retries only an empty failed-parsing record,
  retaining its book ID; successfully parsed books and extraction data are
  never replaced by this option. The optional multipart fields `kind`
  (`fiction|nonfiction`, default `fiction`) and `subject` set the book kind;
  non-fiction requires a subject and fiction must not have one (HTTP 422
  `invalid_book_kind`). An upload that reuses an existing record never changes
  its kind or subject.
- `GET /books`, `GET /books/{id}`, `DELETE /books/{id}`. Books report
  `series_id`, `series_name`, and `series_volume` (all `null` without a series),
  and `kind`, `subject`, `whole_book_lookup`, and `source_hash` (SHA-256 of the
  uploaded EPUB file, so a client can recognize its own copy).
- `PATCH /books/{id} {kind, subject}` changes kind and subject. Errors:
  `book_not_found` (HTTP 404), `invalid_book_kind` (HTTP 422),
  `extraction_job_active` while an extraction job is pending, running, or paused,
  `book_has_notes` once the book has entities, facts, or extraction checkpoints
  (the kind of such a book changes only through re-extraction), and
  `series_kind_mismatch` if another volume of its series has the other kind
  (all HTTP 409).
- `PUT /books/{id}/whole-book-lookup {enabled}` stores whether the notes of a
  non-fiction book cover the whole book (off by default). The reader then sends
  the book's last position as `position` with its notes requests. Turning it on
  for a novel is refused with `whole_book_lookup_not_allowed` (HTTP 409), and
  changing a book to a novel turns it off. Backups keep it; older backups restore
  it as off. The query endpoints themselves accept any valid position, because a
  manual position for reading outside the app is a deliberate choice.
- `GET /series`, `POST /series {name}`, `PATCH /series/{id} {name}`,
  `DELETE /series/{id}` (its books stay). `PUT /books/{id}/series
  {series_id, volume}` places or moves a book; `DELETE /books/{id}/series`
  removes it from its series. A series never mixes kinds: adding a book of
  another kind than the series' volumes is refused with `series_kind_mismatch`.
  Errors: `series_not_found`, `book_not_found`
  (HTTP 404), `series_name_taken`, `series_volume_taken`, and
  `series_kind_mismatch` (HTTP 409); a volume
  below 1 is a validation error (HTTP 422). How series change the notes
  responses is described under lookup above and in `ISSUE_106_PLAN.md`.
- `GET /books/{id}/entity-links?position=` lists the manual corrections whose
  two entities are visible at the position. `POST /books/{id}/entity-links
  {kind, entity_id, other_entity_id?, position}` merges the entries of two
  entities (`merge`; entries that share a book only if the merge is suggested,
  and then from `position` on), keeps two entries apart (`split` with
  `other_entity_id`), or detaches an entity from its entry (`split` without it,
  stored as one split per other member); it returns the stored corrections. A merge deletes splits between the two
  entries. `DELETE /books/{id}/entity-links/{link_id}?position=` undoes a
  visible correction. Errors: `entity_link_entity_not_found` and
  `entity_link_not_found` (HTTP 404, also for entities or corrections of later
  volumes or positions), `entity_link_type_mismatch`, `entity_link_same_entry`,
  `entity_link_same_book`, `entity_link_not_linked` (HTTP 409), and
  `invalid_entity_link` (HTTP 422).
- `GET /books/{id}/entity-merge-suggestions?position=` lists pairs of entries
  (`entity_a`, `entity_b`) that may be the same, judged only by names and merge
  proposals visible at the position; pairs already merged or kept apart are left
  out. Nothing is merged until the reader accepts. The person list shows them, and
  the lookup shows those of the found entry (issue #214).
- `GET /books/{id}/jobs` (processing progress)
- `GET /books/{id}/extraction-coverage` (every chapter in reading order with
  `chapter_index`, `chapter_title`, `paragraph_count`, and
  `extracted_paragraph_count` over all extraction jobs; paragraphs of skipped
  blocks count as not extracted)
- `POST /books/{id}/extraction-jobs` (start or resume AI extraction; optional
  `min_chapter_index` defaults to 0, and `max_chapter_index` bounds work
  through that chapter, inclusive; omit or pass `null` for no end limit). A range
  with a chapter that another job has extracted completely is refused with
  HTTP 409 `chapters_already_extracted`, because its notes would be stored
  twice; continuing a job skips the chapters it extracted itself
- `POST /books/{id}/re-extraction` (discard the notes, extraction jobs, and
  checkpoints of a chapter range, then start a new extraction for it; same
  optional range fields; the range grows to cover every overlapping job, and the
  returned job shows the actual range; book text and reading position are kept;
  HTTP 409 while a job is pending or running). The optional `kind` and
  `subject` give the book a new kind in the same transaction as the discard;
  they follow the rules of `PATCH /books/{id}`, are only accepted for the whole
  book (`min_chapter_index` 0, no `max_chapter_index`; otherwise HTTP 422
  `kind_change_needs_whole_book`), and a `subject` needs a `kind`.
- `POST /books/{id}/extraction-jobs/{job_id}/pause`, `.../resume`, and
  `.../cancel {keep_notes}`: a queued job is paused or cancelled at once; a
  running one records a stop request that its worker honors before the next
  block (`stop_request` in the job), so checkpoints stay consistent and the
  lease is released. A paused job stays `pending` with `paused: true`, is
  skipped by the queue, survives a restart as paused, and counts as active
  (backup, restore, and re-extraction refuse it). Cancelling with
  `keep_notes: false` discards the notes of the chapters the job processed like
  a re-extraction; with `true` the job ends in `error` with the code
  `ExtractionCancelled` and continues from its checkpoints when started again.
  Errors: `job_not_found` (404), `extraction_job_not_pausable`,
  `extraction_job_not_paused`, `extraction_job_not_cancellable`,
  `extraction_job_cancelling` (409).
- `POST /books/{id}/extraction-jobs/{job_id}/retry-skipped` (HTTP 202: queue a
  completed job to re-extract only its skipped blocks and long blocks without
  facts, and repeat skipped summary steps; the job response includes
  `skipped_blocks`, `blocks_without_facts`, `dropped_items`, and `skipped_summaries`, the last counted for the whole book). Errors:
  `job_not_found`
  (404), `extraction_job_not_retryable`, `extraction_job_no_skipped_blocks`,
  `extraction_job_active` (409).
- `POST /books/{id}/extraction-jobs/{job_id}/rewrite-summaries` (HTTP 202: discard all
  summaries of the book and queue a completed job to write them again from the stored
  notes, without extracting any text). Errors: `job_not_found` (404),
  `extraction_job_not_finished`, `extraction_job_active` (409).
- `GET /books/{id}/chapters`
- `GET /books/{id}/content/{chapter_id}` (chapter metadata and ordered
  paragraphs; paragraphs include plain text plus bounded safe rich-text
  segments for approved inline formatting, never executable HTML; code
  is recognized by its tags or a monospace font in the book's stylesheet, and
  code listings keep their line breaks and indentation, and the segments of a
  table name their row and column; an image names its `image_id` and, if known,
  its `width` and `height`)
- `GET /books/{id}/images/{image_id}` (the bytes of an image of this book with its
  stored media type). Errors: `book_not_found`, `image_not_found` (404).
- `GET /books/{id}/progress` (saved position or `null`)
- `PUT /books/{id}/progress` (persist a position belonging to a stored
  paragraph)
- `GET /books/{id}/entities?position=` (filtered list, optional type filter)
- `GET /books/{id}/lookup?q=&position=`
- `GET /books/{id}/recap?position=` (chronological event facts, story and
  chapter summaries, and characters seen so far, strictly filtered by position)
- `GET /books/{id}/export?position=` (spoiler-filtered notes export; no
  chapter/paragraph text)
- The facts of lookup, chapter overview, and export carry an `image` (its `position` and
  the rich-text `segments` of the images and their caption) only if the image's own
  position is within the limit, otherwise null; the fact itself may be visible earlier.
  A numbered caption in the paragraph below the image is included once that paragraph is
  within the limit.
  An entry's summary lists its `images` and marks their places with `[[Bild:<position>]]`;
  markers of other images never leave the server.
- `GET /backup` downloads a version-1 JSON library backup; `POST /backup`
  restores a multipart `file` and returns `{"restored": <book count>}`. Backup
  is unfiltered and may contain spoilers. It includes notes, evidence excerpts,
  reading progress, series and volumes, manual entry corrections whose two
  books are in the backup (`entity_links`, books named by source hash),
  summaries with their summary
  checkpoints, and extraction jobs/checkpoints, but not EPUB files or
  stored paragraph text. Empty failed-parsing records are omitted. A book that
  cannot be restored safely (`backup_unrestorable_book`,
  `backup_layout_mismatch`, `backup_checkpoint_incompatible`,
  `backup_notes_mismatch`, `backup_progress_invalid`, `backup_job_inconsistent`)
  is skipped, logged by id and category only, and reported in the response
  header `X-Backup-Skipped-Books` (ASCII JSON with `count` and up to 20
  `{book_id, book_title, code}` entries); the file format is unchanged. If no
  book can be backed up, or the library data is inconsistent beyond a single
  book, the request fails (HTTP 409 with the error of the first book, or
  `backup_inconsistent_data`). Keep it private and restore only trusted
  backups.
- `GET /backup/automatic` returns the state of the automatic backups: `enabled`,
  `interval_hours`, `keep`, `last_success_at`, `last_error`
  (`directory_missing`, `not_writable`, `no_space`, `database_damaged`,
  `unsupported_database`, `failed`, or null), and `last_error_at`. These backups
  are snapshots of the whole database including book text, written to a folder
  the owner configures; they are not blocked by active jobs, and the API neither
  serves nor restores them. A missing folder is an error and is never created by
  the app. An empty library is not backed up.
- Restore requires each backed-up EPUB to have been uploaded already, with
  the same SHA-256 and chapter/paragraph position layout. Restore atomically
  replaces the metadata, progress, notes, and jobs of matching books; books not
  in the backup are untouched. The client must confirm replacement before
  submitting. Invalid data/version is rejected with HTTP 422, missing or
  mismatched books and active jobs with HTTP 409, and oversized backups with
  HTTP 413. No partial restore is performed. Restore also replaces the series
  assignment of the restored books (series are created by name or reused; a
  backup made before series existed leaves the books without one), the kind and
  subject of the books (a backup made before they existed restores fiction; an
  invalid combination, or a series with mixed kinds, is rejected with HTTP 422),
  and the
  manual entry corrections that involve a restored book. A volume
  number that a book outside the backup already holds is refused with
  `backup_series_conflict` (HTTP 409). A restored book whose kind differs from a volume of the existing series
  that is not in the backup is refused with `backup_series_kind_mismatch` (HTTP 409).
- A parser update can change the chapter layout of a newly uploaded copy of an
  EPUB. Existing books are reused by source hash and are not automatically
  reparsed, so their saved positions and extraction checkpoints are not
  silently remapped. Restoring a backup against a freshly parsed copy with a
  different layout is rejected with `backup_layout_mismatch`; a migration
  would need to explicitly preserve or remap positions and checkpoints.
- Download and upload share a JSON size limit of `EPUB_MAX_UPLOAD_MB` minus
  64 KiB, reserving room for normal multipart framing under the proxy's
  request limit. Oversized multipart headers may still exceed the proxy limit.
- Restore rejects (`invalid_backup`) an entity type, merge proposal type, or
  fact kind that its book's kind does not allow.
- Export validates persisted data for safe restoration. Export and restore reject
  resumable checkpoints incompatible with current extraction block settings;
  completed jobs remain portable across such setting changes. Inconsistent
  stored data or incompatible checkpoints return HTTP 409 on export.
- Backup errors caused by one book name it: the error detail has `code`,
  `message`, `book_id`, and `book_title`, and never contains book text, model
  output, or evidence excerpts. The stable categories are
  `backup_unrestorable_book` (no fully processed text),
  `backup_layout_mismatch`, `backup_checkpoint_incompatible`,
  `backup_notes_mismatch` (notes do not match the text),
  `backup_progress_invalid` (reading position outside the text), and
  `backup_job_inconsistent`. The first three are HTTP 409 on export and
  restore; the other three are 409 on export and 422 on restore. The UI shows a
  message per category with the book title and a next step.
- Error details for book/position/search errors contain `code` and `message`;
  parameter errors use FastAPI's validation format.
- OpenAPI schemas and interactive API documentation are generated
  automatically.

## 9. Frontend

Views:

1. **Library:** books and processing status, with upload and note extraction in
   dialogs. Books of a series are listed together in volume order under the
   series name, others under "Ohne Reihe"; the card menu assigns a book to a
   new or existing series with a volume number or removes it from its series. The upload dialog asks whether the book is a
   novel (default) or non-fiction; non-fiction needs a subject (no preselected
   value), and switching back to novel clears it. The card shows the kind (and
   subject) as a label, and its menu changes both. The change is tried with
   `PATCH /books/{id}`; if the book has notes (`book_has_notes`), the dialog
   asks for confirmation and re-extracts the whole book with the new kind. The
   action is disabled while an extraction job is pending or running. The card also
   shows how many chapters are extracted completely or partly, as a bar with one
   segment per chapter, and lists the state of each chapter on request. A settings
   page holds language, theme, and backup. The address `/?book=<id>` opens that book
   directly in the reader; an unknown book leads to the library with a message, and
   returning to the library removes the parameter.
2. **Reader:** render stored chapter paragraphs with safe plain-text fallback
   and approved inline formatting, show images in the width of the text with their
   caption and in their own size after a tap, navigate chapters (including previous and
   next below the text), track the current paragraph while the page scrolls,
   and persist/restore reading progress. The current paragraph is the topmost
   one visible below the sticky header. A sticky header offers the
   way back, chapter selection, the view tabs (at the bottom edge on phones),
   the notes position, the reading settings, and the notes export. Font size,
   line spacing, text width, font, and reading background of the book text are
   adjustable and stored in the browser; changing them keeps the reading
   position.
3. **Notes panel** (opened from the reader header: a sidebar from 1100px width
   that the browser remembers, a drawer below that, and a bottom sheet on
   phones): one search field that suggests
   the names and aliases of characters, places, and other entries seen so far,
   and a detail view with facts, relationships, and chapter references. The images its
   visible facts point to are listed under "Abbildungen", as in the glossary and persons views.
   Notes of earlier volumes are labelled with the volume ("Band 1 (Titel)",
   also in position labels, which are positions within that volume). The Markdown
   export labels the volume as well.
   Selected reader text can be looked up directly with an action that appears for
   the selection, at the position of its paragraph; during a source visit never later than the notes position. The
   panel mirrors the current reading position by default and falls back to a
   manual chapter/percentage selection if the user is reading outside the app.
4. **Discovered-persons view:** an overall reader view of persons introduced
   up to the active notes position, with known names, position-bounded facts,
   and relationships between persons. Known names here, in lookup results, and
   in the Markdown export leave out aliases that only add a form of address
   (Mr, Mrs, Ms, Miss, Herr, Frau, Fräulein) or an initial to words of the
   name, such as "Mr H. Potter" for "Harry Potter"; titles such as
   "Professor" stay. Search suggestions, lookup, and the JSON export keep
   every alias. Like the chapter overview and the events
   view, it names the notes position and consists of collapsible blocks: the
   other two group by chapter in reading order and open the newest chapter,
   persons and relationships start closed. Facts and events offer their source
   excerpt and a jump to the passage; relationships offer the jump. Source
   jumps switch back to the reader.
   A source jump from any view, including lookup results, changes neither the
   saved reading position nor the notes position, even while scrolling. The
   reader offers to return to the reading position or to continue reading at the
   visible passage. Selecting a chapter still moves the reading position there.
   A source jump from a note of an **earlier volume** shows the passage in that
   volume in place of the book being read. No reading position of any book and
   no notes position changes, also when another chapter is selected there.
   Lookup then asks the visited volume, which counts as completely read, so it
   shows nothing of the book being read or of any other later volume; selected
   text is looked up at its own position. The way back leads to the reading
   position in the book being read; continuing to read in the visited volume is
   not offered.
   **Non-fiction** shows other views: the chapter overview starts with "Covered so
   far" and lists each chapter's key takeaways below its summary; the
   **glossary** lists terms and tools alphabetically with the first sentence of
   their summary (or their first definition while there is no summary) and
   expands to the full entry with its relationships; the persons view becomes
   "People & organizations" and also lists groups. The events view and the events
   section of the Markdown export appear only for subjects that use events (none
   yet). Labels follow the kind of book, also in the Markdown export: a `group`
   is an "organization" in non-fiction. The notes panel of a non-fiction book has
   the switch "Look up the whole book", stored per book; while it is on, all notes
   views, lookup, and the export use the last position, the position chip says
   so, and returning to the reader position or choosing a manual one turns it off.
5. **Position-selection fallback:** chapter/percentage selector for reading
   outside the app. It opens from the position chip in the reader header; a
   manual position stays marked there, with a way back to the reader position,
   in every view.

Requirements: responsive (mobile-first), PWA manifest, service worker for the
app shell, and dark mode. The UI defaults to German and offers a language
selector; English is supported initially, with translations structured so
additional languages can be added. All new user-facing copy is translated into
German and English, and later languages can be added without changing the
data model.

AI-generated notes default to German. Set `APP_OUTPUT_LANGUAGE` (for example,
to `en`) to request another output language independently of the UI language.
A passage whose facts mostly come back in another language is requested once
more.

## 10. Roadmap

### Phase 0: Setup

- Monorepo, tooling (ruff, optional mypy, pytest, ESLint, Vitest), `.env.example`,
  README.
- Acceptance: backend and frontend start locally, health endpoint is
  reachable, CI runs tests.

### Phase 1: EPUB parsing and database

- Upload endpoint, parse into chapters/paragraphs, assign positions, add
  migrations.
- Acceptance: a public-domain test EPUB is split correctly; positions are
  contiguous and monotonic; chapter order is correct.

### Phase 2: Extraction pipeline

- Prompting, JSON schema, chapter-by-chapter processing, entity resolution,
  job progress, token-cost tracking.
- Acceptance: a test book produces entities and facts at valid positions;
  interruption and resumption work; character-duplicate rate is acceptable
  (manual spot-check).

### Phase 3: Spoiler-filtered query API

- Lookup, entity list, recap, alias search.
- Acceptance (automated test): at every test position, no response contains a
  fact whose `position` is later than the query position; aliases are not
  found before introduction. For a three-volume series with an additional
  later volume, the same check runs against lookup, entity list, chapter
  overview, recap, and export at every position of the last read volume: no
  fact, alias, relationship, or name of a later volume or later position
  appears, linked entries appear once, and ambiguous names stay separate.

### Phase 4: Frontend foundation

- Library, upload with status, reader with position persistence.
- Acceptance: upload and read a book; position is retained after reload.

### Phase 5: Notes panel

- Search, detail view, look up selected words, manual position selection.
- Acceptance: reader lookup shows only information known at the current
  position; moving forward and backward changes results accordingly.

### Phase 6: PWA and polish

- Installable app, offline shell, error states, loading indicators, dark mode,
  data export (JSON/Markdown notes up to position X).
- The service worker may cache only static application-shell assets. It must
  not cache API responses, book text, notes, uploads, or other user data.
  Library and reader data still require a connection to the backend.
- Theme behavior follows the operating-system preference until the user
  selects a light or dark theme; an explicit choice is persisted.
- JSON and Markdown exports use an explicitly displayed inclusive reading
  position. The reader exports up to the active notes position; the book card
  menu in the library exports Markdown up to the saved reading position (the
  first paragraph if there is none), or up to the last position while
  whole-book lookup is on, and names that extent afterwards. The backend filters
  exported data, and exporting must not change
  saved reader progress or include chapter/paragraph text. Images the exported
  notes point to, with their captions, are the exception: the Markdown export then
  is a ZIP file with the Markdown file and exactly these images. If one of them
  cannot be loaded, the export fails with an error instead of leaving it out.
- Acceptance: the production build emits the installable app shell and
  referenced icons; automated tests cover offline messaging, theme
  persistence, recoverable error states, and export spoiler boundaries.
  Installability and responsive behavior must also be manually verified in a
  supported mobile browser over HTTPS (or localhost).

### Phase 7: Quality and evaluation

- Small evaluation set: 1–2 books with manually maintained reference notes;
  measure spoiler protection (required: zero violations), character coverage,
  and error rate. A synthetic reference book with target notes ships with the
  backend; `python -m app.extraction_evaluation` reports these measures, also
  for a personally owned book with a private target file.
- Documentation: setup, cost per book, known limitations.

## 11. Risks and mitigations

- **Model knowledge of well-known novels:** may introduce spoilers into facts.
  Mitigation: strict prompt, required source excerpts, spot-check well-known
  books, and omit uncertain facts.
- **External AI service:** approved chapter/text blocks are sent to the
  selected provider (Anthropic or OpenAI) for extraction. OpenAI requests set
  `store=False`, Claude requests keep no session on disk; this does not guarantee zero data retention or no other
  provider-side processing. Review the provider's current retention and
  data-handling terms. Do not put EPUBs or secrets in the repository; keep the
  credentials exclusively in `.env`.
- **Character confusion and duplicates:** alias management and resolution;
  across volumes of a series, entries of every type can be merged and split
  manually in the person view and the lookup results (issue #107); within a
  book the reader merges suggested pairs (issue #214).
- **Cost:** long books require many tokens. Mitigation: chapter-by-chapter
  processing, caching, token tracking, configurable model choice.
- **EPUB diversity:** inconsistent structure (missing chapters, footnotes,
  images). Mitigation: robust cleanup and tests against multiple EPUBs.
- **Copyright:** personal use only with the user's own copy; do not publicly
  serve book text.
- **Hallucinations:** every fact has a source excerpt and chapter reference
  for verification; the UI indicates that entries are AI-generated.

## 12. Implementation notes

- Work phase by phase; complete each phase's acceptance tests before starting
  the next.
- Write spoiler-filter tests first (Phase 3); they are the central quality
  criterion.
- Do not assume page numbers are stable; position is the only source of truth.
- Keep prompts, schemas, and model names in configuration or separate files,
  not scattered throughout the code.
- Never put secrets in the repository; use `.env` for API keys.
- Briefly document decisions in `/docs`.
