# Non-fiction books: plan

Status: decisions confirmed, steps 1 to 8 implemented, step 9 except for further tuning of
`finance` against a real book. Findings describe `origin/main` at
commit `6949898`.

## Goal

Besides novels, users can upload non-fiction books. At upload they choose
**novel** or **non-fiction** and, for non-fiction, a **subject** such as
programming, finance, or parenting. Extraction and summaries then produce notes that suit
the book:

- **Glossary:** the terms, methods, and tools the book introduces, each with a
  short definition in the book's own sense.
- **Topics per chapter:** what each chapter explains, as a summary plus its key
  takeaways.
- **"Covered so far":** a running overview of the book's line of argument,
  instead of the story recap.
- **People and organizations** the book discusses (authors cited, companies,
  institutions), as for novels.

Each subject adds its own prompt section, so prompts can be fine-tuned per
subject without touching the others. New subjects are added when a book needs
them.

Unchanged: notes are filtered by reading position in the backend by default,
positions are computed server-side, facts carry a source excerpt, book text
stays private, German is the default output language. Novels behave exactly
as before.

## Findings

- `books` has no notion of genre. Upload (`POST /books`, `books.py`) takes only
  the EPUB file; `UploadDialog.tsx` offers only the file picker.
- There is one extraction prompt (`prompts/extraction_system.txt`) and one
  summary prompt (`prompts/summary_system.txt`), both written for stories:
  `block_summary` narrates "who does what", the summary prompt writes a story
  recap, relationships are kinship, friendship, enmity, and so on.
- Entity types (`person|place|group|object|concept`) and fact kinds
  (`description|relationship|event|motivation`) are enforced by `CHECK`
  constraints on `entities` and `facts`. Changing them needs a table rebuild in
  SQLite, which the series work deliberately avoided because of cascading
  deletes into the notes.
- The reader views are `reader`, `overview` (chapters), `persons`, and `events`
  (`readerViews.ts`).
- The EPUB parser keeps `pre` as a block and marks `code` spans, so code
  listings arrive as their own paragraphs, but `_normalize_text` collapses all
  whitespace: line breaks and indentation of a listing are lost, which breaks
  Python and makes most code hard to read.
- Images are dropped: the parser skips `img` and `svg`, and the reader shows
  only the stored paragraphs. The EPUB file is not kept after parsing, so no
  image data is left anywhere. Tables are no block tag either; their cells run
  together into one paragraph.

## Decisions

1. **Book kind and subject are stored on the book.** New non-nullable column
   `books.kind` (`fiction|nonfiction`, default `fiction`) and nullable
   `books.subject` (required for non-fiction, empty for novels). Both are plain
   `ADD COLUMN`s, no table rebuild; existing books and old backups become
   `fiction`.
2. **Chosen at upload, changeable later.** The upload dialog asks for the kind
   (default: novel) and, for non-fiction, the subject (no default; the user
   picks one). The book card can change both. Kind and subject become part of
   the extraction settings that checkpoints are checked against: changing them
   on a book with notes is offered only together with re-extraction (existing
   `ReExtractDialog`), never silently mixed into a running job.
3. **Own types for non-fiction** (see "Entity types" below).
   Shared types stay: `person`, `group` (organization, company, institution,
   school of thought), `place`. New entity types `term` (term, principle,
   method, theory, metric), `tool` (technology, library, product, financial
   instrument), and `work` (book, paper, study the book cites). New fact kinds
   `definition`, `example`, and `claim` (argument, recommendation, or opinion of
   the author). Each book kind allows its own set: novels keep exactly the
   current types and kinds; non-fiction allows `person`, `group`, `place`,
   `term`, `tool`, `work` and `definition`, `description`, `example`, `claim`,
   `relationship`, `event`. Relationships between terms use free labels such as
   "part of", "kind of", "builds on", "alternative to".
