# Issue 107: Manually merge and split entries across volumes

Status: implemented.

## Goal

Users can merge entries of different volumes of a series and undo a wrong
automatic link (see `ISSUE_106_PLAN.md`). Lookup, persons, chapter overview,
events, recap, export, and the extraction context reflect the corrected
grouping. Books without a series, and series without corrections, behave as
before.

## Decisions

1. **Corrections are pairs, not groups.** A correction links two entities
   (`merge`) or keeps two entities apart (`split`). Groups stay computed at
   query time, so a correction never rewrites notes and is undone by deleting it.
2. **Entities are referenced by book, type, and canonical name.** Entity ids
   change when a book is re-extracted or restored from a backup; the canonical
   name is unique per book and type and usually survives both. A correction whose
   entity no longer exists stays stored but has no effect until the name exists
   again.
3. **Corrections only apply inside the visible scope.** Both entities must be
   visible at the requested position (see the spoiler rule of issue 106). A
   correction that names an entity of a later volume, or an entity of the current
   book that appears after the position, is ignored and never listed. Creating or
   deleting a correction requires both entities to be visible.
4. **Merge needs entries without a common book.** Entities of the same book
   stay separate; this is a matter for extraction, not for the series.
   (Later the extraction itself stores merges within a book, with the position
   they apply from. Since issue 214 the reader merges suggested pairs within a book.) Two
   entries that both contain an entity of the same book are therefore not
   merged. Split also accepts two entities of one book, because transitive links
   can join them.
5. **Split detaches one entity from its entry.** The user picks a member of a
   linked entry; it is kept apart from every other member of that entry. If the
   detached member was the only link between the others, they separate too and
   can be merged again.
6. **Merge clears conflicting splits.** Merging two entries deletes the split
   corrections between their members, so the merge takes effect.
7. **The extraction context uses the corrected grouping.** Consistent with the
   reads; a split of two equally named entries makes that name ambiguous in the
   context, and items naming it are dropped as for any ambiguous name.

## Linking with corrections

`link_entities` receives the corrections resolved to the visible entities:

1. Splits become excluded pairs. Two groups are never joined when that would put
   an excluded pair into one group.
2. Merges are applied first, then the automatic links by unambiguous name or
   alias. Both respect the excluded pairs; a skipped link leaves the other links
   of the same key intact.
3. Without corrections the result equals the rule of issue 106.

## Data model

- Table `entity_links`: `id`, `kind` (`merge` or `split`), `entity_type`,
  `book_a_id`, `name_a`, `book_b_id`, `name_b`, `created_at`.
- The pair is stored in a fixed order (`(book_a_id, name_a) < (book_b_id,
  name_b)`) and is unique per type, so a pair carries at most one correction; a
  new correction for the same pair replaces the old one.
- Deleting a book deletes its corrections (foreign keys with `ON DELETE
  CASCADE`). Leaving a series keeps them; they apply again when the book returns.
- Backup: `LibraryBackup.entity_links` lists the corrections whose two books are
  in the backup, with the books' source hashes. The field is optional, so older
  backups restore unchanged. Restoring replaces the corrections that involve a
  restored book.

## API

- `GET /books/{id}/entity-links?position=` lists the visible corrections with
  both entities as labelled entity summaries.
- `POST /books/{id}/entity-links` with `{kind, entity_id, other_entity_id?,
  position}`:
  - `merge` joins the entries of `entity_id` and `other_entity_id` and stores
    the pair of the two given entities.
  - `split` detaches `entity_id` from its entry (`other_entity_id` is not
    allowed).
  - Errors: `book_not_found`, `invalid_reading_position`,
    `entity_link_entity_not_found` (not visible at the position),
    `entity_link_type_mismatch`, `entity_link_same_entry`,
    `entity_link_same_book`, `entity_link_not_linked`, `invalid_entity_link`.
- `DELETE /books/{id}/entity-links/{link_id}?position=` removes a visible
  correction; an invisible or unknown one is `entity_link_not_found`.
- Entity list items and lookup matches gain `members`: every linked entity with
  its volume label, earlier volumes first. A single entity is its own only member.

## Frontend

- Persons view: for a book of a series, every person shows its linked entries
  (volume labels), a button to detach a member, a selection to merge it with
  another person that shares no volume with it, and the corrections that
  affect it with "Rückgängig".
- Lookup results (every entity type: persons, places, groups, objects,
  concepts): each match offers the same block; merge candidates are entries of
  the same type from the entity list. The block is shown only when the lookup
  ran at the notes position, because corrections are made and listed there; a
  lookup of selected text at an earlier position shows none.
- After a change the notes, the corrections, and an open lookup result are
  loaded again at the current notes position.
- Runtime validation of `members` and of the correction responses; UI text in
  German and English.

## Known gaps

- A lookup of selected text at a position before the notes position offers no
  corrections; searching again at the notes position does.
- Renaming an entity's canonical name by re-extraction makes its corrections
  dormant.
- Links are order-dependent when splits conflict with chains of automatic links:
  the first link that does not violate a split wins.
