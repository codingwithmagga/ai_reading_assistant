import {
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
};

const chapters = [0, 1].map((index) => ({
  id: `chapter-${index}`,
  book_id: book.id,
  index,
  title: `Chapter ${index}`,
  start_position: index * 3,
  end_position: index * 3 + 2,
}));

const liora: api.LookupEntitySummary = {
  id: "liora",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
};
const mara: api.LookupEntitySummary = {
  id: "mara",
  type: "person",
  canonical_name: "Mara",
  first_position: 3,
};

function fact(
  id: string,
  text: string,
  position: number,
  entity: api.LookupEntitySummary,
) {
  return {
    id,
    text,
    kind: "description" as const,
    position,
    source_excerpt: `Excerpt ${position}.`,
    entity,
  };
}

const overview: api.ChapterOverviewResponse = {
  position: 4,
  chapters: [
    {
      ...chapters[0],
      summary: null,
      key_points: [],
      facts: [fact("fact-1", "Liora finds a key.", 1, liora)],
      relationships: [],
    },
    {
      ...chapters[1],
      summary: null,
      key_points: [],
      facts: [fact("fact-2", "Mara keeps watch.", 3, mara)],
      relationships: [
        {
          id: "relationship-1",
          entity_a: liora,
          entity_b: mara,
          label: "trusts",
          position: 4,
        },
      ],
    },
  ],
};

function recapEvent(
  id: string,
  text: string,
  position: number,
  chapterIndex: number,
): api.RecapEvent {
  return {
    id,
    text,
    position,
    chapter_id: `chapter-${chapterIndex}`,
    chapter_index: chapterIndex,
    chapter_title: `Chapter ${chapterIndex}`,
    source_excerpt: `Excerpt ${position}.`,
    entity: liora,
  };
}

