export function getSelectionParagraph(
  selection: Selection | null,
  container: HTMLElement | null,
): HTMLElement | null {
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {
    return null;
  }

  const range = selection.getRangeAt(0);
  const parent = range.commonAncestorContainer;
  const paragraph =
    parent instanceof Element
      ? parent.closest<HTMLElement>("[data-reading-position]")
      : parent.nodeType === Node.ELEMENT_NODE
        ? (parent as Element).closest<HTMLElement>("[data-reading-position]")
        : parent.parentElement?.closest<HTMLElement>("[data-reading-position]");

  if (!paragraph || !container || !container.contains(paragraph)) {
    return null;
  }

  return paragraph;
}

export interface TextSelection {
  term: string;
  /** The position of the paragraph that holds the selected text. */
  position: number;
}

export function readTextSelection(
  selection: Selection | null,
  container: HTMLElement | null,
): TextSelection | null {
  const paragraph = getSelectionParagraph(selection, container);
  const term = selection?.toString().trim();
  if (!term || !paragraph) {
    return null;
  }
  const position = Number(paragraph.dataset.readingPosition);
  return Number.isSafeInteger(position) && position >= 0
    ? { term, position }
    : null;
}
