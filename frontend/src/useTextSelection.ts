import { RefObject, useEffect, useState } from "react";
import { TextSelection, readTextSelection } from "./readerSelection";

/** A tap elsewhere can clear the selection before its click is handled. */
const HIDE_DELAY_MS = 300;

/**
 * The current selection in the book text. It follows selection changes, because
 * touch selections raise no mouse or keyboard events.
 */
export function useTextSelection(
  container: RefObject<HTMLElement>,
  /** The selection is dropped when this changes, as the text is replaced. */
  shownText: unknown,
) {
  const [selection, setSelection] = useState<TextSelection | null>(null);

  useEffect(() => {
    setSelection(null);
    let hideTimer: number | undefined;
    function update() {
      window.clearTimeout(hideTimer);
      const next = readTextSelection(window.getSelection(), container.current);
      if (next) {
        setSelection(next);
      } else {
        hideTimer = window.setTimeout(() => setSelection(null), HIDE_DELAY_MS);
      }
    }
    document.addEventListener("selectionchange", update);
    return () => {
      window.clearTimeout(hideTimer);
      document.removeEventListener("selectionchange", update);
    };
  }, [container, shownText]);

  return { selection, dismissSelection: () => setSelection(null) };
}
