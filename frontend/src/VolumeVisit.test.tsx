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
import { Copy, translations } from "./i18n";
import { Reader } from "./Reader";

/** Volume 3 is being read; each volume has two chapters of three paragraphs. */
const book: api.Book = {
  id: "book-3",
  title: "Drittes Buch",
  author: null,
  language: "de",
  created_at: "2026-11-10T00:00:00Z",
  status: "parsed",
  series_id: "series-1",
  series_name: "Reihe",
  series_volume: 3,
  kind: "fiction",
  subject: null,
  whole_book_lookup: false,
  source_hash: "hash",
};

const READING_POSITION = 4;

const volume1 = { book_id: "book-1", book_title: "Erstes Buch", series_volume: 1 };
const volume2 = { book_id: "book-2", book_title: "Zweites Buch", series_volume: 2 };

const chaptersOf = (bookId: string): api.Chapter[] =>
  [0, 1].map((index) => ({
    id: `${bookId}-chapter-${index}`,
    book_id: bookId,
    index,
    title: `${bookId} chapter ${index}`,
    start_position: index * 3,
    end_position: index * 3 + 2,
  }));

const paragraph = (bookId: string, position: number) => `${bookId} paragraph ${position}.`;

const liora: api.LookupEntitySummary = {
  id: "entity-1",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
};

const oldFact: api.ChapterOverviewFact = {
  id: "fact-old",
  text: "Liora flees.",
  kind: "event",
  position: 1,
  source_excerpt: "She ran.",
  entity: liora,
  ...volume2,
};

const oldRelationship: api.LookupRelationship = {
  id: "relationship-old",
  entity_a: liora,
  entity_b: { ...liora, id: "entity-2", canonical_name: "Mara" },
  label: "knows",
  position: 2,
  ...volume2,
};

const lookupFact = (volume: api.VolumeLabel, position: number): api.LookupFact => ({
  id: `lookup-${volume.book_id ?? "own"}`,
  text: "Liora has a key.",
  kind: "description",
  position,
  chapter_id: `${volume.book_id}-chapter-0`,
  chapter_index: 0,
  chapter_title: null,
  source_excerpt: "A key.",
  ...volume,
});

const scrollIntoView = vi.fn();
let onIntersection: (() => void) | null = null;

