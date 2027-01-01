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
import { translations } from "./i18n";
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

const chapters = [0, 1, 2].map((index) => ({
  id: `chapter-${index}`,
  book_id: book.id,
  index,
  title: `Chapter ${index}`,
  start_position: index * 3,
  end_position: index * 3 + 2,
}));

/** Height of the sticky header in these tests. */
const HEADER_BOTTOM = 100;

class TestIntersectionObserver {
  static active: TestIntersectionObserver | null = null;

  constructor(
    private readonly callback: IntersectionObserverCallback,
    readonly options?: IntersectionObserverInit,
  ) {
    TestIntersectionObserver.active = this;
  }

  observe() {}

  unobserve() {}

  disconnect() {
    if (TestIntersectionObserver.active === this) {
      TestIntersectionObserver.active = null;
    }
  }

  trigger() {
    this.callback([], this as unknown as IntersectionObserver);
  }
}

const scrollIntoView = vi.fn();
const screenBounds = new Map<Element, [top: number, bottom: number]>();

function setPageScroll(value: number) {
  Object.defineProperty(window, "scrollY", { configurable: true, value });
}

beforeEach(() => {
  window.localStorage.clear();
  scrollIntoView.mockReset();
  Element.prototype.scrollIntoView = scrollIntoView;
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  setPageScroll(0);
  TestIntersectionObserver.active = null;
  vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
  screenBounds.clear();
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(
    function (this: Element) {
      const [top, bottom] = this.classList.contains("reader-header")
        ? [0, HEADER_BOTTOM]
        : (screenBounds.get(this) ?? [0, 0]);
      // MUI measures its tabs; missing values would make it re-render forever.
      return { top, bottom, left: 0, right: 0, width: 0, height: 0 } as DOMRect;
    },
  );
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getChapterContent").mockImplementation(async (_, chapterId) => {
    const chapter = chapters.find(({ id }) => id === chapterId)!;
    return {
      ...chapter,
      paragraphs: [0, 1, 2].map((offset) => {
        const position = chapter.start_position + offset;
        return {
          id: `paragraph-${position}`,
          chapter_id: chapter.id,
          position,
          text: `Paragraph ${position}.`,
        };
      }),
    };
  });
  vi.spyOn(api, "saveReadingProgress").mockImplementation(
    async (bookId, position) => ({ book_id: bookId, current_position: position }),
  );
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 4,
    chapters: [],
  });
  vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
    query: "Liora",
    position: 4,
    matches: [
      {
        entity: {
          id: "entity-1",
          type: "person",
          canonical_name: "Liora",
          first_position: 0,
        },
        aliases: [],
        summaries: [],
        facts: [
          {
            id: "fact-1",
            text: "Liora finds a key.",
            kind: "event",
            position: 1,
            chapter_id: "chapter-0",
            chapter_index: 0,
            chapter_title: "Chapter 0",
            source_excerpt: "She found a small key.",
          },
        ],
        relationships: [],
      },
    ],
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setPageScroll(0);
  // jsdom has no scrollIntoView.
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

function paragraph(position: number) {
  return screen.getByText(`Paragraph ${position}.`);
}

function expectScrolledTo(position: number) {
  return waitFor(() =>
    expect(scrollIntoView.mock.contexts).toContain(paragraph(position)),
  );
}

/** Tracking attaches only after the restore, one render after the scroll. */
function expectTracking() {
  return waitFor(() => expect(TestIntersectionObserver.active).not.toBeNull());
}

async function openReader() {
  render(<Reader book={book} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);
  await screen.findByText("Paragraph 4.");
  await expectScrolledTo(4);
  await expectTracking();
}

/** Places the paragraphs at the given screen coordinates and scrolls the page. */
function scrollPage(bounds: Record<number, [top: number, bottom: number]>) {
  for (const [position, edges] of Object.entries(bounds)) {
    screenBounds.set(paragraph(Number(position)), edges);
  }
  setPageScroll(window.scrollY + 50);
  act(() => TestIntersectionObserver.active?.trigger());
}

/** Nine positions: the chip shows position / 8 as a percentage. */
function expectReadingPosition(position: number) {
  const percent = Math.round((position / 8) * 100);
  expect(
    screen.getByRole("button", { name: `Stand: ${percent} %` }),
  ).toBeInTheDocument();
}

describe("Page scrolling", () => {
  it("restores a position just below the sticky header", async () => {
    await openReader();

    expect(paragraph(4).style.scrollMarginTop).toBe("108px");
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("shows the page top for the first paragraph of a chapter", async () => {
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 3,
    });
    render(<Reader book={book} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);

    await screen.findByText("Paragraph 3.");

    await waitFor(() =>
      expect(window.scrollTo).toHaveBeenCalledWith({
        top: 0,
        behavior: "instant",
      }),
    );
    // The chapter heading above the paragraph stays visible, so this comes last.
    expect(
      Math.max(...vi.mocked(window.scrollTo).mock.invocationCallOrder),
    ).toBeGreaterThan(Math.max(0, ...scrollIntoView.mock.invocationCallOrder));
  });

  it("observes the page below the header", async () => {
    await openReader();

    expect(TestIntersectionObserver.active?.options).toMatchObject({
      rootMargin: "-100px 0px 0px 0px",
    });
    expect(TestIntersectionObserver.active?.options?.root ?? null).toBeNull();
  });

  it("ignores text hidden behind the header", async () => {
    await openReader();

    scrollPage({ 3: [-200, -100], 4: [20, 90], 5: [108, 200] });

    expectReadingPosition(5);
    await waitFor(
      () =>
        expect(api.saveReadingProgress).toHaveBeenLastCalledWith(book.id, 5),
      { timeout: 2000 },
    );
  });

  it("ignores observations until the page has moved from the restore", async () => {
    await openReader();
    screenBounds.set(paragraph(3), [110, 150]);

    act(() => TestIntersectionObserver.active?.trigger());

    expectReadingPosition(4);
  });

  it("starts other views at the top without moving the position", async () => {
    await openReader();

    fireEvent.click(screen.getByRole("tab", { name: "Personen" }));
    setPageScroll(0);
    act(() => TestIntersectionObserver.active?.trigger());

    expect(window.scrollTo).toHaveBeenLastCalledWith({
      top: 0,
      behavior: "instant",
    });
    expect(TestIntersectionObserver.active).toBeNull();
    expectReadingPosition(4);
  });
});

