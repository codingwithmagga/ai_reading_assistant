import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "./api";
import { Language, translations } from "./i18n";
import { Reader } from "./Reader";

const book: api.Book = {
  id: "book-1",
  title: "Test Book",
  author: null,
  language: "de",
  created_at: "2026-11-10T00:00:00Z",
  status: "parsed",
  series_id: null,
  series_name: null,
  series_volume: null,
  kind: "fiction",
  subject: null,
  whole_book_lookup: false,
  source_hash: "hash",
};

const chapter = {
  id: "chapter-0",
  book_id: book.id,
  index: 0,
  title: "Chapter 0",
  start_position: 0,
  end_position: 5,
};

const liora: api.LookupEntitySummary = {
  id: "entity-1",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
};

const layouts = [
  { layout: "sidebar", width: 1440 },
  { layout: "drawer", width: 800 },
  { layout: "bottom sheet", width: 360 },
] as const;

function setScreenWidth(width: number) {
  vi.stubGlobal("matchMedia", (query: string) => {
    const min = /min-width:\s*([\d.]+)px/.exec(query);
    const max = /max-width:\s*([\d.]+)px/.exec(query);
    return {
      matches:
        (!min || width >= Number(min[1])) && (!max || width <= Number(max[1])),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
    };
  });
}

beforeEach(() => {
  window.localStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(api, "getChapters").mockResolvedValue([chapter]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 2,
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    ...chapter,
    paragraphs: [0, 1, 2, 3, 4, 5].map((position) => ({
      id: `paragraph-${position}`,
      chapter_id: chapter.id,
      position,
      text: `Paragraph ${position}.`,
    })),
  });
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 2,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 2,
    chapters: [
      {
        ...chapter,
        summary: null,
        key_points: [],
        facts: [
          {
            id: "fact-1",
            text: "Liora finds a key.",
            kind: "event",
            position: 1,
            source_excerpt: "She found a small key.",
            entity: liora,
          },
        ],
        relationships: [],
      },
    ],
  });
  vi.spyOn(api, "lookupBookEntity").mockImplementation(
    async (_, query, position) => ({
      query,
      position,
      matches: [
        {
          entity: liora,
          aliases: [],
          summaries: [],
          facts: [
            {
              id: "fact-1",
              text: "Liora finds a key.",
              kind: "event",
              position: 1,
              chapter_id: chapter.id,
              chapter_index: 0,
              chapter_title: chapter.title,
              source_excerpt: "She found a small key.",
            },
          ],
          relationships: [],
        },
      ],
    }),
  );
});

afterEach(() => {
  cleanup();
  window.getSelection()?.removeAllRanges();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

async function openReader(language: Language = "de") {
  render(<Reader book={book} copy={translations[language]} onBack={() => {}} onBookChange={() => {}} />);
  await screen.findByText("Paragraph 2.");
}

function magnifier() {
  return screen.getByRole("button", { name: "Nachschlagen" });
}

function sidebar() {
  return screen.queryByRole("complementary", { name: "Notizen und Nachschlagen" });
}

function searchField() {
  return screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" });
}

describe("Lookup sidebar on wide screens", () => {
  beforeEach(() => setScreenWidth(1100));

  it("starts closed and is toggled with the magnifier beside the page", async () => {
    await openReader();
    expect(sidebar()).not.toBeInTheDocument();
    expect(magnifier()).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(magnifier());

    expect(sidebar()).toHaveFocus();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(magnifier()).toHaveAttribute("aria-expanded", "true");
    // The page stays usable next to it.
    expect(screen.getByRole("tab", { name: "Lesen" })).toBeInTheDocument();

    fireEvent.click(magnifier());
    expect(sidebar()).not.toBeInTheDocument();
  });

  it("can be closed from inside", async () => {
    await openReader();
    fireEvent.click(magnifier());

    fireEvent.click(
      within(sidebar()!).getByRole("button", { name: "Schließen" }),
    );

    expect(sidebar()).not.toBeInTheDocument();
    // The focused button is gone, so keyboard users continue at the magnifier.
    expect(magnifier()).toHaveFocus();
  });

  it("is remembered by the browser without taking the focus", async () => {
    await openReader();
    fireEvent.click(magnifier());
    cleanup();

    await openReader();

    expect(sidebar()).toBeInTheDocument();
    expect(sidebar()).not.toHaveFocus();
    fireEvent.click(magnifier());
    cleanup();
    await openReader();
    expect(sidebar()).not.toBeInTheDocument();
  });

  it("stays open for a source passage", async () => {
    await openReader();
    fireEvent.click(magnifier());
    fireEvent.change(searchField(), { target: { value: "Liora" } });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
    fireEvent.click(await within(sidebar()!).findByText("Textbeleg"));

    fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));

    expect(sidebar()).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Zurück zur Leseposition" }),
    ).toBeInTheDocument();
  });
});