const recap: api.RecapResponse = {
  position: 4,
  events: [
    recapEvent("event-1", "Liora leaves home.", 1, 0),
    recapEvent("event-2", "Liora meets Mara.", 3, 1),
    recapEvent("event-3", "Liora opens the door.", 4, 1),
  ],
  characters: [],
  story_summaries: [],
  chapter_summaries: [],
};

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getChapterContent").mockImplementation(async (_, chapterId) => {
    const chapter = chapters.find(({ id }) => id === chapterId)!;
    return {
      ...chapter,
      paragraphs: [0, 1, 2].map((offset) => ({
        id: `paragraph-${chapter.start_position + offset}`,
        chapter_id: chapter.id,
        position: chapter.start_position + offset,
        text: `Paragraph ${chapter.start_position + offset}.`,
      })),
    };
  });
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([
    { ...liora, aliases: [{ alias: "the traveler", first_position: 1 }], summaries: [] },
    { ...mara, aliases: [], summaries: [] },
  ]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue(overview);
  vi.spyOn(api, "getBookRecap").mockResolvedValue(recap);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

async function openView(tab: string, language: Language = "de") {
  render(
    <Reader book={book} copy={translations[language]} onBack={() => {}} onBookChange={() => {}} />,
  );
  fireEvent.click(await screen.findByRole("tab", { name: tab }));
}

/** The header button of a collapsible block, named after its content. */
function section(name: RegExp) {
  return screen.findByRole("button", { name });
}

async function expectExpanded(name: RegExp, expanded: boolean) {
  expect(await section(name)).toHaveAttribute(
    "aria-expanded",
    String(expanded),
  );
}

describe("Content views", () => {
  it.each([
    { tab: "Kapitel", older: "Liora finds a key.", newer: "Mara keeps watch." },
    { tab: "Ereignisse", older: "Liora leaves home.", newer: "Liora meets Mara." },
  ])(
    "$tab: opens only the newest chapter, in reading order",
    async ({ tab, older, newer }) => {
      await openView(tab);

      await expectExpanded(/^Chapter 0/, false);
      await expectExpanded(/^Chapter 1/, true);
      expect(
        screen
          .getAllByRole("heading", { level: 2 })
          .map((heading) => heading.textContent),
      ).toEqual(["Chapter 0", "Chapter 1"]);
      expect(screen.getByText(newer, { exact: false })).toBeVisible();
      expect(screen.queryByText(older, { exact: false })).not.toBeInTheDocument();

      fireEvent.click(await section(/^Chapter 0/));

      expect(screen.getByText(older, { exact: false })).toBeVisible();
    },
  );

  it("starts persons and their relationships collapsed", async () => {
    await openView("Personen");

    await expectExpanded(/^Liora/, false);
    await expectExpanded(/^Mara/, false);
    await expectExpanded(/^Beziehungen zwischen Personen/, false);
    expect(screen.queryByText("the traveler")).not.toBeInTheDocument();

    fireEvent.click(await section(/^Liora/));

    expect(screen.getByText("the traveler")).toBeVisible();
    expect(screen.getByText("Liora finds a key.")).toBeVisible();
    await expectExpanded(/^Mara/, false);

    fireEvent.click(await section(/^Beziehungen zwischen Personen/));

    expect(screen.getByText("Liora trusts Mara")).toBeVisible();
  });

  it("hides known names that only add a form of address or an initial", async () => {
    vi.spyOn(api, "getBookEntities").mockResolvedValue([
      {
        ...liora,
        canonical_name: "Liora Vale",
        aliases: [
          { alias: "Mrs Vale", first_position: 1 },
          { alias: "L. Vale", first_position: 1 },
          { alias: "the traveler", first_position: 2 },
        ],
        summaries: [],
      },
    ]);
    await openView("Personen");

    fireEvent.click(await section(/^Liora Vale/));

    expect(screen.getByText("the traveler")).toBeVisible();
    expect(screen.queryByText("Mrs Vale")).not.toBeInTheDocument();
    expect(screen.queryByText("L. Vale")).not.toBeInTheDocument();
  });

  it("hides form-of-address names in lookup results", async () => {
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
      query: "Mrs Vale",
      position: 4,
      matches: [
        {
          entity: { ...liora, canonical_name: "Liora Vale" },
          aliases: [
            { alias: "Mrs Vale", first_position: 1 },
            { alias: "the traveler", first_position: 2 },
          ],
          summaries: [],
          facts: [],
          relationships: [],
        },
      ],
    });
    await openView("Lesen");

    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(
      screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }),
      { target: { value: "Mrs Vale" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    expect(await screen.findByText("the traveler")).toBeVisible();
    expect(screen.queryByText(/Mrs Vale,/)).not.toBeInTheDocument();
  });

  it("remembers opened and closed blocks while visiting other views", async () => {
    await openView("Kapitel");
    fireEvent.click(await section(/^Chapter 0/));
    fireEvent.click(await section(/^Chapter 1/));

    fireEvent.click(screen.getByRole("tab", { name: "Ereignisse" }));
    // Each view keeps its own blocks.
    await expectExpanded(/^Chapter 0/, false);
    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));

    await expectExpanded(/^Chapter 0/, true);
    await expectExpanded(/^Chapter 1/, false);
  });

  it.each(["Kapitel", "Personen", "Ereignisse"])(
    "%s: names the position the notes belong to once",
    async (tab) => {
      await openView(tab);

      expect(await screen.findByText("Stand bei Position 5")).toBeVisible();
    },
  );

  it.each([
    { language: "de" as const, tab: "Kapitel", kind: "Beschreibung · Position 4" },
    { language: "en" as const, tab: "Chapters", kind: "Description · Position 4" },
  ])("translates the fact kind in $language", async ({ language, tab, kind }) => {
    await openView(tab, language);

    expect(await screen.findByText(kind)).toBeVisible();
  });

  it("translates the fact kind in lookup results", async () => {
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
      query: "Mara",
      position: 4,
      matches: [
        {
          entity: mara,
          aliases: [],
          summaries: [],
          facts: [
            {
              ...fact("fact-2", "Mara keeps watch.", 3, mara),
              chapter_id: "chapter-1",
              chapter_index: 1,
              chapter_title: "Chapter 1",
            },
          ],
          relationships: [],
        },
      ],
    });
    await openView("Lesen");

    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(
      screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }),
      { target: { value: "Mara" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    expect(await screen.findByText(/^Beschreibung ·/)).toBeVisible();
  });

  it.each([
    { language: "de" as const, tab: "Lesen", type: "Begriff", kind: "Definition" },
    { language: "en" as const, tab: "Read", type: "Term", kind: "Definition" },
  ])(
    "shows a term with a definition in lookup results in $language",
    async ({ language, tab, type, kind }) => {
      const lever: api.LookupEntitySummary = {
        id: "lever",
        type: "term",
        canonical_name: "Lever",
        first_position: 1,
      };
      vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
        query: "Lever",
        position: 4,
        matches: [
          {
            entity: lever,
            aliases: [],
            summaries: [],
            facts: [
              {
                ...fact("fact-lever", "A lever is a rigid bar.", 1, lever),
                kind: "definition",
                chapter_id: "chapter-0",
                chapter_index: 0,
                chapter_title: "Chapter 0",
              },
            ],
            relationships: [],
          },
        ],
      });
      await openView(tab, language);
      const copy = translations[language];

      fireEvent.click(screen.getByRole("button", { name: copy.openLookup }));
      fireEvent.change(screen.getByRole("combobox", { name: copy.searchEntity }), {
        target: { value: "Lever" },
      });
      fireEvent.click(screen.getByRole("button", { name: copy.search }));

      expect(await screen.findByRole("heading", { name: "Lever" })).toBeVisible();
      expect(screen.getByText(type)).toBeVisible();
      expect(screen.getByText(new RegExp(`^${kind} ·`))).toBeVisible();
      expect(screen.getByText("A lever is a rigid bar.")).toBeVisible();
    },
  );

  it("labels notes of earlier volumes and offers no source jump for them", async () => {
    const earlier = { book_id: "book-0", book_title: "Band Eins", series_volume: 1 };
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
      query: "Liora",
      position: 4,
      matches: [
        {
          entity: { ...liora, ...earlier },
          aliases: [{ alias: "the traveler", first_position: 1, ...earlier }],
          summaries: [],
          facts: [
            {
              ...fact("fact-old", "Liora grew up in the north.", 6, liora),
              chapter_id: "chapter-old",
              chapter_index: 0,
              chapter_title: "Old chapter",
              ...earlier,
            },
            {
              ...fact("fact-new", "Liora keeps the key.", 3, liora),
              chapter_id: "chapter-1",
              chapter_index: 1,
              chapter_title: "Chapter 1",
            },
          ],
          relationships: [],
        },
      ],
    });
    await openView("Lesen");

    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(
      screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }),
      { target: { value: "Liora" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    const oldFact = (await screen.findByText("Liora grew up in the north.")).closest("li")!;
    expect(oldFact).toHaveTextContent("Band 1 (Band Eins) · Position 7");
    expect(
      within(oldFact).queryByRole("button", { name: "Zur Stelle im Buch" }),
    ).not.toBeInTheDocument();
    const newFact = screen.getByText("Liora keeps the key.").closest("li")!;
    expect(newFact).toHaveTextContent("Position 4");
    expect(newFact).not.toHaveTextContent("Band 1");
    expect(
      within(newFact).getByRole("button", { name: "Zur Stelle im Buch" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/the traveler \(Band 1 \(Band Eins\)\)/)).toBeVisible();
  });

  it("shows a long chapter summary in paragraphs", async () => {
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      position: 4,
      chapters: [
        {
          ...overview.chapters[0],
          summary: "The chapter explains keys.\n\nIt then compares locks.",
        },
      ],
    });
    await openView("Kapitel");

    expect(await screen.findByText("The chapter explains keys.")).toBeVisible();
    expect(screen.getByText("It then compares locks.")).toBeVisible();
  });

  it("labels the chapters of earlier volumes and offers no source jump for them", async () => {
    const earlier = { book_id: "book-0", book_title: "Band Eins", series_volume: 1 };
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      position: 4,
      chapters: [
        {
          id: "old-chapter",
          index: 0,
          title: "Old chapter",
          start_position: 0,
          end_position: 9,
          ...earlier,
          summary: null,
          key_points: [],
          facts: [{ ...fact("fact-old", "Liora grew up.", 6, liora), ...earlier }],
          relationships: [
            {
              id: "relationship-old",
              entity_a: liora,
              entity_b: mara,
              label: "knew",
              position: 4,
              ...earlier,
            },
          ],
        },
        overview.chapters[1],
      ],
    });
    await openView("Kapitel");

    fireEvent.click(await section(/^Old chapter/));

    expect(screen.getByRole("button", { name: /^Old chapter/ })).toHaveTextContent(
      "Band 1 (Band Eins)",
    );
    const oldFact = screen.getByText("Liora grew up.").closest("li")!;
    expect(oldFact).toHaveTextContent("Band 1 (Band Eins) · Position 7");
    expect(
      within(oldFact).queryByRole("button", { name: "Zur Stelle im Buch" }),
    ).not.toBeInTheDocument();
    const relationship = screen.getByText("Liora knew Mara").closest("li")!;
    expect(relationship).toHaveTextContent("Band 1 (Band Eins) · Position 5");
    expect(
      within(relationship).queryByRole("button", { name: "Zur Stelle im Buch" }),
    ).not.toBeInTheDocument();
  });

  it("labels the events of earlier volumes", async () => {
    vi.mocked(api.getBookRecap).mockResolvedValue({
      ...recap,
      events: [
        {
          ...recapEvent("event-old", "Liora flees.", 2, 0),
          chapter_id: "old-chapter",
          chapter_title: "Old chapter",
          book_id: "book-0",
          book_title: "Band Eins",
          series_volume: 1,
        },
        recapEvent("event-new", "Liora meets Mara.", 3, 1),
      ],
    });
    await openView("Ereignisse");

    fireEvent.click(await section(/^Old chapter/));

    const oldEvent = screen.getByText("Liora flees.", { exact: false }).closest("li")!;
    expect(oldEvent).toHaveTextContent("Band 1 (Band Eins) · Position 3");
    expect(
      within(oldEvent).queryByRole("button", { name: "Zur Stelle im Buch" }),
    ).not.toBeInTheDocument();
  });

  it("lists the facts of a person by volume first, then by position", async () => {
    const earlier = { book_id: "book-0", book_title: "Band Eins", series_volume: 1 };
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      position: 4,
      chapters: [
        {
          id: "old-chapter",
          index: 0,
          title: "Old chapter",
          start_position: 0,
          end_position: 9,
          ...earlier,
          summary: null,
          key_points: [],
          facts: [{ ...fact("fact-old", "Liora grew up.", 8, liora), ...earlier }],
          relationships: [],
        },
        {
          ...chapters[0],
          summary: null,
          key_points: [],
          facts: [fact("fact-new", "Liora finds a key.", 1, liora)],
          relationships: [],
        },
      ],
    });
    await openView("Personen");

    fireEvent.click(await section(/^Liora/));

    const texts = screen
      .getAllByRole("listitem")
      .map((item) => item.textContent ?? "")
      .filter((text) => /Liora (grew up|finds a key)/.test(text));
    expect(texts).toHaveLength(2);
    expect(texts[0]).toContain("Liora grew up.");
    expect(texts[1]).toContain("Liora finds a key.");
  });

  it("lists persons of earlier volumes first, labelled with their volume", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      { ...mara, aliases: [], summaries: [] },
      {
        ...liora,
        first_position: 9,
        book_id: "book-0",
        book_title: "Band Eins",
        series_volume: 1,
        aliases: [],
        summaries: [],
      },
    ]);
    await openView("Personen");

    const headings = (await screen.findAllByRole("heading", { level: 2 })).map(
      (heading) => heading.textContent,
    );
    expect(headings[0]).toContain("Liora");
    expect(headings[0]).toContain("Band 1 (Band Eins) · Position 10");
  });

  it.each([
    { tab: "Kapitel", block: /^Chapter 0/ },
    { tab: "Ereignisse", block: /^Chapter 0/ },
    { tab: "Personen", block: /^Liora/ },
  ])(
    "$tab: jumps to a passage without moving the reading position",
    async ({ tab, block }) => {
      await openView(tab);
      fireEvent.click(await section(block));
      const evidence = screen.getByText("Excerpt 1.").closest("details")!;

      fireEvent.click(within(evidence).getByText("Textbeleg"));
      fireEvent.click(
        within(evidence).getByRole("button", { name: "Zur Stelle im Buch" }),
      );

      expect(await screen.findByText("Paragraph 1.")).toBeVisible();
      expect(
        screen.getByText(/Deine Leseposition bleibt bei 5/),
      ).toBeVisible();
    },
  );

  it.each(["Kapitel", "Personen"])(
    "%s: offers the passage of a relationship",
    async (tab) => {
      await openView(tab);
      if (tab === "Personen") {
        fireEvent.click(await section(/^Beziehungen zwischen Personen/));
      }
      const relationship = (
        await screen.findByText("Liora trusts Mara")
      ).closest("li")!;

      expect(relationship).toHaveTextContent("Position 5");
      fireEvent.click(
        within(relationship).getByRole("button", { name: "Zur Stelle im Buch" }),
      );

      expect(await screen.findByText("Paragraph 4.")).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Zurück zur Leseposition" }),
      ).toBeVisible();
    },
  );

  it("retries loading the events after a failure", async () => {
    vi.mocked(api.getBookRecap).mockRejectedValueOnce(new Error("offline"));
    await openView("Ereignisse");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      translations.de.notesLoadFailed,
    );
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));

    expect(await screen.findByText("Liora meets Mara.", { exact: false })).toBeVisible();
    await waitFor(() =>
      expect(screen.queryByRole("alert")).not.toBeInTheDocument(),
    );
  });

  it("announces that the events are loading", async () => {
    vi.mocked(api.getBookRecap).mockReturnValue(new Promise(() => {}));
    await openView("Ereignisse");

    expect(
      screen.getByText(translations.de.loadingRecap),
    ).toHaveAttribute("role", "status");
  });
});

