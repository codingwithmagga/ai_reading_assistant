# Architecture Overview

The [project specification](./PROJECT_SPEC.md) is the authoritative reference
for product scope, the data model, API behavior, and spoiler-safety
requirements. This document summarizes the current implementation boundaries
to help contributors navigate the code.

## System components

- **Backend:** Python 3.12+, FastAPI, Pydantic, SQLAlchemy, and SQLite. Alembic
  manages schema migrations.
- **Frontend:** React and TypeScript, built with Vite. `App.tsx` owns language
  and theme preferences and switches between the library and `Reader.tsx`,
  which composes the reading and notes workflows.
- **PWA shell:** Vite PWA builds and registers a service worker that precaches
  only static frontend assets. The page itself is loaded from the server, so a
  cached older build does not meet a newer backend; the cached app shell only
  answers when the server cannot be reached. API requests and book data are
  not cached. A new build takes over automatically: the worker activates at
  once and the page reloads, so a rebuilt app is visible without a manual
  update step.
- **calibre plugin:** `calibre-plugin/` holds an optional calibre plugin that finds a
  calibre book in `GET /books` by `source_hash`, uploads a missing EPUB through
  `POST /books`, and opens `/?book=<id>`. It never starts an extraction. See its
  [README](../calibre-plugin/README.md).
- **Persistence:** Books, chapters, paragraphs, extracted entities and facts,
  jobs, and reading progress are stored in SQLite.
- **External AI:** `AI_PROVIDER` selects Claude (default, through the Claude Code
  program and the owner's Claude plan) or the OpenAI API; see "AI providers".
  The source EPUB is parsed locally; extraction sends only the approved text block, a
  few paragraphs before it, and the known-entity context required for that operation.
  OpenAI requests set `store=False`, Claude requests keep no session; provider-side processing and retention remain subject to
  the provider's current terms.

## Backend responsibilities

- `app/main.py` creates the FastAPI application and mounts the book and query
  routers.
- `app/books.py` provides book, chapter, upload, job, and reading-progress
  endpoints.
- `app/series.py` provides series management and the place of a book in a
  series (`series` and `series_volumes` tables).
- `app/book_kind.py` holds the rules for a book's kind and subject (the
  `BookKind` and `BookSubject` enums are in `app/schemas.py`): non-fiction needs
  a subject, fiction has none, kind changes need no active job and no notes, and
  a series never mixes kinds. Upload, `PATCH /books/{id}`, re-extraction, series
  assignment, and backup all use them. A novel never keeps
  `books.whole_book_lookup`, the switch that shows the notes of the whole book;
  `PUT /books/{id}/whole-book-lookup` and a database CHECK refuse it.
- `app/book_queries.py` provides entity, lookup, recap, and position-bounded
  notes-export endpoints.
- `app/entity_resolution.py` selects the extraction context (for books in a
  series including the entities of earlier volumes) and stores extraction
  results.
- `app/series_scope.py` computes the visible scope of a book (itself up to the
  reading position, earlier volumes of its series completely) and links
  entities across volumes by unambiguous name or alias, applying the visible
  corrections (`entity_links`) first: manual ones and merges the extraction
  found within one book, the latter only from their position on. Series-aware reads query each
  scope book with the scope's position limit.
- `app/entity_links.py` lists, creates, and deletes manual merge and split
  corrections inside the visible scope of a book at a position.
- `app/merge_suggestions.py` finds entries that may be the same, for the reader
  to merge or to keep apart.
- `app/backup.py` provides the explicitly unfiltered, private full-library
  backup and atomic restore, validating book hashes, layouts, and references;
  a backup skips books that cannot be restored and names them in a response
  header;
  its schemas are in `app/backup_schemas.py`.
- `app/automatic_backup.py` writes compressed snapshots of the whole SQLite
  database, including book text, to `BACKUP_DIR` with SQLite's online backup, so
  active extractions do not block it. A task in the app's lifespan checks every
  minute whether the newest snapshot is older than the interval; the files are
  the only schedule state. Each copy is checked, written under a `.partial`
  name, and renamed when complete. The last result is kept in memory and served
  by `GET /backup/automatic`. `app/restore_snapshot.py` is the command that puts
  a snapshot back while the backend is stopped.
- `app/epub_parser.py` parses EPUB input into ordered chapters and paragraphs.
  It uses EPUB 3 navigation or EPUB 2 NCX targets for chapter titles and
  boundaries only when they resolve unambiguously to the spine and document
  anchors; otherwise it records a safe fallback to one chapter per readable
  spine document. A document without a heading takes its title from a navigation
  entry for the whole document, before its file name is used. All spine text and its order are retained, and parsing does
  not call the AI service.
- `app/extraction_jobs.py`, `app/openai_extractor.py`,
  `app/extraction_schemas.py`, and `app/extraction_prompt.py` implement
  extraction orchestration, model interaction, validation, and prompts.
- `app/extraction_coverage.py` counts per chapter the paragraphs that the
  checkpoints of all extraction jobs cover; skipped blocks do not count.
- `app/openai_client.py` sends the structured requests of extraction, summaries,
  and the check, with retries, to the selected provider; `app/claude_client.py`
  is the adapter for Claude, and `app/provider_errors.py` holds the errors that
  extraction handles for either.