describe.each([
  { layout: "drawer", width: 1099, bottom: false },
  { layout: "drawer", width: 600, bottom: false },
  { layout: "bottom sheet", width: 599, bottom: true },
])("Lookup $layout at $width px", ({ width, bottom }) => {
  beforeEach(() => setScreenWidth(width));

  it("opens as a dialog", async () => {
    await openReader();

    fireEvent.click(magnifier());

    const dialog = await screen.findByRole("dialog", {
      name: "Notizen und Nachschlagen",
    });
    expect(dialog.classList.contains("lookup-sheet")).toBe(bottom);
    expect(dialog.classList.contains("lookup-drawer")).toBe(!bottom);
  });

  // A remembered sidebar must not cover a small screen.
  it("stays closed although the sidebar was left open", async () => {
    window.localStorage.setItem("ui-lookup-sidebar", "open");

    await openReader();

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(sidebar()).not.toBeInTheDocument();
  });
});

describe.each(layouts)("Lookup position rules in the $layout", ({ width }) => {
  beforeEach(() => setScreenWidth(width));

  it("searches typed text at the notes position", async () => {
    await openReader();
    fireEvent.click(magnifier());
    fireEvent.change(searchField(), { target: { value: "Liora" } });

    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    await screen.findByRole("heading", { name: "Liora" });
    expect(api.lookupBookEntity).toHaveBeenCalledWith(book.id, "Liora", 2);
  });
});

function select(node: Node) {
  const range = document.createRange();
  range.selectNodeContents(node);
  window.getSelection()?.removeAllRanges();
  window.getSelection()?.addRange(range);
  act(() => {
    document.dispatchEvent(new Event("selectionchange"));
  });
}

function selectParagraph(position: number) {
  select(screen.getByText(`Paragraph ${position}.`));
}

function selectionAction() {
  return screen.queryByRole("button", { name: "Auswahl nachschlagen" });
}

function clearSelection() {
  window.getSelection()?.removeAllRanges();
  act(() => {
    document.dispatchEvent(new Event("selectionchange"));
  });
}

describe.each(layouts)("Selection action with the $layout", ({ width }) => {
  beforeEach(() => setScreenWidth(width));

  // Touch selections raise no mouse events, only selection changes.
  it("searches the selection at once at its paragraph", async () => {
    await openReader();
    expect(selectionAction()).not.toBeInTheDocument();
    selectParagraph(4);

    fireEvent.click(selectionAction()!);

    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expect(searchField()).toHaveValue("Paragraph 4.");
    expect(api.lookupBookEntity).toHaveBeenCalledTimes(1);
    expect(api.lookupBookEntity).toHaveBeenCalledWith(
      book.id,
      "Paragraph 4.",
      4,
    );
    expect(selectionAction()).not.toBeInTheDocument();
  });

  it("never searches later than the notes position during a source visit", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    fireEvent.click(await screen.findByText("Textbeleg"));
    fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));
    await screen.findByText("Paragraph 4.");
    selectParagraph(4);

    fireEvent.click(selectionAction()!);

    await screen.findByRole("heading", { name: "Liora" });
    expect(api.lookupBookEntity).toHaveBeenCalledWith(
      book.id,
      "Paragraph 4.",
      2,
    );
  });
});

describe("Selection action", () => {
  beforeEach(() => setScreenWidth(800));

  it("keeps the selection while it is pressed", async () => {
    await openReader();
    selectParagraph(3);

    // fireEvent returns false when the default action was prevented.
    expect(fireEvent.mouseDown(selectionAction()!)).toBe(false);
  });

  // A tap on the action can clear the selection before the click arrives.
  it("disappears shortly after the selection is cleared", async () => {
    await openReader();
    selectParagraph(3);

    clearSelection();

    expect(selectionAction()).toBeInTheDocument();
    await waitFor(() => expect(selectionAction()).not.toBeInTheDocument());
  });

  it("ignores text outside the book text", async () => {
    await openReader();

    select(screen.getByRole("heading", { name: book.title }));

    expect(selectionAction()).not.toBeInTheDocument();
  });

  it("is gone in other views", async () => {
    await openReader();
    selectParagraph(3);

    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));

    expect(selectionAction()).not.toBeInTheDocument();
  });

  it("is labelled in English", async () => {
    await openReader("en");
    selectParagraph(3);

    expect(
      screen.getByRole("button", { name: "Look up selection" }),
    ).toBeInTheDocument();
  });
});
