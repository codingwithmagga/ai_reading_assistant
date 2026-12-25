import { useRef, useState } from "react";
import { Book, updateWholeBookLookup } from "./api";
import { Copy, getErrorMessage } from "./i18n";

/**
 * Changes whether the notes of a non-fiction book cover the whole book. The backend stores
 * the choice per book and refuses it for novels, so nothing changes before it has answered.
 */
export function useWholeBookLookup(
  book: Book,
  copy: Copy,
  onBookChange: (book: Book) => void,
) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const savingRef = useRef(false);

  async function setEnabled(enabled: boolean) {
    if (savingRef.current || enabled === book.whole_book_lookup) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      onBookChange(await updateWholeBookLookup(book.id, enabled));
    } catch (requestError) {
      setError(`${copy.wholeBookLookupFailed} ${getErrorMessage(requestError, copy)}`);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return {
    available: book.kind === "nonfiction",
    enabled: book.whole_book_lookup,
    saving,
    error,
    dismissError: () => setError(null),
    setEnabled: (enabled: boolean) => void setEnabled(enabled),
  };
}

export type WholeBookLookupState = ReturnType<typeof useWholeBookLookup>;