- The extraction system prompt is composed in `app/extraction_prompt.py` from
  `app/prompts/extraction/core.txt`, a template whose `{{slot}}` markers mark
  the kind-specific paragraphs, and the section of the book's kind
  (`app/prompts/extraction/<kind>.txt`, `[[slot]]` blocks that must fill exactly
  the slots of `core.txt` and of `second_pass.txt`, the instruction appended for
  the second pass). Non-fiction adds the section of the book's subject,
  `app/prompts/subjects/<subject>.txt`. An `ExtractionProfile` per kind names its
  section, lists the subjects that have one, and holds the
  `required_output_shape` hints of the chapter input. A new subject is a new file
  plus its entry in the profile. The prompt ends with
  `output_language.txt`, which names the language of `APP_OUTPUT_LANGUAGE` in
  words: given only its code, the mini model wrote some blocks in English (issue
  193). A subject that is not in the profile (none at present) has no
  prompt and raises `UnsupportedBookKindError`, which the routes map to HTTP 409 `book_kind_not_supported` and the worker records as the job error
  `UnsupportedBookKindError`. The job passes the book's kind and subject to the
  extractor explicitly. The composed fiction prompts are compared with
  `tests/fixtures/extraction_system_fiction.txt` and, for the second pass,
  `extraction_system_fiction_second_pass.txt`, which change only together with a
  deliberate prompt edit.
- `app/lookup.py` contains position-aware database queries; `app/models.py`,
  `app/schemas.py`, `app/database.py`, and Alembic migrations define persistence
  and API data structures.