4. **Prompts are composed, not copied.** The prompts are split into a shared
   core (evidence, untrusted text, self-contained facts, names, aliases, output
   language) and a kind section (`fiction`, `nonfiction`). Non-fiction always
   gets a subject section from `prompts/subjects/<subject>.txt` appended; a new
   subject is a new file plus its entry in the subject list and the UI copy.
   The composed fiction prompt stays identical to today's prompt, guarded by a
   test, so the novel evaluation stays comparable. The `required_output_shape`
   hints in `extraction_prompt.py` come from the same kind profile.
5. **Non-fiction prompt rules (core of the new section):**
   - Record a term when the book introduces, defines, or explains it, not every
     technical word it uses in passing. General knowledge the book merely
     assumes is not a glossary entry.
   - The first fact of a term is its definition in the book's own words and
     sense; later facts add properties, examples, limits, and how it relates to
     other terms.
   - Report the author's claims, recommendations, and opinions as the author's
     ("Adler empfiehlt …", by last name), not as established truth. No own judgment.
   - Still only from the supplied text: no prior knowledge of the subject, even
     where the model "knows better". A wrong statement of the book stays the
     book's statement.
   - `block_summary` states what the passage explains or argues and with which
     examples, instead of narrating a plot.
6. **Summaries for non-fiction.**
   - Entity summary of a term = glossary entry: first sentence is a definition,
     then how the book uses it, a typical example, and related terms.
   - Story recap becomes "covered so far": the line of argument and topics of
     the book up to the chapter, as an overview, not a chronology.
   - Chapter summary: a short summary of the chapter's topic plus up to five key
     takeaways. The takeaways are stored as a separate list
     (`chapter_summaries.key_points`, JSON column), so the UI can show them as a
     list without parsing text.
7. **Reader views per kind.** Novels keep `persons` and `events`. Non-fiction
   shows `overview` (chapters with topics and takeaways), `glossary`
   (alphabetical terms and tools with the first sentence of the summary,
   expandable), and `persons` relabelled "Personen & Organisationen". Lookup
   works unchanged. The `events` view is shown for non-fiction only where the
   subject uses it (for example history).