beforeEach(() => {
  scrollIntoView.mockReset();
  onIntersection = null;
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = scrollIntoView;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: () => void) {
        onIntersection = callback;
      }
      observe() {}
      disconnect() {
        onIntersection = null;
      }
    },
  );
  vi.spyOn(api, "getChapters").mockImplementation(async (bookId) => chaptersOf(bookId));
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: READING_POSITION,
  });
  vi.spyOn(api, "getChapterContent").mockImplementation(async (bookId, chapterId) => {
    const chapter = chaptersOf(bookId).find(({ id }) => id === chapterId)!;
    return {
      ...chapter,
      paragraphs: [0, 1, 2].map((offset) => {
        const position = chapter.start_position + offset;
        return {
          id: `${bookId}-${position}`,
          chapter_id: chapter.id,
          position,
          text: paragraph(bookId, position),
        };
      }),
    };
  });
  vi.spyOn(api, "saveReadingProgress").mockImplementation(async (bookId, position) => ({
    book_id: bookId,
    current_position: position,
  }));
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockImplementation(async (bookId, position) => ({
    position,
    chapters:
      bookId === book.id
        ? [
            {
              ...chaptersOf("book-2")[0],
              ...volume2,
              summary: null,
              key_points: [],
              facts: [oldFact],
              relationships: [oldRelationship],
            },
          ]
        : [],
  }));
  vi.spyOn(api, "getBookRecap").mockResolvedValue({
    position: READING_POSITION,
    story_summaries: [],
    chapter_summaries: [],
    characters: [],
    events: [
      {
        ...oldFact,
        chapter_id: "book-2-chapter-0",
        chapter_index: 0,
        chapter_title: "Old chapter",
      },
    ],
  });
  vi.spyOn(api, "lookupBookEntity").mockImplementation(async (bookId, query, position) => ({
    query,
    position,
    matches: [
      {
        entity: liora,
        aliases: [],
        summaries: [],
        facts: [lookupFact(bookId === "book-2" ? volume1 : volume2, 1)],
        relationships: [],
      },
    ],
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

async function openReader(copy: Copy = translations.de) {
  render(<Reader book={book} copy={copy} onBack={() => {}} onBookChange={() => {}} />);
  await screen.findByText(paragraph("book-3", READING_POSITION));
}

function expectScrolledTo(bookId: string, position: number) {
  return waitFor(() =>
    expect(scrollIntoView.mock.contexts).toContain(
      screen.getByText(paragraph(bookId, position)),
    ),
  );
}

async function visitVolume2(copy: Copy = translations.de) {
  fireEvent.click(screen.getByRole("tab", { name: copy.tabChapters }));
  const fact = (await screen.findByText("Liora flees.", { exact: false })).closest("li")!;
  fireEvent.click(within(fact).getByText(copy.source));
  fireEvent.click(within(fact).getByRole("button", { name: copy.jumpToSource }));
  await expectScrolledTo("book-2", 1);
}

async function lookUpLiora() {
  if (!screen.queryByRole("combobox", { name: "Figur, Ort oder Begriff" })) {
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
  }
  fireEvent.change(screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }), {
    target: { value: "Liora" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
  return (await screen.findByText("Liora has a key.")).closest("li")!;
}

const waitForDebouncedRequests = () =>
  act(() => new Promise<void>((resolve) => setTimeout(resolve, 700)));

describe("Visiting an earlier volume", () => {
  it("shows the passage and names both volumes", async () => {
    await openReader();

    await visitVolume2();

    expect(
      screen.getByRole("heading", { level: 1, name: "Band 2 (Zweites Buch)" }),
    ).toBeVisible();
    expect(
      screen.getByText(
        /Textstelle aus Band 2 \(Zweites Buch\)\. Deine Leseposition in „Drittes Buch“ bleibt bei 5\./,
      ),
    ).toBeVisible();
    expect(screen.queryByText(/^book-3 paragraph/)).not.toBeInTheDocument();
    expect(screen.getByText(paragraph("book-2", 1))).toHaveAttribute(
      "aria-current",
      "location",
    );
  });

  it("opens the passage of an event and of a relationship", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("tab", { name: "Ereignisse" }));
    const event = (await screen.findByText("Liora flees.", { exact: false })).closest("li")!;
    fireEvent.click(within(event).getByText("Textbeleg"));
    fireEvent.click(within(event).getByRole("button", { name: "Zur Stelle im Buch" }));
    await expectScrolledTo("book-2", 1);
    fireEvent.click(screen.getByRole("button", { name: "Zurück zur Leseposition" }));

    fireEvent.click(await screen.findByRole("tab", { name: "Kapitel" }));
    const relationship = (await screen.findByText("Liora knows Mara")).closest("li")!;
    fireEvent.click(
      within(relationship).getByRole("button", { name: "Zur Stelle im Buch" }),
    );

    await expectScrolledTo("book-2", 2);
  });

  it("changes no reading position and not the notes position", async () => {
    await openReader();
    await visitVolume2();

    expect(onIntersection).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Nächstes Kapitel" }));
    await screen.findByText(paragraph("book-2", 3));
    fireEvent.change(screen.getByLabelText("Kapitel auswählen"), {
      target: { value: "book-2-chapter-0" },
    });
    await screen.findByText(paragraph("book-2", 0));
    await waitForDebouncedRequests();

    const saves = vi.mocked(api.saveReadingProgress).mock.calls;
    expect(saves.filter(([id, at]) => id !== book.id || at !== READING_POSITION)).toEqual([]);
    expect(api.getReadingProgress).not.toHaveBeenCalledWith("book-2");
    const ownNotes = vi
      .mocked(api.getChapterOverview)
      .mock.calls.filter(([id]) => id === book.id);
    expect(new Set(ownNotes.map(([, at]) => at))).toEqual(new Set([READING_POSITION]));
  });

  it.each(["Zurück zur Leseposition", "Zurück zu „Drittes Buch“"])(
    "returns to the volume and position being read with %s",
    async (name) => {
      await openReader();
      await visitVolume2();
      scrollIntoView.mockClear();

      fireEvent.click(screen.getByRole("button", { name }));

      await expectScrolledTo("book-3", READING_POSITION);
      expect(screen.getByRole("heading", { level: 1, name: "Drittes Buch" })).toBeVisible();
      expect(screen.getByRole("button", { name: "Stand: 80 %" })).toBeVisible();
      await waitFor(() => expect(onIntersection).not.toBeNull());
    },
  );

  it("looks names up in the visited volume, never in the one being read", async () => {
    await openReader();
    await visitVolume2();

    await lookUpLiora();

    // The last position of the visited volume: it counts as completely read.
    expect(vi.mocked(api.lookupBookEntity).mock.calls).toEqual([["book-2", "Liora", 5]]);
    await waitFor(() =>
      expect(api.getBookEntities).toHaveBeenLastCalledWith("book-2", 5),
    );
  });

  it("looks selected text up at its own position in the visited volume", async () => {
    await openReader();
    await visitVolume2();
    const text = screen.getByText(paragraph("book-2", 2));
    act(() => {
      window.getSelection()!.selectAllChildren(text);
      document.dispatchEvent(new Event("selectionchange"));
    });

    fireEvent.click(await screen.findByRole("button", { name: "Auswahl nachschlagen" }));

    await screen.findByText("Liora has a key.");
    expect(vi.mocked(api.lookupBookEntity).mock.calls).toEqual([
      ["book-2", paragraph("book-2", 2), 2],
    ]);
  });

  it("leads on to an even earlier volume and back to the one being read", async () => {
    await openReader();
    await visitVolume2();
    const fact = await lookUpLiora();
    fireEvent.click(within(fact).getByText("Textbeleg"));

    fireEvent.click(within(fact).getByRole("button", { name: "Zur Stelle im Buch" }));

    await expectScrolledTo("book-1", 1);
    expect(
      screen.getByRole("heading", { level: 1, name: "Band 1 (Erstes Buch)" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Zurück zur Leseposition", hidden: true }),
    );
    await expectScrolledTo("book-3", READING_POSITION);
  });

  it("offers a retry and the way back when the passage cannot be loaded", async () => {
    await openReader();
    const load = vi.mocked(api.getChapterContent);
    const working = load.getMockImplementation()!;
    load.mockRejectedValue(new Error("offline"));
    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    fireEvent.click(await screen.findByText("Textbeleg"));
    fireEvent.click(screen.getAllByRole("button", { name: "Zur Stelle im Buch" })[0]);

    expect(await screen.findByRole("alert")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Zurück zur Leseposition" }),
    ).toBeVisible();

    load.mockImplementation(working);
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));
    await expectScrolledTo("book-2", 1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("is available in English", async () => {
    await openReader(translations.en);

    await visitVolume2(translations.en);

    expect(
      screen.getByText(
        /passage from Volume 2 \(Zweites Buch\)\. Your reading position in “Drittes Buch” stays at 5\./,
      ),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Back to “Drittes Buch”" })).toBeVisible();
  });
});