The backend currently uses focused modules rather than a strict
controller/service/repository hierarchy. Keep new code aligned with those
existing boundaries; extract a layer only when it solves a concrete problem.
The upload retry option atomically claims only empty failed-parsing records;
it never re-parses books with existing text, progress, or extraction data.
Text separated by HTML line breaks is also parsed in reading order.
A data table (`epub_tables.py`: at least two rows and columns, no nested table,
listing, or heading) is one paragraph: its text has one line per row with ` | `
between the cells (a cell that spans columns or rows is repeated), and each rich-text segment names its row and column, header
flag, and spans, from which the reader builds the table. A table over 6,000
characters becomes several paragraphs that repeat the header rows. Other tables
only arrange the page and are read as text. This applies when a book is imported.
Images (`epub_images.py`) are kept when a paragraph shows them through `img` or an
SVG `image` and the manifest lists them as JPEG, PNG, GIF, WebP, or SVG. Each file is
stored once in `book_images`, in the database and not in the file system. An image is a
rich-text segment with an `image_id`, its size if the header of a PNG, GIF, or JPEG
names it, and its alt text as text, unless that is only a file name or a word such as
"image". Standing alone it is its own paragraph, whose text may be empty; within a
sentence, a listing, or a table cell it stays at its place in that paragraph. A `figure` with
images and a `figcaption` is one paragraph whose caption segments are marked. The model
gets alt text and caption but no image; a block without any text gets a checkpoint without
a request.
Notes can point to an image (`note_images.py`, #177). Each paragraph of a block that shows
one is sent with a short `image_ref` (`B1`, `B2`, …) that is valid only in this request,
also if it has no text: a paragraph beside it may say what it shows. An image under 100
pixels in width or height within other text is an icon or a symbol and gets none. A fact may
name one reference. The server resolves it against the block, drops an unknown one but
keeps the fact, and stores the position of the image's paragraph (`facts.image_position`),
never an id, so it survives a new import of the same file. A numbered caption ("Abbildung 5: …")
that the book prints as the next paragraph of the chapter is added when images are read,
so it needs no new import and no migration; it is filtered by its own position. The image can come after its
fact, so `get_fact_images` filters it by its own position. The prompt section
(`prompts/extraction/images.txt`), the output field, and its shape hint are part of the
request only for blocks with images; every other request stays as it was.
An entry's summary may show images of its own facts. `summaries.py` gives the call the
references, alt texts, and captions of the images its supplied facts point to, for a novel
also those its previous summary shows. The model places `[[Bild:B3]]`; the server stores
`[[Bild:<position>]]` for an image supplied with that entry and removes every other marker,
also from story and chapter summaries, which never show images. When read, a marker stays
only if its image exists and lies within the summary's position; the summary then carries
it in `images`. The reader shows the image after the paragraph of its marker, and not again
under "Abbildungen"; previews leave markers out. The prompt section
is `prompts/summary/images.txt`, again only sent when an entry has images.
`GET /books/{id}/images/{image_id}` serves an image only for its own book, with headers
that keep an SVG from running scripts. An automatic backup contains the images,
because they are in the database. The downloaded backup holds neither book text nor
images: both return when the EPUB is uploaded again. Books imported before have no images.
A `pre` block is one paragraph that keeps its line breaks and indentation, also
inside a list item or quote; all its rich-text segments are marked as code. The
reader shows such a paragraph as a monospace block that scrolls sideways; code
without a line break wraps like other text. Many books show code only through a
monospace font in their stylesheets; `epub_code_markup.py` rewrites that markup to
`code` and `pre` before the text is extracted. A listing set as one paragraph per
line becomes one `pre`; its indentation is estimated from the paragraphs' left
margins and text indents. Lines longer than code usually is keep such text as
paragraphs, and a font set for the whole book or for every paragraph does not
count as code. Books imported before this keep their old text
until they are deleted and uploaded again.
Navigation-derived chapter boundaries apply to newly parsed books. Re-uploading
an identical EPUB reuses its stored book rather than changing existing reading
positions or extraction checkpoints. Backups still require an exact chapter
and paragraph layout match, so restoring across parser versions with different
navigation boundaries is rejected instead of silently remapping saved data.

## Frontend responsibilities

- `src/App.tsx` handles language and theme state, connectivity and update
  notices, and view selection between library, settings, and reader.
  `src/AppHeader.tsx` renders the app header; in the library it holds the "add
  book" and settings actions.
- `src/designTokens.ts` is the single source of colors, spacing, and the book
  text choices.
  `appTheme.ts` builds the MUI theme from it, `AppThemeProvider.tsx` publishes
  the CSS variables used by `style.css`, and `vite.config.ts` takes the PWA
  manifest colors from it. The initial `theme-color` in `index.html` is a
  literal that a test keeps in sync.
- `src/LibraryView.tsx` renders the book list and library notices.
  `src/BookCard.tsx` holds the open button and the card menu (note extraction,
  deletion, changing the kind). `src/BookKindDialog.tsx` and
  `src/useBookKind.ts` change a book's kind and subject: the change is tried
  with `PATCH`, and on `book_has_notes` the dialog switches to re-extracting the
  whole book (`useExtraction.reExtractWithKind`).
- `src/UploadDialog.tsx` renders EPUB upload with the kind choice; retry
  parsing is offered only after a failed import. `src/BookKindFields.tsx` and
  `src/useBookKindChoice.ts` hold the kind and subject fields both dialogs
  share; the subject list is `BOOK_SUBJECTS` in `src/api/bookKinds.ts`.
- `src/SettingsView.tsx` renders the language and theme pickers and
  `src/BackupSection.tsx` for backup download and restore, with
  `src/AutomaticBackupStatus.tsx` for the last automatic backup. It is reachable only
  from the library, so the reader is never open while the language changes.
- `src/useLibraryBooks.ts`, `src/useUpload.ts`, and `src/useBackup.ts` own the
  library state and requests. `App.tsx` calls them so selections, notices, and
  running requests survive a visit to the reader.
- `src/useBookLink.ts` opens the book named in the address (`/?book=<id>`) once the
  library is loaded, and removes the parameter on the way back to the library.
- `src/useExtraction.ts` owns extraction range selection, start/resume
  actions, and job polling. `src/ExtractionDialog.tsx` renders the form;
  `src/ExtractionStatus.tsx` keeps progress and safe errors on the book card.
  `src/ExtractionCoverage.tsx` shows there which chapters are extracted;
  `src/useExtractionCoverage.ts` loads that again whenever the polled job moves on.
  When the polled job starts, pauses, ends, or disappears, the card reloads
  the library so its status label always comes from the backend book status.
- `src/Reader.tsx` composes the reader hooks and views: chapter display,
  saved/manual reading positions, lookup, characters, and recap.
- `src/ReaderHeader.tsx` renders the sticky reader header with chapter
  selection, the "Aa" menu (`src/ReadingSettingsMenu.tsx`), view tabs (at the bottom edge on phones), the position chip, and
  the notes-export menu; it replaces the app header while a book is open.
  `src/readerViews.ts` lists the views per kind of book and subject. `src/PositionDialog.tsx` holds the
  manual chapter/percentage form.
- `src/useReaderPosition.ts` owns initial loading, chapter content, the
  reading position, and visits to source passages. A source jump shows a passage
  without changing the reading position; tracking stays off until the reader
  returns, continues there (`src/SourceVisitNotice.tsx`), or selects a chapter.
  Selecting a chapter moves the reading position.
- `src/VolumeVisit.tsx` shows a source passage of an earlier volume. `Reader.tsx`
  renders it in place of its own page while its `volumeVisit` state is set, so
  the reader's hooks stay mounted and keep reading position, notes position, and
  lookup. `src/useVolumePassage.ts` loads the visited volume and never reads or
  saves its progress. Lookup requests go to the visited book at its last
  position (selected text: at its own), so the backend scope excludes all later
  volumes, including the one being read. A note leads to another volume exactly
  when it carries a `book_id`.
- `src/useReadingProgress.ts` owns restore scrolling, intersection tracking,
  save debouncing, and queued progress persistence. Only a slow save shows a
  notice, below the text, so reading does not flicker. The page itself scrolls:
  the reading position is the topmost paragraph visible below the sticky
  header, and a restore places that paragraph there (a chapter's first
  paragraph leaves the page at the top). Restore scrolling is instant, and
  tracking ignores observations until the page has moved from the restored
  offset, so a restore never changes the position. Other reader views start at
  the top and unmount the text; tracking pauses there, and returning to the
  reader restores the shown position again.
- `src/ChapterNavigation.tsx` offers the previous and next chapter below the
  text; like the chapter selection, it moves the reading position.
- `src/LookupPanel.tsx` shows lookup as sidebar, drawer, or bottom sheet,
  opened from the header, so reaching it never scrolls past later passages.
  `src/useLookupPanel.ts` picks the layout and remembers an open sidebar.
  Opening or closing the sidebar reflows the text; `useReadingProgress` keeps
  the topmost visible paragraph in place, so the reading position stays.
  `src/useTextSelection.ts` follows selections (also by touch) for
  `src/SelectionLookupAction.tsx`.
  `src/LookupSearchField.tsx` is its search field, which suggests the names
  known at the notes position, those of minor entries last. The backend decides
  what is minor (`backend/app/entry_importance.py`).
- `src/readingSettings.ts` defines, validates, and stores the reading settings
  in the browser (`useReadingSettings.ts` holds the state). They reach
  `style.css` as CSS variables and a background attribute on the text. A change
  that reflows the text restores the shown position, so reflow never moves the
  reading position.
- `src/useManualPosition.ts` owns chapter/percentage position selection.
- `src/useWholeBookLookup.ts` changes the stored whole-book switch of a
  non-fiction book. While it is on, `Reader.tsx` uses the last position of the
  book as notes position.
- `src/useNotesExport.ts` owns the position-bounded notes export of the reader
  and of the book card menu; the latter takes the position the reader would open
  the book with.
- `src/useReaderNotes.ts` owns lookup, entity-list, and recap requests for the
  active reading position.
- The reader offers a chapter-overview view. Its backend response is position
  filtered and grouped by chapter; the frontend switches to the source passage
  before jumping to an overview fact. A chapter with a visible chapter summary
  shows the summary first and collapses its facts and relationships behind
  "Show all entries (N)"; a chapter without one lists them directly.
- The reader offers a discovered-persons view. It combines the position-filtered
  person list with chapter facts and person-to-person relationships, and jumps
  back to the filtered source position where evidence or a relationship occurs.
- For non-fiction, `src/GlossaryView.tsx` lists terms and tools and
  `src/CoveredSoFar.tsx` shows the running overview above the chapters. The
  glossary and the persons view share `src/EntryList.tsx`.
- `src/ChapterOverview.tsx`, `src/DiscoveredPersons.tsx`, and
  `src/EventsView.tsx` (which loads the position-filtered recap, shows the
  collapsible chapter summaries, and groups events by chapter) share their blocks in `src/noteBlocks.tsx`.
  `src/useExpandedSections.ts` keeps opened and closed blocks while the reader
  switches views.
- `src/apiTypes.ts` holds frontend API data types.
- `src/api/apiRequest.ts`, `src/api/apiValidation.ts`, and the domain modules
  under `src/api/` own HTTP transport, runtime validation, and grouped backend
  requests. `src/api.ts` remains the compatibility barrel.
- `src/api.ts` defines typed backend requests and responses.
- `src/notesExport.ts` formats validated export data as JSON or Markdown and
  triggers local downloads. If the notes point to images, it loads their files and packs
  them with the Markdown file into a ZIP file in the browser (`fflate`).
- The library provides backup download and confirmed restore, distinct from
  the spoiler-filtered notes export.
- `src/i18n.ts` contains UI translations and localized error helpers.
  `copyForBookKind` replaces the texts that only suit a novel.

Keep HTTP details in the API client where practical. Present paragraph text
from bounded rich-text segment data or plain-text fallback; never render
executable EPUB HTML.

Parsed books can start extraction through the library. Job progress is polled
while pending or running; jobs use inclusive chapter start and end bounds and
can resume or extend from their saved chapter-block checkpoints. Changing the
start or narrowing the end starts a new job without deleting prior notes or
checkpoints; earlier known entities remain available as extraction context.
The reader retains all parsed sections. Extraction errors are shown using safe,
localized categories; backend logs record job IDs, exception types, and stack
locations without exception messages, model output, or book text. In Compose the
backend also writes its logs to daily files in the data volume, kept for
`LOG_RETENTION_DAYS` (`app/logging_setup.py`).

## Position and spoiler boundary

Paragraph positions are the single authoritative reading coordinate. They are
monotonically increasing within a book, and the query position is inclusive:
only information with introduction/fact position less than or equal to the
requested position can be returned. Aliases and relationships have their own
position constraints; both entities in a relationship must also be known.

The backend validates the requested position and filters data in database
queries before producing a response. The frontend must send the active
position with each query and must not compensate for an unfiltered backend
response by hiding later information.

Extraction proceeds through chapters in reading order. Model output is
validated, and the server maps paragraph references to stored positions; the
model is not authoritative for positions. Before persistence, extraction
validates entity and alias availability against the supplied paragraph order
and retries invalid responses with reference-specific feedback. A name counts as
in a paragraph as written or in an inflected form: words of at least four
letters may differ by a German declension ending (`-e`, `-en`, `-em`, `-er`,
`-es`, `-n`, `-s`), and a leading article may be another article or missing
(a single word after it still needs one), so "Der Tropfende Kessel" is found in
"im Tropfenden Kessel". A leading definite article is no part of a name's
identity (`normalize_entity_name`), so "die Dursleys" and "Dursleys" are one
entity. A name that matches no stored entry as written is checked once more by
its inflection-free form (`inflection_key`, the same endings): if exactly one
stored entry of the same type has a name or alias of that form, the name is that
entry, so "Goldenen Hirsch" in a later block adds nothing new to "Goldener
Hirsch"; references from facts, aliases, and relationships resolve the same way.
Several matching entries, or another type, keep the name apart, and the other
form is not stored as an alias. An entity starts
at the first paragraph of the block that names it, whatever paragraph the model
gave, and so does an alias: only the alias itself is evidence for it, never its
owner's name, so a later name the model already knows (for example of a
well-known book) is not stored where the owner is first named. A relationship needs
both entities named in the block, each by any name the reader knows it by at that
paragraph: its canonical name, an alias, the name of an entry merged into it, or a
name from an earlier volume. Aliases count only as whole words ("Ron" is not in
"Elektronik"), and a name that several entities share is evidence for none. A
relationship starts at the last paragraph of the block that names either entity,
because an earlier one might not have stated the bond yet. A fact is located by the one paragraph that holds its excerpt; an excerpt
the model shortened with an ellipsis (`…` or `...`) is located by its parts.
A fact that combines several paragraphs quotes each of them, joined by an
ellipsis, and is placed at the first paragraph by which every located part has
appeared: what the last one reveals must not show earlier (issue 192). Full stops
and brackets next to the ellipsis belong to it ("Ende.…Anfang", "[…]"); migration
0028 moved stored facts whose last part was missed for that reason. A backup
applies the same rule within the fact's chapter. In non-fiction a fact whose
entry the block names only further down starts at that name instead of being
dropped (`unknown_entity`); in a novel this would tell who someone is. The prompt forbids details
from paragraphs a fact does not quote. Persistence independently enforces the
position boundary.

