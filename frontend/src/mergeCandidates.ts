import { EntityListItem } from "./api";

/** Books an entry draws from; the current book has no book id in its label. */
function entryBooks(entry: EntityListItem): Set<string> {
  return new Set((entry.members ?? [entry]).map((member) => member.book_id ?? ""));
}

/** Entries that can be merged with `entry`: same type, no book in common. */
export function mergeCandidates(
  entry: EntityListItem,
  entries: EntityListItem[],
): EntityListItem[] {
  const books = entryBooks(entry);
  return entries.filter(
    (other) =>
      other.id !== entry.id &&
      other.type === entry.type &&
      ![...entryBooks(other)].some((book) => books.has(book)),
  );
}