8. **Position filtering stays the default; non-fiction can look up the whole
   book.** By default the glossary follows the reading position ("only what
   the book has explained so far"). For non-fiction, the notes panel has a
   switch "Ganzes Buch nachschlagen" for reference use, when the reader jumps
   ahead or uses the book as a reference. The switch makes the frontend send
   the book's last position as `position`; the backend refuses this for novels,
   so the spoiler guarantee for novels stays in the backend. The switch is
   stored per book and is off by default.
9. **Series** may contain non-fiction volumes (for example a multi-volume
   course); a series must not mix kinds, because the shared extraction context
   would mix entity types.
10. **Code listings keep their layout.** `pre` paragraphs keep line breaks and
    indentation in text and rich text, and the reader shows them in a monospace
    block. Positions stay one per `pre` block. Stored text changes only on
    re-import.
11. **Images and tables are shown in the reader** in a later step (see
    "Images and tables").

## Subjects

Start set: `programming` and `finance`; `parenting` was added on request. Further
subjects are added when a book needs them; the table lists ideas, not commitments.

| Subject | Emphasis of the subject section |
|---|---|
| `programming` | Language features, APIs, patterns, tools and libraries as terms; identifiers and code names verbatim (no translation, code formatting kept); the language or version a statement applies to; never invent signatures or behavior that the listing does not show; a code listing is evidence only for what it shows. |
| `finance` | Instruments, metrics, formulas, rules of thumb as terms; numbers, percentages, and periods exactly as the book gives them, with their time frame and source; the author's recommendations clearly as the author's; no investment advice of our own. |
| `parenting` | Stages of development, needs, methods, and principles as terms; the age a statement applies to; the steps of a method in the book's order; study, author's conclusion, and own experience kept apart; example children are no entries; no advice, warning, or diagnosis of our own. |
| later: `science` | Definitions, models, laws, experiments; distinguish established result, hypothesis, and the author's interpretation; units and orders of magnitude exactly. |
| later: `history` | Dates, persons, places, and events matter; `events` view enabled; keep dates and sequence exact; distinguish quoted sources from the author's assessment. |
| later: `business` | Frameworks, models, and case studies (companies as groups); the lesson the author draws from a case as the author's. |

## Entity types: relabel or own types

Relabelling means storing a glossary term as `concept`, a tool as `object`, a
definition as fact kind `description`, and mapping them to labels per book
kind. Own types means the values in decision 3.

| | Relabel existing types | Own types |
|---|---|---|
| Migration | none | rebuild of `entities` and `facts` (SQLite cannot change a `CHECK`); foreign keys off during the rebuild so notes are not cascade-deleted, and a test on a filled database |
| Readability of the code | `concept` means "in-world term" in one book and "glossary term" in another; every reader of the code must know the book kind | the stored value says what it is; no hidden mapping |
| Prompt and schema | one enum with two meanings, defined only in the prompt text | one allowed set per book kind; the schema itself rejects a type the kind does not allow |
| Fact kinds | `motivation` for an author's argument fits poorly; definitions and examples cannot be told apart | definitions, examples, and the author's claims are separate; the glossary can show the definition first |
| UI and export | label mapping per kind in persons view, lookup, chapter overview, notes export | the existing label tables only grow |
| Series, links, backup, resolution | unchanged | `entity_links.entity_type` and backup accept the new values; resolution unchanged (keys by type string) |
| Changing later | existing non-fiction notes must be re-mapped or re-extracted | no later migration |
| Effort | low | about one extra PR (step 4) |

Decision: own types, introduced before the first non-fiction book is
extracted. The rebuild is a one-time cost that is cheapest now; relabelling
saves that PR but leaves a permanent double meaning in prompts, schemas, and
UI, and a later switch would have to touch real data.

## Images and tables

Implemented (#176). Before, no image reached the app (see Findings). Showing them needs:

1. **Keep image data at upload.** Store the images the spine references (only
   image media types from the manifest, within the existing archive limits) in
   a new table `book_images` (book id, manifest path, media type, bytes); the
   EPUB itself is still not kept. Deleting a book deletes its images. Automatic
   backups copy the database with them; the downloaded backup leaves them out like
   the book text, because its restore needs the EPUB uploaded again.
2. **Image paragraphs.** An `img`, an SVG `image`, or a `figure` that stands alone
   (an image within a sentence, listing, or table cell stays there) becomes its own
   paragraph with a position, its text being the `alt` text or the
   `figcaption` (empty text allowed for images only), and a reference to the
   stored image in `rich_text`. Positions shift for books with images, so this
   applies only on re-import.
3. **Serving.** `GET /books/{id}/images/{image_id}` returns the bytes with the
   stored media type, only for the book's own images; no path from the request
   reaches the file system. Same access rule as the book text, never public.
4. **Reader.** Image paragraphs render scaled to the column width with the
   caption below; tapping opens them full size.
5. **Extraction.** The model gets alt text and caption as a paragraph, not the
   image. Sending images to the model (diagrams in programming books, charts in
   finance books) costs much more and is a separate, later decision.

Tables follow the same pattern: a `table` becomes one paragraph with its cells
stored as rows in `rich_text`, shown as a table in the reader, and sent to the
model as text rows.

### Images in notes

The model never sees the image, but it can point to one, the same way facts
point to paragraphs today:

1. **Short image references in the input.** Each image paragraph of a block is
   sent with a short reference such as `"image_ref": "B3"`, its alt text, and
   its caption. The reference is valid only inside this request; the model
   never invents ids or file names.
2. **Facts can name an image.** A fact gets an optional `image_ref`. The
   server resolves it against the image paragraphs of the supplied block, drops
   it when it is unknown, and stores the image paragraph's position on the
   fact (implemented, #177), so position filtering covers
   images like any other note: an image after the reading position never
   reaches the client.
3. **Detail page.** The entry's detail page (glossary, persons, lookup) shows
   the images of its visible facts in a small "Abbildungen" section. This needs
   no further model output (implemented, #177).
4. **Placement in summaries** (implemented, #177). The summary call receives, per entity, the image
   references of its supplied facts and may place a marker `[[Bild:B3]]` in the
   summary text where the image helps. The server keeps only markers whose
   reference belongs to one of that entity's supplied facts (for a novel also
   to its previous summary), removes all others, and stores the marker with the
   position of the image paragraph. The frontend replaces a marker by the image
   and caption, and shows the alt text when the image cannot be loaded. A
   summary is stored at its chapter's end position and only receives facts up
   to that position, so its images are visible whenever the summary is.

A structured field and a validated marker are used instead of free text such as
`<PLATZHALTER_BILD_XXX>`: the server can check every reference, so a misspelled
or invented placeholder never shows up as text or as a broken image.

This applies to novels as well (maps, illustrations), so it is independent of
the non-fiction steps and can be done before or after them.

## Steps

Each step is a separate pull request with tests, following the TDD rules in
`CLAUDE.md`.

1. **Book kind and subject in the data model and API.** Migration (two
   columns), `Book`, upload accepts `kind` and `subject` as form fields with
   validation, book responses and `PATCH` for changing them (refused while a job
   runs, and when notes exist only together with re-extraction), backup
   export/import with default `fiction`. Backend tests for upload, validation,
   patch, backup.
2. **Upload dialog and book card.** Kind choice, subject select for
   non-fiction, label on the book card, change dialog; German and English copy;
   API client validation of the new fields; frontend tests.
3. **Composed extraction prompt.** Split `extraction_system.txt` into core and
   fiction section without changing the composed fiction text (equality test);
   kind and subject become part of the checkpoint settings; the job loads the
   profile of its book. No behavior change for novels.
4. **Own types for non-fiction.** Migration with the new entity types and fact
   kinds (table rebuild), allowed sets per book kind in the schemas, frontend
   types, backup, export, entity links.
5. **Code listings keep their layout** (parser, reader, re-import note), so
   the programming prompt is tuned on code with line breaks and indentation.
6. **Non-fiction extraction prompt** with the `programming` subject section and
   the output shape hints per kind. Tests for prompt composition and the
   settings check; a small synthetic non-fiction reference book for the
   existing evaluation (an invented subject, so the model cannot rely on prior
   knowledge).
7. **Non-fiction summary prompt** (implemented, #173) (glossary-style entity summaries, "covered so
   far", chapter summary with `key_points` column). Tests for prompt
   composition, schema, and storage.
8. **Reader views** (implemented, #174). Glossary view, chapter takeaways in the overview, labels
   per kind, view list per kind and subject, the switch "Ganzes Buch
   nachschlagen" with the backend check that refuses it for novels; export
   uses the same labels.
9. **Subject section `finance`** (section and synthetic reference book
   implemented, #175; not yet run with a model), tuned against a real book of the
   user and the synthetic reference book; `programming` is tuned the same way
   (done). `parenting` has a section and a synthetic reference book too; it was
   tuned against three short chapters of a real book of the user.
10. **Images and tables in the reader** (see "Images and tables"; may be split
    into images first, tables second). Implemented, #176.
11. **Images in notes:** image references in extraction input and facts, the
    "Abbildungen" section on detail pages, then the markers in summaries (see
    "Images in notes"). Implemented, #177; not yet run with a model.

Documentation (`PROJECT_SPEC.md`, `architecture.md`) is updated in the step
that changes the described behavior.

## Open questions

None. Sending images to the model is left for a later decision.
