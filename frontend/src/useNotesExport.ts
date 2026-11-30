import { useState } from "react";
import { getBookNotesExport } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { downloadNotesExport } from "./notesExport";

export function useNotesExport({
  bookId,
  position,
  copy,
}: {
  bookId: string;
  position: number | null;
  copy: Copy;
}) {
  const [exportLoading, setExportLoading] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  async function exportNotes(format: "json" | "markdown") {
    if (position === null || exportLoading) {
      return;
    }
    setExportLoading(true);
    setExportError(null);
    try {
      const data = await getBookNotesExport(bookId, position);
      downloadNotesExport(data, format, copy);
    } catch (error) {
      setExportError(getErrorMessage(error, copy));
    } finally {
      setExportLoading(false);
    }
  }

  return {
    exportLoading,
    exportError,
    exportNotes,
    dismissExportError: () => setExportError(null),
  };
}