describe("Summary-first notes", () => {
  const chapterZeroSummary = (text: string): api.Summary => ({
    text,
    position: 2,
    chapter_id: "chapter-0",
    chapter_index: 0,
    chapter_title: "Chapter 0",
  });

  async function search(term: string) {
    await openView("Lesen");
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(
      screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }),
      { target: { value: term } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
  }

  it("persons: shows the summary first, new facts, and the evidence on demand", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        ...liora,
        aliases: [],
        summaries: [chapterZeroSummary("Liora travels alone. She carries a key.")],
      },
      { ...mara, aliases: [], summaries: [] },
    ]);
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      ...overview,
      chapters: [
        overview.chapters[0],
        {
          ...overview.chapters[1],
          facts: [
            ...overview.chapters[1].facts,
            fact("fact-3", "Liora opens the door.", 4, liora),
          ],
        },
      ],
    });
    await openView("Personen");

    // The collapsed list previews the first sentence.
    expect(await screen.findByText("Liora travels alone.")).toBeVisible();
    fireEvent.click(await section(/^Liora/));

    expect(screen.getByText("Liora travels alone. She carries a key.")).toBeVisible();
    expect(screen.getByText("Stand: Ende von Chapter 0")).toBeVisible();
    expect(screen.getByText("Neu seit der Zusammenfassung")).toBeVisible();
    // New facts are listed directly and again, collapsed, with all the evidence.
    const [newFact, evidenceCopy] = screen.getAllByText("Liora opens the door.");
    expect(newFact).toBeVisible();
    expect(evidenceCopy).not.toBeVisible();
    expect(screen.getByText("Liora finds a key.")).not.toBeVisible();

    fireEvent.click(screen.getByText("Textbelege anzeigen (2)"));

    expect(screen.getByText("Liora finds a key.")).toBeVisible();
  });

  it("persons: keeps the fact list for a person without a summary", async () => {
    await openView("Personen");
    fireEvent.click(await section(/^Mara/));

    expect(screen.getByText("Mara keeps watch.")).toBeVisible();
    expect(screen.queryByText(/Textbelege anzeigen/)).not.toBeInTheDocument();
  });

  it("events: shows the story so far, then the events since", async () => {
    vi.mocked(api.getBookRecap).mockResolvedValue({
      ...recap,
      story_summaries: [chapterZeroSummary("Liora left her home.")],
    });
    await openView("Ereignisse");

    expect(await screen.findByText("Liora left her home.")).toBeVisible();
    expect(screen.getByText("Neu seit der Zusammenfassung")).toBeVisible();
    expect(screen.getAllByText("Liora meets Mara.", { exact: false })[0]).toBeVisible();
    expect(screen.getAllByText("Liora opens the door.", { exact: false })[0]).toBeVisible();
    expect(screen.queryByText("Liora leaves home.", { exact: false })).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Textbelege anzeigen (3)"));
    fireEvent.click(await section(/^Chapter 0/));

    expect(screen.getByText("Liora leaves home.", { exact: false })).toBeVisible();
  });

  it("events: lists the summary of each completed chapter, latest open", async () => {
    vi.mocked(api.getBookRecap).mockResolvedValue({
      ...recap,
      story_summaries: [chapterZeroSummary("Liora left her home.")],
      chapter_summaries: [
        chapterZeroSummary("Liora packs and leaves the village."),
        {
          text: "Liora reaches the city and meets Mara.",
          position: 4,
          chapter_id: "chapter-1",
          chapter_index: 1,
          chapter_title: null,
        },
      ],
    });
    await openView("Ereignisse");

    const chapters = await screen.findByRole("region", { name: "Kapitelzusammenfassungen" });
    expect(within(chapters).getByText("Liora reaches the city and meets Mara.")).toBeVisible();
    expect(
      screen.queryByText("Liora packs and leaves the village."),
    ).not.toBeInTheDocument();

    fireEvent.click(within(chapters).getByRole("button", { name: /^Chapter 0/ }));

    expect(screen.getByText("Liora packs and leaves the village.")).toBeVisible();
  });

  it("chapters: shows the chapter summary first and collapses its entries", async () => {
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      ...overview,
      chapters: [
        overview.chapters[0],
        { ...overview.chapters[1], summary: "Mara guards the city gate." },
      ],
    });
    await openView("Kapitel");

    expect(await screen.findByText("Mara guards the city gate.")).toBeVisible();
    expect(screen.getByText("Mara keeps watch.")).not.toBeVisible();
    expect(screen.getByText("Liora trusts Mara")).not.toBeVisible();

    fireEvent.click(screen.getByText("Alle Einträge anzeigen (2)"));

    expect(screen.getByText("Mara keeps watch.")).toBeVisible();
    expect(screen.getByText("Liora trusts Mara")).toBeVisible();
    expect(screen.getByText("Excerpt 3.")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Alle Einträge anzeigen (2)"));

    expect(screen.getByText("Mara keeps watch.")).not.toBeVisible();
  });

  it("chapters: lists the entries directly for a chapter without a summary", async () => {
    await openView("Kapitel");

    expect(await screen.findByText("Mara keeps watch.")).toBeVisible();
    expect(screen.queryByText(/Alle Einträge anzeigen/)).not.toBeInTheDocument();
  });

  it("chapters: names the collapsed entries in English", async () => {
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      ...overview,
      chapters: [{ ...overview.chapters[1], summary: "Mara guards the city gate." }],
    });
    await openView("Chapters", "en");

    expect(await screen.findByText("Show all entries (2)")).toBeVisible();
  });

  it("lookup: labels the summary of an earlier volume and hides the facts", async () => {
    const earlier = { book_id: "book-0", book_title: "Band Eins", series_volume: 1 };
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
      query: "Liora",
      position: 4,
      matches: [
        {
          entity: liora,
          aliases: [],
          summaries: [
            { ...chapterZeroSummary("Liora grew up in the north."), ...earlier },
            chapterZeroSummary("Liora found a key."),
          ],
          facts: [
            {
              ...fact("fact-1", "Liora finds a key.", 1, liora),
              chapter_id: "chapter-0",
              chapter_index: 0,
              chapter_title: "Chapter 0",
            },
          ],
          relationships: [],
        },
      ],
    });
    await search("Liora");

    const earlierSummary = (await screen.findByText("Liora grew up in the north.")).closest(
      ".summary",
    )!;
    expect(earlierSummary).toHaveTextContent("Band 1 (Band Eins)");
    expect(screen.getByText("Liora found a key.")).toBeVisible();
    expect(screen.getByText("Seitdem nichts Neues.")).toBeVisible();
    expect(screen.getByText("Liora finds a key.")).not.toBeVisible();
  });
});
