import type { Book } from "./api";

export interface BookGroup {
  /** Series id, or null for books without a series. */
  seriesId: string | null;
  seriesName: string | null;
  books: Book[];
}

/** Groups books by series (by name, volumes in order); books without a series come last. */
export function groupBooksBySeries(books: Book[]): BookGroup[] {
  const groups = new Map<string, BookGroup>();
  const unassigned: Book[] = [];
  for (const book of books) {
    if (book.series_id === null) {
      unassigned.push(book);
      continue;
    }
    const group = groups.get(book.series_id) ?? {
      seriesId: book.series_id,
      seriesName: book.series_name,
      books: [],
    };
    group.books.push(book);
    groups.set(book.series_id, group);
  }
  const series = [...groups.values()].sort((a, b) =>
    (a.seriesName ?? "").localeCompare(b.seriesName ?? ""),
  );
  for (const group of series) {
    group.books.sort((a, b) => (a.series_volume ?? 0) - (b.series_volume ?? 0));
  }
  return unassigned.length > 0
    ? [...series, { seriesId: null, seriesName: null, books: unassigned }]
    : series;
}