An alias that names another stored entity of the same book and type links the
two entries: the model says the supplied paragraphs show both names to be the
same one. One block only proposes the merge (`entity_merge_proposals`), because
a single slip of the model would otherwise fuse two people for good; a later
block that links the same pair confirms it, and the same block cannot confirm
its own proposal. Persistence then stores a merge (`entity_links`, both ends in
the book) with the confirming alias's position; reads and the extraction
context join both entries from that position on, and before it they stay
separate, so the merge reveals nothing early. The proposal stays, so discarding
only the confirming range keeps it for the next run. An alias naming an entity
of another type, or a pair the reader split, is dropped as an alias conflict; a
repeated link is a duplicate. Discarding an extraction range deletes the merges
and proposals found in it. The reader can split such a merge like any other
entry.

The reader also decides on open cases (issue 214). `suggest_merges` lists pairs
of entries that a visible, unconfirmed proposal names, and pairs of persons whose
names fit: the distinctive words of one name (no titles, no descriptions with an
article) are all part of the other's, no third known person has any of them, and
neither the full names nor the forms of address ("Herr", "Frau") contradict. A
last name shared by a family therefore suggests nothing once three members are
known; with only two ("Herr Seiler", "Konrad Seiler") the pair is suggested and
may be wrong. The names are compared on each read, only among entities, aliases,
and proposals visible at the position, and are not stored as proposals: a single
model answer must not confirm them. So they also work for books extracted
earlier. Accepting stores a merge with the reading position, because the reader's
knowledge from there must not show at an earlier position; entries of an earlier
volume merge from that volume's last paragraph on. Rejecting stores a split.
Discarding an extraction range also deletes a merge the reader accepted at a
position in it; the suggestion returns with the entries.

