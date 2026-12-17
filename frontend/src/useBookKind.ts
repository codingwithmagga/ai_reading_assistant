import { FormEvent, useRef, useState } from "react";
import { ApiError, Book, updateBookKind } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { useBookKindChoice } from "./useBookKindChoice";
import { useExtraction } from "./useExtraction";

/**
 * Owns the dialog that changes a book's kind and subject.
 *
 * The backend only knows whether a book has notes, so the change is tried first. If the
 * book has notes, the dialog asks for confirmation and re-extracts the whole book instead.
 */
export function useBookKind(
  book: Book,
  copy: Copy,
  extraction: ReturnType<typeof useExtraction>,
  onChanged: () => void,
) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [needsReExtraction, setNeedsReExtraction] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const savingRef = useRef(false);
  const fields = useBookKindChoice(book);
  const { choice, reset } = fields;

  function openDialog() {
    reset(book);
    setNeedsReExtraction(false);
    setError(null);
    setDialogOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!choice || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      if (needsReExtraction) {
        await extraction.reExtractWithKind(choice);
      } else {
        await updateBookKind(book.id, choice);
      }
      setDialogOpen(false);
      onChanged();
    } catch (requestError) {
      if (
        !needsReExtraction &&
        requestError instanceof ApiError &&
        requestError.code === "book_has_notes"
      ) {
        setNeedsReExtraction(true);
      } else {
        setError(`${copy.bookKindSaveFailed} ${getErrorMessage(requestError, copy)}`);
      }
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  const unchanged = choice?.kind === book.kind && choice.subject === book.subject;

  return {
    dialogOpen,
    openDialog,
    closeDialog: () => setDialogOpen(false),
    fields,
    needsReExtraction,
    saving,
    error,
    dismissError: () => setError(null),
    canSave: choice !== null && !unchanged && !saving,
    save: (event: FormEvent<HTMLFormElement>) => void save(event),
  };
}