describe("Reading settings", () => {
  /** The open menu hides the page from queries, so it is closed again. */
  async function changeFontSize() {
    fireEvent.click(screen.getByRole("button", { name: "Darstellung" }));
    fireEvent.change(screen.getByLabelText("Schriftgröße"), {
      target: { value: "small" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  }

  // The text reflows, so another paragraph would end up below the header.
  it("scrolls back to the reading position after the text reflows", async () => {
    await openReader();
    scrollPage({ 3: [-200, -100], 4: [-90, 90], 5: [108, 200] });
    expectReadingPosition(5);
    scrollIntoView.mockClear();

    await changeFontSize();

    await expectScrolledTo(5);
    await expectTracking();
    // Reflowed text observed without the reader scrolling.
    screenBounds.set(paragraph(3), [110, 150]);
    act(() => TestIntersectionObserver.active?.trigger());
    expectReadingPosition(5);
  });

  it("scrolls back after every change, not only the first", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("button", { name: "Darstellung" }));

    for (const [label, value] of [
      ["Schriftgröße", "small"],
      ["Zeilenabstand", "wide"],
      ["Textbreite", "narrow"],
    ]) {
      scrollIntoView.mockClear();
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
      await expectScrolledTo(4);
    }
  });

  it("keeps the page still when only the background changes", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("button", { name: "Darstellung" }));
    scrollIntoView.mockClear();

    fireEvent.change(screen.getByLabelText("Lesehintergrund"), {
      target: { value: "sepia" },
    });

    expect(scrollIntoView).not.toHaveBeenCalled();
  });

  it("does not scroll another view", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("tab", { name: "Personen" }));
    vi.mocked(window.scrollTo).mockClear();
    scrollIntoView.mockClear();

    await changeFontSize();

    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(window.scrollTo).not.toHaveBeenCalled();
  });
});

describe("Lookup sidebar", () => {
  beforeEach(() => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("min-width"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
    }));
  });

  // The narrower text reflows while the reader looks at a certain line.
  it.each(["opening", "closing"])(
    "keeps the current paragraph in place when %s",
    async (action) => {
      if (action === "closing") {
        window.localStorage.setItem("ui-lookup-sidebar", "open");
      }
      await openReader();
      scrollPage({ 3: [-200, -100], 4: [-90, 90], 5: [108, 200] });
      expectReadingPosition(5);
      const scrollBy = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
      scrollIntoView.mockClear();
      const current = paragraph(5);
      // The paragraph moves down once the text has the other width.
      vi.spyOn(current, "getBoundingClientRect").mockImplementation(() => {
        const open = document.querySelector(".lookup-sidebar") !== null;
        const moved = open === (action === "opening");
        return { top: moved ? 150 : 108, bottom: 260 } as DOMRect;
      });

      fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));

      expect(scrollBy).toHaveBeenCalledWith({ top: 42, behavior: "instant" });
      expect(scrollIntoView).not.toHaveBeenCalled();
      // The adjusted page observed without the reader scrolling.
      screenBounds.set(paragraph(3), [110, 150]);
      act(() => TestIntersectionObserver.active?.trigger());
      expectReadingPosition(5);
    },
  );
});

describe("Chapter navigation", () => {
  const previous = () =>
    screen.getByRole("button", { name: "Voriges Kapitel" });
  const next = () => screen.getByRole("button", { name: "Nächstes Kapitel" });

  it("moves the reading position to the start of the neighboring chapter", async () => {
    await openReader();

    fireEvent.click(next());

    await screen.findByText("Paragraph 6.");
    expectReadingPosition(6);
    expect(next()).toBeDisabled();

    fireEvent.click(previous());

    await screen.findByText("Paragraph 3.");
    expectReadingPosition(3);
  });

  it("offers no previous chapter at the beginning of the book", async () => {
    await openReader();

    fireEvent.click(previous());
    await screen.findByText("Paragraph 0.");

    expect(previous()).toBeDisabled();
  });
});

describe("Lookup panel", () => {
  async function openLookup() {
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    return screen.findByRole("dialog");
  }

  // Below the text it could only be reached by scrolling past later passages.
  it("stays out of the page until opened from the header", async () => {
    await openReader();
    expect(screen.queryByRole("combobox", { name: "Figur, Ort oder Begriff" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Personen" }));
    const panel = await openLookup();

    expect(within(panel).getByRole("combobox", { name: "Figur, Ort oder Begriff" })).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Schließen" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("closes to show a source passage and keeps the reading position", async () => {
    await openReader();
    await openLookup();
    fireEvent.change(screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }), {
      target: { value: "Liora" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
    fireEvent.click(await screen.findByText("Textbeleg"));

    fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));

    await screen.findByText("Paragraph 1.");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expectReadingPosition(4);
  });
});