An entry stored under a description ("Tramp") gets its proper name once the text
reveals it (issue 212). The model marks that alias with `reveals_name`; a form of
address, a nickname, or another form of a name is not marked. `Entity.canonical_name`
never changes, because entity ids, `entity_links`, merge proposals, and backups
refer to it. The shown name is derived per position (`shown_name` in
`app/lookup.py`): the first revealed name visible there, else the stored one. Read
paths, the summary input (at the chapter end), and the extraction context use it, so
later blocks write their facts with the revealed name. The second pass names entities
as before its block, because a name revealed inside the block does not resolve for the
block's earlier paragraphs. Facts stored before the reveal keep their text. An entry
that is only merged with a second stored entry keeps the name of the earlier one, and
notes extracted before this existed have no marked alias.

### Tolerant extraction

A single invalid model answer or item must not end a whole job; only
infrastructure errors do (configuration, exhausted connection or rate-limit
retries, lost lease, and structural inconsistencies such as a checkpoint that no
longer matches the book).

- Item level: persistence drops a fact, alias, or relationship that names an
  ambiguous or unknown entity, and counts
  it (`dropped_items` of the checkpoint and of the job). Duplicate canonical
  names within one answer are merged during normalization: the earliest
  mention, with its spelling and type, wins.
- Names: parsing a model answer strips sentence punctuation the model copied
  from the text after entity names, aliases, and the entity names of facts and
  relationships (`,;:!?…`, closing quotes, and a final period), so
  `Tante Petunia.` matches `Tante Petunia`. A period stays when it ends an
  initial (`Mr H.`), a dotted abbreviation (`u.a.`), or `Jr.`/`Sr.`; quotes stay
  when the name contains another quote. A name of punctuation only is invalid.
  Matching (`normalize_entity_name`) and stored names are unchanged; existing
  data keeps such spellings until the book is extracted again.
- Block level: a block whose answer stays invalid after
  `OPENAI_MAX_ATTEMPTS` (`InvalidExtractionOutputError`) is stored as a
  *skipped* checkpoint (`extraction_checkpoints.skipped`) with an empty
  extraction and no notes. Checkpoints stay contiguous, so resume, backup, and
  re-extraction need no special case; a resumed job does not retry them. The job
  reports `skipped_blocks` and `dropped_items`, both counted in SQL from the
  checkpoints.
- Language: a valid answer of either pass in which more than half of the facts read
  as another language than `APP_OUTPUT_LANGUAGE` (`is_in_another_language`, a
  coarse word check for German and English) is requested once more, within
  `OPENAI_MAX_ATTEMPTS`. If that does not help, the notes are kept and a warning
  is logged.
- Empty answers: a valid first-pass answer without any fact for a block of at
  least 400 characters is requested once more, within `OPENAI_MAX_ATTEMPTS`,
  because models sometimes return entities only. A second empty answer is kept
  and a warning is logged. A second pass may find nothing. A block of that length
  that leaves no fact in the notes after both passes is counted in
  `blocks_without_facts`, from its text and the stored facts rather than a flag, so
  older extractions are covered too.
- Retry: `POST /books/{id}/extraction-jobs/{job_id}/retry-skipped` queues the
  completed job again with `retry_skipped`; the worker re-extracts only its
  skipped checkpoints and those of blocks without facts in reading order, each with the entities known before the
  block, and updates them in place. Blocks that stay invalid remain skipped.
- Spoilers: a skipped block produces no data, so later blocks only miss
  context. A retried block is extracted with the context of its own position;
  entities that a later block created earlier than their first mention here
  are moved back to this block's position.
- Logs name only chapter and block indexes, never book text or model output.
- Item yield: `dropped_items` covers only the persistence drops above. To show
  where items of an answer get lost, every stage also records each item's
  outcome in an `ExtractionYield` (`app/extraction_yield.py`): per kind
  (entities, aliases, facts, relationships) the received items, the kept ones
  (stored, or matched to an entity or alias that already exists), and the
  dropped ones by reason. Normalization drops items whose entity is unknown or
  ambiguous, drops entity names and aliases that start with an indefinite
  article and aliases that are otherwise no name (`not_a_name`: a comma, more
  than five words, a leading preposition, "namens"/"named"/"called", or for a
  person or group a lowercase adjective between the article and a known name, as
  in "die grimmige Frau Berger"; particles such as "von" or "de" are no
  adjectives), and merges duplicate entities; reference validation drops items
  whose evidence is in no paragraph of the block (`evidence_missing`) or, for
  facts and aliases, in several (`evidence_ambiguous`); persistence adds unknown or ambiguous
  entities, alias conflicts, missing evidence, duplicates, and a second pass's
  facts for paragraphs that already had one (`already_covered`). Every received
  item is kept or dropped exactly once. Each `evidence_missing` drop is also
  counted by how close its closest evidence came (`EvidenceMiss`): found once
  quotation marks, apostrophes and dashes are unified (`typography`); shortened
  with an ellipsis whose parts are all in the block, but none of them in
  only one paragraph (`abridged`); at least 80 %
  of its words in one paragraph in runs of two or more (`near_match`); or none
  of these (`not_in_text`). The breakdown only diagnoses; matching itself is
  unchanged. The counts are stored per checkpoint
  (`extraction_checkpoints.item_yield_json`, none for skipped blocks and for
  checkpoints from before counting) and kept in backups; they contain no book
  text. `python -m app.extraction_yield_report <book-id>` sums them per book,
  and a second extraction pass separately.

