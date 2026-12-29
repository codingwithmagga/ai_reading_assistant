import { useState } from "react";
import { Book, getBookNotesExport, getChapters, getReadingProgress } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { downloadNotesExport } from "./notesExport";

/**
 * The notes position the reader would open the book with, for exports from outside the
 * reader. Null for a book without readable text.
 */
export async function loadNotesPosition(book: Book): Promise<number | null> {
  const chapters = await getChapters(book.id);
  if (chapters.length === 0) {
    return null;
  }
  if (book.whole_book_lookup) {
    return chapters[chapters.length - 1].end_position;
  }
  const progress = await getReadingProgress(book.id);
  return progress.current_position ?? chapters[0].start_position;
}

export function useNotesExport({
  book,
  getPosition,
  copy,
}: {
  book: Book;
  getPosition: () => number | null | Promise<number | null>;
  copy: Copy;
}) {
  const [exportLoading, setExportLoading] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportedPosition, setExportedPosition] = useState<number | null>(null);

  async function exportNotes(format: "json" | "markdown") {
    if (exportLoading) {
      return;
    }
    setExportLoading(true);
    setExportError(null);
    setExportedPosition(null);
    try {
      const position = await getPosition();
      if (position === null) {
        setExportError(copy.noChapters);
        return;
      }
      const data = await getBookNotesExport(book.id, position);
      await downloadNotesExport(data, book, format, copy);
      setExportedPosition(position);
    } catch (error) {
      setExportError(getErrorMessage(error, copy));
    } finally {
      setExportLoading(false);
    }
  }

  return {
    exportLoading,
    exportError,
    /** Where the notes of the latest successful export end. */
    exportedPosition,
    exportNotes,
    dismissExportError: () => setExportError(null),
  };
}
