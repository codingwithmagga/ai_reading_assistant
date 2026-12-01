import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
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
};

const chapters = [0, 1].map((index) => ({
  id: `chapter-${index}`,
  book_id: book.id,
  index,
  title: `Chapter ${index}`,
  start_position: index * 3,
  end_position: index * 3 + 2,
}));

const entity: api.LookupEntitySummary = {
  id: "entity-1",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
};

/** Evidence in the first chapter, before the saved position in the second. */
const sourceFact = {
  id: "fact-1",
  text: "Liora finds a key.",
  kind: "event" as const,
  position: 1,
  source_excerpt: "She found a small key.",
  entity,
};

function chapterContent(chapterId: string): api.ChapterContent {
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
}

class TestIntersectionObserver {
  static active: TestIntersectionObserver | null = null;

  constructor(private readonly callback: IntersectionObserverCallback) {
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

beforeEach(() => {
  scrollIntoView.mockReset();
  // jsdom does not implement page scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = scrollIntoView;
  TestIntersectionObserver.active = null;
  vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getChapterContent").mockImplementation(async (_, chapterId) =>
    chapterContent(chapterId),
  );
  vi.spyOn(api, "saveReadingProgress").mockImplementation(
    async (bookId, position) => ({ book_id: bookId, current_position: position }),
  );
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 4,
    chapters: [{ ...chapters[0], facts: [sourceFact], relationships: [] }],
  });
  vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
    query: "Liora",
    position: 4,
    matches: [
      {
        entity,
        aliases: [],
        facts: [
          {
            ...sourceFact,
            chapter_id: "chapter-0",
            chapter_index: 0,
            chapter_title: "Chapter 0",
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
  // jsdom has no scrollIntoView.
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

function expectScrolledTo(position: number) {
  return waitFor(() =>
    expect(scrollIntoView.mock.contexts).toContain(
      screen.getByText(`Paragraph ${position}.`),
    ),
  );
}

async function openReader() {
  render(<Reader book={book} copy={translations.de} onBack={() => {}} />);
  await screen.findByText("Paragraph 4.");
  await expectScrolledTo(4);
}

/** Lays out the paragraphs so that only the given one is visible. */
function scrollTo(position: number) {
  const container = document.querySelector(".reader-scroll") as HTMLDivElement;
  vi.spyOn(container, "getBoundingClientRect").mockReturnValue(
    { top: 0, bottom: 100 } as DOMRect,
  );
  container.querySelectorAll("p").forEach((paragraph) => {
    const visible = paragraph.dataset.readingPosition === String(position);
    vi.spyOn(paragraph, "getBoundingClientRect").mockReturnValue(
      (visible ? { top: 10, bottom: 40 } : { top: -80, bottom: -20 }) as DOMRect,
    );
  });
  Object.defineProperty(container, "scrollTop", {
    configurable: true,
    value: 90 + position,
  });
  act(() => TestIntersectionObserver.active?.trigger());
}

async function jumpFromOverview() {
  fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
  fireEvent.click(await screen.findByText("Textbeleg"));
  scrollIntoView.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));
  await screen.findByText("Paragraph 1.");
  await expectScrolledTo(1);
}

async function jumpFromLookup() {
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "Liora" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
  fireEvent.click(await screen.findByText("Textbeleg"));
  scrollIntoView.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));
  await screen.findByText("Paragraph 1.");
  await expectScrolledTo(1);
}

/** Longer than the debounce of the progress save and the notes requests. */
function waitForDebouncedRequests() {
  return act(() => new Promise<void>((resolve) => setTimeout(resolve, 700)));
}

function savedPositions() {
  return vi.mocked(api.saveReadingProgress).mock.calls.map(([, saved]) => saved);
}

function expectLastSaved(position: number) {
  return waitFor(
    () =>
      expect(api.saveReadingProgress).toHaveBeenLastCalledWith(book.id, position),
    { timeout: 2000 },
  );
}

function notesPositions() {
  return vi.mocked(api.getChapterOverview).mock.calls.map(([, shown]) => shown);
}

/** The header chip shows the position 1 to 6 as a percentage. */
function expectReadingPosition(displayed: number) {
  expect(
    screen.getByRole("button", { name: `Stand: ${(displayed - 1) * 20} %` }),
  ).toBeInTheDocument();
}

const returnButton = () =>
  screen.queryByRole("button", { name: "Zurück zur Leseposition" });

describe("Source jumps", () => {
  it.each([
    { origin: "the chapter overview", jump: jumpFromOverview },
    { origin: "a lookup result", jump: jumpFromLookup },
  ])(
    "keep the reading position, also while scrolling, after $origin",
    async ({ jump }) => {
      await openReader();

      await jump();
      scrollTo(2);
      await waitForDebouncedRequests();

      expect(screen.getByText(/Deine Leseposition bleibt bei 5/)).toBeVisible();
      expectReadingPosition(5);
      expect(savedPositions().filter((saved) => saved !== 4)).toEqual([]);
      expect(notesPositions().filter((shown) => shown !== 4)).toEqual([]);
    },
  );

  // Scrolling to the passage moves anything above the text out of view.
  it("offer the way back below the text", async () => {
    await openReader();

    await jumpFromOverview();

    const text = document.querySelector(".reader-scroll")!;
    expect(
      text.compareDocumentPosition(returnButton()!) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it.each([
    { occasion: "opening the book", act: async () => {} },
    { occasion: "jumping to a source", act: jumpFromOverview },
    {
      occasion: "returning to the reader",
      act: async () => {
        fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
        vi.mocked(window.scrollTo).mockClear();
        scrollIntoView.mockClear();
        fireEvent.click(screen.getByRole("tab", { name: "Lesen" }));
        await expectScrolledTo(4);
      },
    },
  ])("leave the page at the top after $occasion", async ({ act: occasion }) => {
    await openReader();

    await occasion();

    expect(window.scrollTo).toHaveBeenLastCalledWith({
      top: 0,
      behavior: "instant",
    });
    // Scrolling to the paragraph also moves the page, so the reset comes last.
    expect(
      Math.max(...vi.mocked(window.scrollTo).mock.invocationCallOrder),
    ).toBeGreaterThan(Math.max(...scrollIntoView.mock.invocationCallOrder));
  });

  it("return to the reading position and track scrolling again", async () => {
    await openReader();
    await jumpFromOverview();

    scrollIntoView.mockClear();
    fireEvent.click(returnButton()!);

    await screen.findByText("Paragraph 4.");
    await expectScrolledTo(4);
    expect(returnButton()).not.toBeInTheDocument();
    scrollTo(5);
    expectReadingPosition(6);
    await expectLastSaved(5);
  });

  it("continue reading at the visible paragraph when asked to", async () => {
    await openReader();
    await jumpFromOverview();
    scrollTo(2);

    fireEvent.click(screen.getByRole("button", { name: "Hier weiterlesen" }));

    expect(returnButton()).not.toBeInTheDocument();
    expectReadingPosition(3);
    await expectLastSaved(2);
    await waitFor(() =>
      expect(api.getChapterOverview).toHaveBeenLastCalledWith(book.id, 2),
    );
  });

  it("show the passage again after visiting another view", async () => {
    await openReader();
    await jumpFromOverview();

    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    scrollIntoView.mockClear();
    fireEvent.click(screen.getByRole("tab", { name: "Lesen" }));

    await expectScrolledTo(1);
    expect(returnButton()).toBeInTheDocument();
    scrollTo(2);
    expectReadingPosition(5);
  });

  it("end when a chapter is selected, which moves the reading position", async () => {
    await openReader();
    await jumpFromOverview();

    fireEvent.change(screen.getByLabelText("Kapitel auswählen"), {
      target: { value: "chapter-1" },
    });

    expect(returnButton()).not.toBeInTheDocument();
    expectReadingPosition(4);
  });

  it("still save the reading position reached just before the jump", async () => {
    await openReader();
    scrollTo(5);

    await jumpFromLookup();

    await expectLastSaved(5);
  });

  it("restore the reading position when returning before the passage loaded", async () => {
    await openReader();
    vi.mocked(api.getChapterContent).mockImplementation((_, chapterId) =>
      chapterId === "chapter-0"
        ? new Promise<api.ChapterContent>(() => {})
        : Promise.resolve(chapterContent(chapterId)),
    );
    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    fireEvent.click(await screen.findByText("Textbeleg"));
    fireEvent.click(screen.getByRole("button", { name: "Zur Stelle im Buch" }));
    await screen.findByText("Kapitel wird geladen …", { exact: false });

    scrollIntoView.mockClear();
    fireEvent.click(returnButton()!);

    await screen.findByText("Paragraph 4.");
    await expectScrolledTo(4);
  });
});