### Text before a block

A block often starts in the middle of a scene. Both passes therefore send the last
`EXTRACTION_PRECEDING_PARAGRAPHS` (default 5, 0 turns it off) paragraphs of the
same chapter before the block as `preceding_paragraphs` (issue 221). Whole
paragraphs are taken backwards from the block until one would exceed 2,000
characters in total. The model may only read them. The server does not rely on
that: references and evidence are resolved against the block alone, so an item
quoted only from the preceding text is dropped as `evidence_missing`, and a fact
that quotes both is placed at its quote inside the block. Because only earlier
text is added, no later content can reach a note.

### Second extraction pass

With `EXTRACTION_SECOND_PASS=true` (the default, issue 196), each block whose
first answer was valid gets a second request for the paragraphs that no stored
fact is placed at; a block without such a paragraph gets none. The request
contains the same paragraphs, those without a fact marked `without_fact`, the
entities known up to the block's last paragraph (so it reuses the ones the first
pass created), and the entity names and texts of the facts stored for the block.
It asks only for important facts of the marked paragraphs
(`prompts/extraction/second_pass.txt`, appended to the system prompt). The
server enforces this: a fact placed at any other paragraph is dropped as
`already_covered`, because the model otherwise mostly rewords stored facts.
Apart from that, the answer passes the same validation, evidence checks, and
persistence as the first; it never sees later blocks. Both passes run in one transaction before the
block's checkpoint is stored, so an interrupted block is extracted again with
both passes. A second answer that stays invalid is logged and counted
(`second_pass_skipped`); the first pass stays stored. Both passes' tokens add up
in the checkpoint, while item counts are kept apart
(`second_pass_item_yield_json`) and reported as `second pass:` by the yield
report. The checkpoint's `result_json` and block summary are the first pass's.

### Rolling summaries

After the last block of a chapter, the extraction job runs one summarization
step for that chapter (`app/summaries.py`, `app/summarizer.py`). It never
sees book text itself: for each entity with facts newer than its latest summary
from an earlier chapter, the call gets that previous summary, the entity's name,
type, and aliases known by the chapter end, and the new facts (text, kind,
chapter). Entities are identified by short references (`e0`, `e1`, …) that the
server maps back, and the answer must contain exactly one summary per supplied
entity.

An entity of a non-fiction book with a new fact comes without a previous summary and
with all its facts up to the chapter end instead, so its glossary entry is written
afresh. Merging one chapter's detail after another into the previous text had
narrowed broad terms to the latest chapters. The input grows with the number of
facts, the number of calls does not. The story recap is still merged.

- Chapter context: every extraction answer carries `block_summary`, a short
  narration of its block written from that block's text only, stored in the
  block's checkpoint (`result_json`). The summarization call gets `chapters`:
  the chapters since the latest story recap (usually only the current one),
  each with its block narrations in order, or, for a chapter without
  narrations (extracted before they existed), its `event` facts. Facts of one
  event are often stored on another entity, so this context lets the model name
  the event ("after the glass of the terrarium vanished") instead of writing
  "the incident". The prompt requires every summary to be understandable on its
  own. The story recap is merged from the previous recap and this context.
- Chapter summary: when the current chapter has narrations, the first call of
  the chapter also writes `chapter_summary`, stored in `chapter_summaries` at
  the chapter's end position. Block narrations are never returned on their own.
- Book kinds: the system prompt is composed like the extraction prompt
  (`app/prompt_composition.py`), from `app/prompts/summary/core.txt` and
  `app/prompts/summary/<kind>.txt`; `SummaryProfile` in `app/summarizer.py` holds
  each kind's section, answer schema, and output shape. The novel prompt, input,
  and schema are unchanged. A non-fiction chapter summary is meant to be detailed:
  about `SUMMARY_MAX_WORDS` long, up to twice that for a long chapter, in
  paragraphs separated by a blank line. For non-fiction, `NonfictionChapterSummaries` adds
  `key_points`: a list of at most five takeaways, required (possibly empty)
  whenever a chapter summary is requested and otherwise null, stored in the
  nullable JSON column `chapter_summaries.key_points`. `chapter-overview` returns
  it next to `summary`, as an empty list when there is none.

- Storage: `entity_summaries` (`entity_id` NULL = story recap) at the chapter's
  end position; only chapters with new facts produce a row. A
  `summary_checkpoints` row per chapter marks that its step ran; chapter
  summaries are in `chapter_summaries`. All of them belong to
  the book, not to a job, because summaries chain across the chapters of all
  jobs.
- Spoilers: a summary's input contains only facts and block narrations with
  `position <= chapter end`, and a summary is stored at the chapter end, so a
  query at position `p` may use the latest summary with `position <= p`.
- Batching: more than `SUMMARY_ENTITY_LIMIT` entities split a chapter into
  several calls, each with the same chapter context; the story recap and the
  chapter summary go with the first. `SUMMARY_MAX_WORDS` is
  passed as the length limit.
