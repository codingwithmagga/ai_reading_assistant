# Spoiler-Free Reading Assistant

A local web app that assists with DRM-free EPUBs. It creates AI-generated notes
about characters, places, groups, objects, and concepts, and shows only
information available up to the reader's current position. Spoiler protection
is enforced through position-aware data and server-side filtering.

## Project status

This monorepo contains a Python backend and a React frontend. The complete
product description, architecture, data model, API, risks, and phase acceptance
criteria are in [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md). AI-assisted
development guidelines are in
[.github/copilot-instructions.md](.github/copilot-instructions.md). See
[docs/architecture.md](docs/architecture.md) for the current system boundaries,
[docs/development.md](docs/development.md) for the developer workflow, and
[docs/testing.md](docs/testing.md) for tests and quality checks.

## Start with Docker Compose

Docker and Docker Compose are required. Optionally, copy `.env.example` to
`.env` and set up the AI provider as described in
[AI provider](#ai-provider); without it the app starts, but extraction fails.
The AI output language defaults to German and can be changed with
`APP_OUTPUT_LANGUAGE` (for example, `APP_OUTPUT_LANGUAGE=en`). The interface
also defaults to German; switch to English on the settings page (gear icon in
the library). Its
translation map is designed to accommodate additional languages.
The appearance follows the operating-system light/dark setting by default.
Choose System, Light, or Dark on the settings page; an explicit choice is
saved in the browser. The "Aa" button in the reader header changes font size,
line spacing, text width, font, and reading background (app theme, light, sepia,
or dark) of the book text; these choices are also saved in the browser only and
keep the reading position. On narrow screens the text already uses the full
width, so a wider text width has no visible effect there.

The web app provides a library, EPUB upload, and an in-app reader. Reading
progress is stored per book and restored when the book is reopened. Jumping to
a source passage keeps that position until you choose to continue reading there;
selecting a chapter, also with the previous and next buttons below the text,
moves it. The reader renders approved inline formatting from
bounded rich-text segments and keeps plain paragraph text as a safe fallback.
Code stands out with a monospace font and a shaded background, also where the
book marks it only through its stylesheet.
Code listings keep their line breaks and indentation and scroll sideways; for a
book imported before this was added, delete it and upload it again (this also
deletes its notes and reading progress). It
does not execute EPUB HTML or render footnotes in this first reader enhancement.
Images of the book appear where they stand in the text, with their caption, and open
in their own size after a tap; this too needs a new upload of an older book. Notes
extracted afterwards can point to such an image: the glossary, the persons, and the
lookup show it below the entry once you have read that far.
The address `http://127.0.0.1:8080/?book=<id>` opens that book directly in the reader.
A [calibre plugin](calibre-plugin/README.md) uses this to open, and if needed upload, the
book selected in calibre.
The app can be installed from a supported browser over HTTPS (or on
`localhost`). Its offline support is limited to the application shell:
libraries, book text, and notes still require a connection to the server.
The service worker caches static app assets only and never caches API
responses or book data. After a rebuild, an open page reloads itself onto the
new version shortly after it loads.

```bash
docker compose up --build
```

The app is available only on the local machine at
<http://127.0.0.1:8080>. Backend health and interactive
OpenAPI documentation are at <http://localhost:8080/api/health> and
<http://localhost:8080/api/docs>. Set `APP_PORT` in `.env` to change the local
port. Keep `APP_BIND_ADDRESS=127.0.0.1` for local-only use.
Book data is stored in the persistent Docker volume `reading-data`.
Database migrations run automatically when the backend container starts.

For source-mount and reload-mode development, use the explicit override:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

Do not name the development file `compose.override.yaml`: Compose loads that
file automatically. The normal `docker compose up` command is therefore the
production-style configuration.

For a local backend installation, create the data directory and run migrations:

```bash
mkdir -p backend/data
cd backend
alembic upgrade head
```

The `.env.example` SQLite path is resolved from the repository root. Container
SQLite continues to use `/app/data/reading_assistant.db` from the persistent
`reading-data` volume.

**Server deployment:** The current app has no authentication. Do not expose
the published Compose port directly to the internet. Use a VPN and host
firewall for personal server access; public access requires TLS and trusted
authentication in front of the app.

The loopback binding is only a network default, not authentication. For a
server on a private network or VPN, keep the loopback default and proxy the
application from the host or bind the host port to the VPN interface address.
For an explicitly public reverse-proxy setup, set
`APP_BIND_ADDRESS=0.0.0.0`, but only behind a firewall and a trusted reverse
proxy with TLS. Tailscale ACLs and other access-control setups can be added
later; they are not implemented in the application today.

EPUB limits can be configured in `.env`:

| Variable | Default | Allowed range |
|---|---:|---:|
| `EPUB_MAX_UPLOAD_MB` | 50 MB | 1–500 MB |
| `EPUB_MAX_UNCOMPRESSED_MB` | 250 MB | 1–2000 MB |
| `EPUB_MAX_ARCHIVE_ENTRIES` | 5000 | 1–50000 entries |
| `EXTRACTION_MAX_PARAGRAPHS_PER_BLOCK` | 20 | 1–200 paragraphs |
| `EXTRACTION_MAX_BLOCK_CHARACTERS` | 10000 | 500–100000 characters |
| `EXTRACTION_SECOND_PASS` | true | `true` or `false` |
| `EXTRACTION_PRECEDING_PARAGRAPHS` | 5 | 0–20 paragraphs |
| `UPLOAD_TEMP_DIR` | `/tmp/reading-assistant-uploads` | Writable temporary directory |
| `CONTAINER_LOG_DIR` | `/app/data/logs` | Log directory in the container |
| `LOG_RETENTION_DAYS` | 14 | 1–365 days |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

`EXTRACTION_MAX_BLOCK_CHARACTERS` is a safety cap: a block of 20 typical novel
paragraphs (roughly 300–600 characters each) normally stays below it, and longer
blocks are split. The defaults come from the block-size comparison in issue 188:
compared with 40 paragraphs and 20,000 characters, smaller blocks kept clearly
more facts and relationships with the mini model, at about 45 % more input
tokens. Larger blocks lower the cost but let the model skip whole passages more
often.

By default, each block is sent a second time, together with the facts already
stored for it, to ask only for important facts of paragraphs that have no fact
yet. This roughly doubles the input tokens of an extraction and adds about 12 %
output tokens; in the evaluation of issue 196 it recovered important facts that
the mini model had missed. `EXTRACTION_SECOND_PASS=false` turns it off.

Each block is sent together with the last paragraphs of the chapter before it
(`EXTRACTION_PRECEDING_PARAGRAPHS`, together at most 2,000 characters), so the
model understands a block that starts in the middle of a scene. It takes no notes
from them, and never sees text after the block. `0` turns this off.

The upload limit is shared by the backend and Nginx proxy. Starlette keeps
uploads in memory up to its configured threshold and spools them to the
configured temporary directory when needed. The uploaded source file is
discarded after the request and is not stored permanently. The parser accepts
EPUBs with a readable OPF and spine, and rejects damaged archives and DRM
encryption. A configurable parser timeout is not implemented yet.

Upload a DRM-free EPUB through `POST /api/books`:

```bash
curl -F "file=@/path/to/book.epub" http://localhost:8080/api/books
```

Identical uploads are detected by SHA-256 and return the existing book record.
To retry a previously failed parsing import, upload the same file again and
select **Retry failed imports** (the web upload dialog offers it after a failed
import), or add `-F "retry_failed=true"` to the upload
request. This only retries empty failed-parsing records; successfully parsed
books, reading progress, and extraction data are not replaced. A repeated
parsing failure is returned as an error.
The source EPUB is not stored permanently after parsing; metadata and extracted
text are stored. The API also provides `GET /api/books`, `GET /api/books/{id}`,
`GET /api/books/{id}/chapters`, and
`GET /api/books/{id}/content/{chapter_id}`. Start extraction with
`POST /api/books/{id}/extraction-jobs` (HTTP 202); status, safe error details,
and token counts are available from `GET /api/books/{id}/jobs`. Starting a
second active job returns HTTP 409. The library lets you select the first and
last EPUB sections for extraction, including both boundaries; this can exclude
front and back matter without changing the reader. The extraction request may
include `{"min_chapter_index": 1, "max_chapter_index": 2}` (zero-based);
the start defaults to 0 and a null or omitted end includes the remaining
sections. Partial jobs can be extended later without reprocessing completed
chapter blocks. Changing the start or narrowing the end creates a new job:
existing notes and checkpoints are retained, and earlier existing entities
may still be used as context. A new range must not contain a chapter that another
job has already extracted completely (HTTP 409), since its notes would be stored twice. To redo an extraction, the book card menu
offers "Neu extrahieren" / "Extract again". Its dialog selects the chapter
range (the whole book by default) and warns about the model cost; it calls
`POST /api/books/{id}/re-extraction`, which discards the notes, jobs, and
checkpoints of the range (grown to cover overlapping jobs) and starts a new job. The reading position and book text are kept,
and the call is refused with HTTP 409 while a job is active.

The book card shows which parts of the book are extracted so far: the number of
chapters, a bar with one segment per chapter, and, behind "Kapitel anzeigen" /
"Show chapters", the state of each chapter (`GET /api/books/{id}/extraction-coverage`).
A partly extracted chapter was interrupted or contains skipped blocks.

"Zusammenfassungen neu schreiben" / "Rewrite summaries" in the same menu writes all
summaries of a finished book again from its stored notes, for example after an update
that improves them. It keeps the notes, extracts no text, and costs only the summary
calls (`POST /api/books/{id}/extraction-jobs/{job_id}/rewrite-summaries`).

A queued or running extraction can be paused, resumed, or cancelled from the
book card menu. A running job stops after its current block, so checkpoints and
notes stay consistent; a paused job keeps its checkpoints and its place for the
book but is skipped by the queue, survives a restart as paused, and continues
from its checkpoints when resumed (or when the same range is started again).
Cancelling asks whether to keep the notes extracted so far (the job ends as
"cancelled" and continues from its checkpoints if started again) or to discard
them like a re-extraction of the processed chapters; a job that has not
extracted anything is simply removed. The API is `POST
/api/books/{id}/extraction-jobs/{job_id}/pause`, `/resume` (both return the
job) and `/cancel` with `{"keep_notes": true|false}` (HTTP 204). A paused job
counts as active, so backup, restore, and re-extraction are refused until it is
resumed or cancelled. OpenAPI schemas and interactive
documentation are available at <http://localhost:8080/api/docs>.

On extraction failure, the library displays a safe error category and job
reference. For diagnostics, `docker compose logs backend` includes the job ID,
exception type, and source locations; it does not log the exception message,
model output, book text, or API key. The backend also writes its logs to
`backend.log` in `CONTAINER_LOG_DIR` inside the `reading-data` volume, so they
survive rebuilt containers (see [Development](docs/development.md#backend-log-files)). Existing logs cannot recover details of
failures that occurred before this diagnostic logging was enabled. Retrying
continues from saved blocks and may incur further API charges.

The extraction prompt and server-side validation require each referenced entity
or alias to be known by the relevant paragraph. Invalid model responses are
retried within the configured attempt limit; failures leave completed blocks
intact and report an extraction error.

Extraction context is bounded per block: entities or aliases mentioned in the
supplied block are retained, followed by a small deterministic set of principal
persons ranked by already extracted fact count, and by persons of whose name the
block contains only a part ("Konrad" for "Konrad Seiler", never a title alone).
The earliest entries fill the remaining places. The limits are
`EXTRACTION_CONTEXT_ENTITY_LIMIT` (default 30) and
`EXTRACTION_CONTEXT_MAIN_ENTITY_LIMIT` (default 8). Selection never includes an
entity or alias introduced after the block's first paragraph.

After each chapter, a further call merges each entity's previous summary with
its new facts into a running summary (and does the same for the story recap); an entry
of a non-fiction book is written from all its facts so far instead. It
receives only stored facts and summaries, never book text. The limits are
`SUMMARY_MAX_WORDS` (default 400, per summary; a non-fiction chapter summary may
take up to twice that, a glossary entry at most 150 words) and
`SUMMARY_ENTITY_LIMIT` (default 20 entities per call). Summaries add API charges
for each chapter with new facts.

Query endpoints enforce the reading position on the server. For example, the
recap returns supported event facts and characters introduced through position
42:

```bash
curl "http://localhost:8080/api/books/BOOK_ID/recap?position=42"
curl "http://localhost:8080/api/books/BOOK_ID/entities?position=42&type=person"
curl "http://localhost:8080/api/books/BOOK_ID/lookup?q=Marta&position=42"
curl "http://localhost:8080/api/books/BOOK_ID/export?position=42"
```

The reader shows chapters, persons, and events as collapsible blocks with
jumps to the source passage, which leave the reading position unchanged.

The recap is a deterministic chronological list of already extracted `event`
facts. It does not use a model or transmit additional book text.
The export endpoint returns spoiler-filtered metadata, entities, aliases,
facts, relationships, recap events, and the summaries of the story, the
chapters (with key takeaways), and the entries through the inclusive position.
It never includes chapter or paragraph text. In the reader, the JSON and Markdown
downloads in the header menu use the active notes position; changing that position does not alter
saved reader progress. The book card menu in the library offers the Markdown
download as well ("Notizen als Markdown exportieren" / "Export notes as
Markdown"): up to the saved reading position, or for the whole book while its
whole-book lookup is on. The Markdown file starts with the overview and the
chapter summaries; the entries with their facts follow. If the notes point to images of the book,
the download is a ZIP file with the Markdown file and an image folder; each image
stands with its caption at its place in the summary or below its fact. The JSON
export names images only by id. Markdown output escapes book/model-provided text and
download filenames are sanitized.

### Book series

Books can be grouped into a series with `PUT /api/books/BOOK_ID/series`
(`{"series_id": "...", "volume": 2}`); series are managed with `/api/series`.
A book has at most one series and a whole volume number, unique within the
series. In the library, the book card menu entry "Reihe zuordnen…" /
"Assign to series…" creates a series or picks an existing one, sets the volume
number, and can remove the book from its series again; the library lists the
books of a series together in volume order. Renaming or deleting a series is
API-only so far. While reading volume N, the lookup and the person list also
show what is known from volumes 1 to N-1, labelled with the volume; an earlier
volume counts as completely read, later volumes stay hidden. Entries of
different volumes that share an unambiguous name or alias appear as one entry.
"Zur Stelle im Buch" / "Jump to passage" also opens the passage of an earlier
volume. No reading position changes; while you visit it, lookup searches that
volume and the ones before it, and "Zurück zur Leseposition" / "Back to reading
position" returns to the book you are reading.
Chapter overview, events, recap, and the Markdown and JSON export include
earlier volumes in the same way, labelled with the volume. When a book in a series is
extracted, the entities of its earlier volumes are offered to the model as
known names, so facts about them are stored in the current book and linked to
the earlier entries; earlier volumes are never sent as text. A volume extracted
after a later one does not change the later volume's notes (issue #106).

Automatic links can be corrected for every kind of entry of a series book:
persons in the person view, and persons, places, groups, objects, and concepts
in the lookup results. Each entry lists the entries of the series it combines
("Einträge aus der Reihe" / "Entries from the series"), a member can be
detached ("Abtrennen" / "Detach"), the entry can be merged with an entry of the
same kind from another volume ("Zusammenführen mit" / "Merge with"), and every
manual correction can be undone ("Rückgängig" / "Undo"). A lookup of selected
text at an earlier position offers no corrections. Corrections only use
entries visible at the current reading position,
are stored, are part of the backup, and apply to all notes views, the export,
and the extraction context of later volumes (issue #107; API under
`/api/books/BOOK_ID/entity-links`).

Within one book, the extraction merges two entries when passages show them to
be the same, for example when a person is called by a second name. A single
extraction block only proposes this; the merge needs a second, later block that
confirms it, and applies only from that passage on. Every book, in a series or not, lists such
an entry's members ("Zusammengeführte Einträge" / "Merged entries"), with the
position the merge applies from; a member can be detached, and a detached pair
stays apart in later extractions until the split is undone.

### Automatic backups

The backend can write a compressed copy of the whole database to a folder of
your choice, by default once a day. Unlike the JSON backup below, the copy
contains the book text, needs no EPUBs to restore, and is also taken while an
extraction runs or is paused. Choose a folder outside the disk that holds the
Docker volume: a second disk, a NAS, or a folder that a sync program uploads.
The files are **not encrypted** and contain book text and spoilers, so use only
storage that belongs to you.

1. Create the folder and let the container user (id 10001) write to it. The
   access list keeps you as the owner, so your sync program still works:

   ```bash
   mkdir -p /mnt/backup/reading-assistant
   setfacl -m u:10001:rwx /mnt/backup/reading-assistant
   ```

2. Set the absolute path in `.env`, then run `docker compose up -d`:

   ```bash
   BACKUP_HOST_DIR=/mnt/backup/reading-assistant
   ```

`BACKUP_INTERVAL_HOURS` (default 24) sets the interval and `BACKUP_KEEP`
(default 14) the number of files to keep; older ones are deleted, other files in
the folder are left alone. The first backup is written right after the start. If
the computer was off when one was due, it follows within a minute of the next
start. The settings page shows the last backup and the reason when one failed;
the app tries again after 15 minutes. An empty library is not backed up, so a
fresh installation cannot push out the good copies.

To restore, for example on a new computer after the steps above, stop the
backend, name the file, and start again:

```bash
docker compose stop backend
docker compose run --rm backend python -m app.restore_snapshot \
  /app/backups/reading-assistant-20261229T080000Z.db.gz
docker compose up -d
```

This replaces the whole library. The previous database, if there is one, stays
in the data volume as `reading_assistant.db.before-restore-<time>`. The start
brings an older copy up to the current database version, and an extraction that
was running when the copy was made continues.

Outside Docker Compose, set `BACKUP_DIR` instead of `BACKUP_HOST_DIR`.

### Backup and migration

The library can download a versioned JSON backup of notes, short source
excerpts, reading progress, series and volumes, manual entry corrections, and
extraction jobs and
checkpoints for all books.
Unlike the notes export, it includes **all positions and spoilers**. Keep it
private and restore only trusted backups: validation cannot prove imported
notes are spoiler-free. The backup contains neither EPUBs nor complete book
text. Empty records from failed EPUB parsing are omitted. A book whose stored
data cannot be restored safely (for example notes whose evidence does not match
the text) is left out instead of blocking the whole backup; the settings page
names each skipped book and the reason after the download, and the file itself
stays a normal backup. If no book can be backed up, the request fails with the
error of the first book.

On the new server, upload the exact same EPUB files, then select and confirm
the backup on the settings page. Matching uses the EPUB SHA-256 and chapter and
paragraph positions. Restore atomically replaces matching books' metadata,
notes, jobs and progress; other books are untouched. All EPUBs in the backup
must be present. Wait for active jobs to finish before backup or restore.
Interrupted extraction checkpoints must match the configured extraction block
settings. A restored failed extraction remains in the error state and can be
resumed through the extraction API; the library has no resume control.

The API uses `GET /api/backup` and multipart `POST /api/backup` with a `file`
field. A download that left books out carries the response header
`X-Backup-Skipped-Books` (ASCII JSON `{"count": n, "books": [{"book_id",
"book_title", "code"}]}`, at most 20 books listed, titles shortened to 100
characters; `count` is complete). Backups currently require SQLite. The JSON size limit is
`EPUB_MAX_UPLOAD_MB` minus 64 KiB for normal multipart framing. The existing
position-filtered JSON and Markdown exports cannot be restored as backups.

Reading positions are inclusive and must fall within the book's stored
paragraph positions. `entities` supports `person`, `place`, `group`, `object`,
`concept`, `term`, `tool`, and `work`; entities and aliases are sorted deterministically and shown
only from their respective introduction positions onward. Lookup uses
normalized exact names and aliases (no substring matching) and returns facts
with their kind, position, chapter reference, and source excerpt. A
relationship is returned only when the relationship and both entities are
known by that position.

The reader's current position is available through
`GET /api/books/{id}/progress` and can be updated with
`PUT /api/books/{id}/progress`. The GET response has a nullable
`current_position` until the reader saves its first position. Updates must
refer to an existing paragraph position; invalid values return HTTP 422 with
`invalid_reading_position`.

```bash
curl http://localhost:8080/api/books/BOOK_ID/progress
curl -X PUT http://localhost:8080/api/books/BOOK_ID/progress \
  -H "Content-Type: application/json" \
  -d '{"position":42}'
```

The reader also includes a notes panel for spoiler-safe lookup, opened with the
search button in the reader header: a sidebar from 1100px width (its open state
is remembered in the browser), a drawer below that, and a bottom sheet on
phones. Selecting book text offers "look up selection", which searches at once. A
manual position selector, opened from the position chip in the reader header,
covers reading the book outside the in-app reader. The notes panel uses the current reader position by default; if the user
chooses a manual chapter or percentage value, that position is used only for
notes and recap queries, not for the saved in-app progress. One search field
suggests the names and aliases known at that position; choosing a suggestion
searches at once. Places and objects the notes say little about (at most one fact
and no relationship so far) come last under "Weitere Einträge" / "More entries",
as in the Markdown export; the search finds them like any other entry. Search requests use normalized exact names or aliases and send
the active position with every call. Selected text from the reader is prefilled
into the lookup field and searched at the position of the selected paragraph;
while a source passage is visited, never later than the notes position.

For a non-fiction book, the notes panel also has the switch "Ganzes Buch
nachschlagen" ("Look up the whole book"). It is off by default, stored per book,
and makes all notes views, lookup, and the export cover the whole book. The
backend refuses it for novels.

```bash
curl "http://localhost:8080/api/books/BOOK_ID/entities?position=42&type=person"
curl "http://localhost:8080/api/books/BOOK_ID/lookup?q=Marta&position=42"
curl "http://localhost:8080/api/books/BOOK_ID/recap?position=42"
```

Unknown books return HTTP 404 (`book_not_found`). Invalid positions, including
positions for books with no readable paragraphs, return HTTP 422
(`invalid_reading_position`). An empty lookup query returns HTTP 422
(`empty_lookup_query`). Missing or invalid query parameters use FastAPI's
standard HTTP 422 validation response. No matches and books without extracted
data return successful responses with empty lists. Export responses include
empty arrays for books without extracted notes. Response schemas are
documented in the automatically generated OpenAPI documentation at `/api/docs`.

Start and stop the containers in the background:

```bash
docker compose up --build -d
docker compose down
```

## Quality checks

### Backend

```bash
cd backend
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

### Frontend

```bash
cd frontend
npm test
npm run lint
npm run build
```

### Docker Compose

```bash
docker compose up --build -d
curl http://localhost:8080/api/health
docker compose down
```

### CI

GitHub Actions runs backend, calibre plugin, and frontend checks for pull requests and pushes
to `main`. It also builds both container images and starts an isolated Compose
stack, waits for the containers' health checks, verifies
`/api/health`, and removes the stack afterward. This smoke test uses no
provider credentials, private book data, or extraction.

## AI provider

`AI_PROVIDER` in `.env` selects who writes the notes:

- `claude` (default) uses your Claude plan (Pro or higher) through the Claude
  Code program, which the backend image contains. Requests count toward the
  plan's usage limits, which you share with your other Claude use; they are not
  billed to an API account.
- `openai` uses the OpenAI API, which is billed per request.

Both receive only the text paragraphs and known-entity context of a request,
never the EPUB file.

### Claude

Create a token with the Claude Code program on your computer, sign in with the
account of your plan, and put the token into `.env` as
`CLAUDE_CODE_OAUTH_TOKEN`. It is valid for one year. Treat it like a password.

```bash
claude setup-token
```

Then recreate the containers with `docker compose up --build -d`.

- `CLAUDE_MODEL` defaults to `claude-sonnet-5-6`; `CLAUDE_SUMMARY_MODEL`
  optionally sets another model for the rolling summaries.
- `CLAUDE_REASONING_EFFORT` defaults to `high`. With `medium`, Sonnet left whole
  text blocks without facts in our comparison.
- When the plan's usage limit is reached, the extraction waits and continues by
  itself after the reset; the book card shows the time. "Extraktion fortsetzen"
  in the book menu tries again earlier.
- Use the token only for yourself: Anthropic's terms do not allow serving other
  people through your plan. See its
  [legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance).

### OpenAI

Set `AI_PROVIDER=openai` and `OPENAI_API_KEY`. `OPENAI_MODEL` defaults to
`gpt-6-luna`; a value in an existing `.env` overrides this default. OpenAI shuts
down the former default `gpt-4o-mini` on 2027-01-14, so replace it there.
`OPENAI_SUMMARY_MODEL` optionally sets a separate model for the rolling
summaries; it receives only stored facts and previous summaries, so a stronger
model there costs few tokens. When it is empty, `OPENAI_MODEL` is used.

## Configuration and privacy

Store local settings in `.env`; `.env` is not versioned. `.env.example`
contains only non-secret sample values. Books and extracted content are
intended for private use with a personally owned copy and must not be made
public. The self-hosted MVP has no authentication; see the access requirements
in the [project specification](./docs/PROJECT_SPEC.md). For AI extraction,
only the text paragraphs and known-entity context supplied to the extractor are
sent to the selected provider (Anthropic or OpenAI); the EPUB file itself is not
transmitted. OpenAI requests set `store=false`, and Claude requests keep no
session on disk. Neither guarantees zero data retention or that no other
processing occurs. Provider-side retention and data-handling rules may change;
review the provider's current documentation and terms, and for Claude your
account's privacy settings, before processing private text.
The app can start without credentials, but extraction requests fail with a
configuration error.