- Condensing: the prompt treats a previous summary as already condensed. It is
  kept largely intact and extended, and older parts are shortened only when the
  length limit would otherwise be exceeded, so early chapters are not
  re-compressed with every chapter. The entries of non-fiction are the exception:
  their section (`[[condensing]]`) limits them to about 100, at most 150 words and
  asks to choose the points from all facts supplied, those of early chapters as much
  as the latest. The facts below the entry stay complete.
- Paragraph breaks: a break the model wrote as the characters `\n\n` is turned into a
  real one when the answer is read (`SummaryText`); migration 0027 repaired stored texts.
- Failures: an answer that stays invalid after `OPENAI_MAX_ATTEMPTS`
  (`InvalidSummaryOutputError`) marks the chapter's checkpoint as skipped and
  the job continues; because input is "everything newer than the latest
  summary", the next chapter catches up on the skipped chapter's facts and
  narrations. A skipped step leaves its chapter without a chapter summary until
  `retry-skipped` repeats it.
  Infrastructure errors end the job like extraction errors, and a stop request
  is honored before each summary step. The job reports `skipped_summaries`,
  counted for the whole book.
- Rebuilding: re-extraction (`discard_extraction_range`) deletes summaries,
  chapter summaries, and summary checkpoints from the first discarded chapter to the end of the book,
  because later summaries build on earlier ones. Every run summarizes all fully
  extracted chapters without a checkpoint, including chapters after its own
  range. A retry run (`retry-skipped`) repeats skipped summary steps and, if it
  retries skipped blocks, rebuilds summaries from the first retried block's
  chapter on. `rewrite-summaries` discards all summaries of the book and queues a
  completed job again; its blocks have checkpoints, so only the summary steps run,
  from the stored facts and narrations.
- Reading: `entities`, `lookup`, and `recap` return the latest summary with
  `position <= scope limit` per linked entry and volume (`latest_entity_summaries`,
  `latest_story_summary` in `app/lookup.py`), so the scope rules of series
  apply unchanged. `recap` also returns `chapter_summaries`, the chapter
  summaries of the current book with `position <= position`
  (`list_chapter_summaries`); earlier volumes contribute their story recap only.
  `chapter-overview` sets each chapter's `summary` from the same query, run per
  volume scope with that scope's limit, so earlier volumes show the summaries of
  their chapters too; a chapter with a visible summary but no facts is listed.
  The frontend derives "new since the summary" from the
  already filtered facts it receives (`frontend/src/summaries.ts`).
- Not yet: length tiers by importance and series context in the summarization
  input are a later step (see `docs/SUMMARY_REWORK_PLAN.md`).

### Extraction evaluation

`app/extraction_evaluation.py` measures a book's stored notes against target
notes (issue #39). Targets list entities by a key, with every name the book
gives them and the position from which each name may appear, and facts by
entity, position and keywords (no quotes). The synthetic reference book
(`app/evaluation/reference_book.json`) and its targets ship with the app; it
can be written as an EPUB and uploaded like any book. A second one
(`programming_book.json`, `--reference programming`) is a small non-fiction book
about an invented programming language, so that prior knowledge cannot help; it
names Python and JSON without explaining them, which must create no entries. Target files for books
that are not synthetic stay outside the repository.

- Spoiler violations: a stored name of an entity (its canonical name from the
  entity's first position, each alias from its own) that is visible before
  the target allows it, or a fact matching a target fact stored before the
  target's position. The required count is zero.
- Coverage: target entities found among stored entities by any of their names,
  split over several entries (entries the extraction merged within `up_to` count
  as one), or conflated with others; stored entities that
  match no target; target facts with at least one matching stored fact.
- Errors and cost: failed extraction jobs, skipped blocks, and the jobs' tokens,
  priced only with prices given on the command line.
- `up_to` limits stored notes and coverage targets to a position or chapter
  end. Names and facts the book reveals only later still count as spoiler
  traps: stored before their position, they are violations.
  Only counts, target keys, and indexes are reported, never book text.

### Extraction check

The evidence check proves that an excerpt is genuine, not that the statement
made from it is right. `python -m app.extraction_check <book-id>` (issue 202)
asks a model to judge the stored notes and only reports; it is not part of the
extraction and changes no data.

- One request per extracted block (`app/extraction_checker.py`), because a single
  paragraph is often a line of dialogue without its speaker. It holds the block's
  paragraphs, its numbered facts, the names assigned in it, and the names its
  entities already had; nothing from after the block's last paragraph.
- A name is checked once, in the block where it was assigned, with up to three
  earlier facts of its entity: they show whether the name was given to someone else.
- The model answers only with numbers and a reason from a fixed list
  (`wrong_person`, `wrong_content`, `not_supported` for facts; `wrong_alias`,
  `not_a_name` for names), so it cannot add or rewrite a note. Numbers of no
  supplied item are dropped and counted.
- An answer that stays invalid counts its block as failed; the others go on.
- The report contains stored notes. It goes to standard output only and is
  never logged.

## API changes

Keep API request and response schemas explicit. Validate incoming requests and
backend responses with Pydantic, and validate parsed backend response payloads
in the frontend at runtime before treating them as typed data. Keep frontend
requests aligned with the API contract. An API change should be implemented
and tested across the backend endpoint/schema, frontend runtime validators and
client, and affected UI behavior. The generated OpenAPI documentation is
available from the running backend at `/api/docs`.

The PWA and other roadmap items are governed by the project specification;
do not assume a planned feature is already implemented.

## AI providers

Extraction, summaries, and the check build requests in the shape of the OpenAI
Responses API (messages plus a JSON schema). The answer of either provider is
validated by the same schemas, and positions are derived on the server.
`OPENAI_MAX_ATTEMPTS` and the `OPENAI_CONNECTION_*` settings apply to both.

For Claude, each request is one `claude --print` run:

- The book text goes in through stdin, because arguments are visible in process
  lists. The run has no tools, no MCP servers, no project files (`--safe-mode`,
  an empty working directory), and stores no session.
- The program gets a minimal environment. `ANTHROPIC_API_KEY` is left out on
  purpose: the program would prefer it and bill the API instead of the plan.
- `CLAUDE_REASONING_EFFORT` is not called `CLAUDE_EFFORT`, because Claude Code
  sets a variable of that name for the commands it runs, which would override
  the setting silently.
- The image pins the program's version (`CLAUDE_CODE_VERSION` in
  `backend/Dockerfile`), because the app reads its output format. Run an
  extraction after raising it.

The program prints one JSON event per line (`--output-format stream-json`). The
app reads these fields, which are only partly documented by Anthropic. "Observed"
means seen in output of version 2.1.354:

| Case | Event | Status | App reaction |
|---|---|---|---|
| Answer | `result` with `structured_output` | observed | validated like any answer |
| No sign-in | `result` with `is_error: true`, `api_error: "no_credential"`, `api_error_status: null` | observed | `ExtractionConfigurationError` |
| Refused token | `result` with `is_error: true`, `api_error_status: 401` | observed | `ClaudeAuthenticationError` |
| Usage state | `rate_limit_event` with `rate_limit_info.status: "allowed"`, `resetsAt` (Unix seconds), `rateLimitType` (`five_hour`, `seven_day`) | observed | ignored |
| Usage limit reached | the same event with `status: "rejected"`, followed by a `result` with `is_error: true` | **not observed**, derived from the event above | `UsageLimitError` with the reset time |
| Usage limit reached, no such event | `result` text `You've hit your … limit · resets …` | text documented by Anthropic, not observed | `UsageLimitError` without a reset time |

`is_error` decides about a failure; `subtype` stays `"success"` for request
errors. Other failures without a status, with 408, 429, or 5xx count as
connection errors and are retried. If a reached limit ever looks different, it
therefore ends the job with `ClaudeConnectionError` after the retries, and the
job can be resumed by hand; correct the table and `app/claude_client.py` then.

## Extraction queue and rate limits

Extraction jobs of different books share the provider's token-per-minute limit,
so at most one extraction job runs at a time. Starting a further book leaves its
job `pending`; a single in-process queue runner starts pending jobs oldest
first (`created_at`, then `id`) and does not start one while another job holds a
live lease. A trigger that finds the runner busy returns, and the active runner
re-checks for new jobs after releasing its lock, so no pending job is stranded.
After a restart, startup requeues stale jobs and starts the same runner.

A running job can be paused or cancelled cooperatively: the request is stored in
`jobs.stop_request` and the worker checks it before each block, never inside
one, so every checkpoint stays complete. A paused job is `pending` with
`jobs.paused` set; the queue skips it and startup leaves it paused. A cancelled
job without extracted blocks is deleted; otherwise it ends in `error` with the
code `ExtractionCancelled` (notes kept) or is discarded like a re-extraction of
the processed chapters. The logic lives in `app/extraction_control.py`.

A reached usage limit of the Claude plan (`UsageLimitError`) does not fail the
job. The unfinished block is rolled back, and the job returns to `pending` with
`jobs.resume_at` set to the reset time, or to 30 minutes later when the provider
names none. The queue skips the job until then. The application checks the queue
every minute, so the job continues by itself, also after a restart. Resuming
clears `resume_at`, pausing and cancelling work as for any queued job, and a stop
request that arrived during the request wins over waiting.

With OpenAI, a rate limit response (HTTP 429) is retried inside the extractor with waits that
double from `OPENAI_RATE_LIMIT_INITIAL_WAIT_SECONDS` up to
`OPENAI_RATE_LIMIT_MAX_WAIT_SECONDS`, for at most `OPENAI_RATE_LIMIT_ATTEMPTS`
calls. Connection errors and timeouts (`APIConnectionError`,
`APITimeoutError`, `ClaudeConnectionError`) are retried the same way with their own budget:
`OPENAI_CONNECTION_ATTEMPTS` calls, waits doubling from
`OPENAI_CONNECTION_INITIAL_WAIT_SECONDS`; the error keeps its class once the
attempts are used up. These waits count toward the lease length. A job that still fails keeps
its checkpoints and can be resumed.

## Extraction crash recovery

Extraction jobs use a lease for exclusive worker ownership and one atomic
checkpoint per text block. The lease is renewed before and after model calls and
is long enough for the configured timeout and retry budget; it must not be
shortened to hide long-running requests. An expired or missing lease is stale
and may be requeued. A live lease blocks a second worker.

The backend runs as a single process (one uvicorn process without `--workers`,
one in-process queue runner), and each worker gets a fresh `worker_id` per run
that is registered in memory while the worker runs. During startup a running job
counts as stale when its lease expired or when its `worker_id` does not belong
to a live worker of this process: such a lease was left behind by an earlier
process, for example when `docker compose up --build` recreated the container
mid-job, so the job resumes right away instead of after the lease expires.
Running several backend processes against the same database is therefore not
supported; a starting process would take over the jobs of the others.

The application checks pending and stale extraction jobs during startup and
requeues them for automatic resume. Processing still claims jobs atomically,
each block is persisted together with its checkpoint, and a worker that loses
its lease cannot complete or persist a later block. The API exposes
`lease_expires_at` so clients can distinguish a live running job from an
interrupted job whose lease has expired and offer a resume action. Job response timestamps
(`lease_expires_at`, `resume_at`, and `created_at`) include an explicit UTC offset.
