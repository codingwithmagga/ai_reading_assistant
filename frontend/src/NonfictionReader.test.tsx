import { useState } from "react";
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

const guide: api.Book = {
  id: "guide",
  title: "Orvik in Practice",
  author: null,
  language: "de",
  created_at: "2026-11-10T00:00:00Z",
  status: "ready",
  series_id: null,
  series_name: null,
  series_volume: null,
  kind: "nonfiction",
  subject: "programming",
  whole_book_lookup: false,
  source_hash: "hash",
};
const novel: api.Book = { ...guide, kind: "fiction", subject: null };

const READING_POSITION = 1;
const LAST_POSITION = 5;

const chapters = [0, 1].map((index) => ({
  id: `chapter-${index}`,
  book_id: guide.id,
  index,
  title: `Chapter ${index}`,
  start_position: index * 3,
  end_position: index * 3 + 2,
}));

function entity(
  id: string,
  type: api.EntityType,
  name: string,
  summary?: string,
): api.EntityListItem {
  return {
    id,
    type,
    canonical_name: name,
    first_position: 0,
    aliases: [],
    summaries: summary
      ? [
          {
            text: summary,
            position: 0,
            chapter_id: "chapter-0",
            chapter_index: 0,
            chapter_title: "Chapter 0",
          },
        ]
      : [],
  };
}

const slot = entity("slot", "term", "Slot", "A slot holds one value. Slots are typed.");
const binder = entity("binder", "tool", "binder");
const ada = entity("ada", "person", "Ada Quill");
const guild = entity("guild", "group", "Orvik Guild");
const paper = entity("paper", "work", "On Slots");

function overviewAt(position: number): api.ChapterOverviewResponse {
  return {
    position,
    chapters: [
      {
        ...chapters[0],
        summary: "The chapter introduces slots.",
        key_points: ["Slots are typed.", "Bind late."],
        facts: [
          {
            id: "fact-binder",
            text: "The binder connects slots. It runs last.",
            kind: "definition",
            position: 1,
            source_excerpt: "The binder connects slots.",
            entity: binder,
          },
        ],
        relationships: [
          { id: "rel-1", entity_a: binder, entity_b: slot, label: "fills", position: 1 },
        ],
      },
    ],
  };
}

beforeEach(() => {
  window.localStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: guide.id,
    current_position: READING_POSITION,
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    ...chapters[0],
    paragraphs: [0, 1, 2].map((position) => ({
      id: `p${position}`,
      chapter_id: "chapter-0",
      position,
      text: `Paragraph ${position}.`,
    })),
  });
  vi.spyOn(api, "getEntityLinks").mockResolvedValue([]);
  vi.spyOn(api, "getMergeSuggestions").mockResolvedValue([]);
  vi.spyOn(api, "getBookEntities").mockResolvedValue([slot, ada, guild, paper, binder]);
  vi.spyOn(api, "getChapterOverview").mockImplementation((_, position) =>
    Promise.resolve(overviewAt(position)),
  );
  vi.spyOn(api, "getBookRecap").mockImplementation((_, position) =>
    Promise.resolve({
      position,
      events: [],
      characters: [],
      chapter_summaries: [],
      story_summaries: [{ ...slot.summaries[0], text: "So far the book covers slots." }],
    }),
  );
  vi.spyOn(api, "lookupBookEntity").mockImplementation((_, query, position) =>
    Promise.resolve({ query, position, matches: [] }),
  );
  vi.spyOn(api, "updateWholeBookLookup").mockImplementation((_, enabled) =>
    Promise.resolve({ ...guide, whole_book_lookup: enabled }),
  );
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** Keeps the changed book, as the app does. */
function Host({ initial, language }: { initial: api.Book; language: Language }) {
  const [book, setBook] = useState(initial);
  return (
    <Reader
      book={book}
      copy={translations[language]}
      onBack={() => {}}
      onBookChange={setBook}
    />
  );
}

async function openReader(book: api.Book = guide, language: Language = "de") {
  render(<Host initial={book} language={language} />);
  await screen.findByText("Paragraph 0.");
}

function openView(name: string) {
  fireEvent.click(screen.getByRole("tab", { name }));
}

function sectionTitles() {
  return screen
    .getAllByRole("heading", { level: 2 })
    .map((heading) => heading.querySelector("h2 .MuiTypography-h6")?.textContent);
}

async function switchWholeBook() {
  fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
  fireEvent.click(await screen.findByRole("switch", { name: "Ganzes Buch nachschlagen" }));
}

describe("views per kind of book", () => {
  it.each([
    ["de", guide, ["Lesen", "Kapitel", "Glossar", "Personen & Organisationen"]],
    ["en", guide, ["Read", "Chapters", "Glossary", "People & organizations"]],
    ["de", novel, ["Lesen", "Kapitel", "Personen", "Ereignisse"]],
  ] as const)("shows the tabs in %s", async (language, book, tabs) => {
    await openReader(book, language);

    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(tabs);
  });

  it("lists people and organizations together with their type", async () => {
    await openReader();
    openView("Personen & Organisationen");

    expect(await screen.findByText("Ada Quill")).toBeInTheDocument();
    expect(screen.getByText("Orvik Guild")).toBeInTheDocument();
    expect(screen.getByText(/^Organisation · /)).toBeInTheDocument();
    expect(screen.queryByText("Slot")).not.toBeInTheDocument();
  });

  it("keeps groups out of the persons view of a novel", async () => {
    await openReader(novel);
    openView("Personen");

    expect(await screen.findByText("Ada Quill")).toBeInTheDocument();
    expect(screen.queryByText("Orvik Guild")).not.toBeInTheDocument();
  });
});

describe("glossary", () => {
  it("lists terms and tools alphabetically with their definition", async () => {
    await openReader();
    openView("Glossar");

    await screen.findByText("Slot");
    expect(sectionTitles()).toEqual(["binder", "Slot"]);
    expect(screen.getByText("A slot holds one value.")).toBeInTheDocument();
    // Without a summary the recorded definition explains the entry.
    expect(screen.getByText("The binder connects slots.")).toBeInTheDocument();
    expect(screen.getByText(/^Werkzeug · /)).toBeInTheDocument();
  });

  it("expands an entry to its full summary and related terms", async () => {
    await openReader();
    openView("Glossar");

    fireEvent.click(await screen.findByRole("button", { name: /^Slot/ }));

    expect(
      await screen.findByText("A slot holds one value. Slots are typed."),
    ).toBeInTheDocument();
    expect(screen.getByText("binder fills Slot")).toBeInTheDocument();
  });

  it.each([
    ["leaves the section out of a glossary entry", guide, "Glossar", /^Slot/, 0],
    ["still says so for a novel", novel, "Personen", /^Ada Quill/, 1],
  ] as const)("without news since the summary %s", async (_, book, view, entry, count) => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      slot,
      { ...ada, summaries: slot.summaries },
    ]);
    await openReader(book);
    openView(view);

    fireEvent.click(await screen.findByRole("button", { name: entry }));

    await screen.findByText("Stand: Ende von Chapter 0");
    expect(screen.queryAllByText("Neu seit der Zusammenfassung")).toHaveLength(count);
    expect(screen.queryAllByText("Seitdem nichts Neues.")).toHaveLength(count);
  });

  it("keeps the notes learned since the summary", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      { ...binder, summaries: slot.summaries },
    ]);
    await openReader();
    openView("Glossar");

    fireEvent.click(await screen.findByRole("button", { name: /^binder/ }));

    expect(await screen.findByText("Neu seit der Zusammenfassung")).toBeInTheDocument();
  });

  it("shows the images of the facts once, with their caption", async () => {
    const image = {
      position: 1,
      segments: [
        { text: "Two boxes", image_id: "boxes", width: 800, height: 600 },
        { text: "Fig. 1: A binder", caption: true },
      ],
    };
    const overview = overviewAt(1);
    const [fact] = overview.chapters[0].facts;
    overview.chapters[0].facts = [
      { ...fact, image: { ...image, position: 2, segments: [{ text: "Later", image_id: "b" }] } },
      { ...fact, id: "fact-2", image },
      { ...fact, id: "fact-3", image },
      { ...fact, id: "fact-4", image: null },
    ];
    vi.mocked(api.getChapterOverview).mockResolvedValue(overview);
    await openReader();
    openView("Glossar");

    fireEvent.click(await screen.findByRole("button", { name: /^binder/ }));

    await screen.findByRole("heading", { name: "Abbildungen" });
    const images = screen.getAllByRole("img");
    expect(images.map((item) => item.getAttribute("alt"))).toEqual(["Two boxes", "Later"]);
    expect(images[0]).toHaveAttribute("src", "/api/books/guide/images/boxes");
    expect(screen.getByText("Fig. 1: A binder").closest("figure")).toContainElement(images[0]);
  });

  it("shows an image of the summary at its place and not again below", async () => {
    const boxes = {
      position: 1,
      segments: [{ text: "Two boxes", image_id: "boxes" }],
    };
    const [summary] = slot.summaries;
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        ...binder,
        summaries: [
          {
            ...summary,
            text: "Slots [[Bild:1]] connect. They hold.\n\nThe end. [[Bild:9]]",
            images: [boxes],
          },
        ],
      },
    ]);
    const overview = overviewAt(1);
    overview.chapters[0].facts[0].image = boxes;
    vi.mocked(api.getChapterOverview).mockResolvedValue(overview);
    await openReader();
    openView("Glossar");

    const entry = await screen.findByRole("button", { name: /^binder/ });
    expect(within(entry).getByText("Slots connect.")).toBeInTheDocument();
    fireEvent.click(entry);

    const image = await screen.findByRole("img", { name: "Two boxes" });
    const paragraph = screen.getByText("Slots connect. They hold.");
    expect(paragraph.nextElementSibling).toContainElement(image);
    expect(screen.getByText("The end.")).toBeInTheDocument();
    expect(screen.queryByText(/Bild:/)).not.toBeInTheDocument();
    expect(screen.queryByText("Abbildungen")).not.toBeInTheDocument();
  });

  it("has no section for images when no fact has one", async () => {
    await openReader();
    openView("Glossar");

    fireEvent.click(await screen.findByRole("button", { name: /^binder/ }));

    await screen.findByText("Bekannte Fakten");
    expect(screen.queryByText("Abbildungen")).not.toBeInTheDocument();
  });

  it("shows the images of a lookup, also from an earlier volume", async () => {
    vi.mocked(api.lookupBookEntity).mockResolvedValue({
      query: "Slot",
      position: 1,
      matches: [
        {
          entity: slot,
          aliases: [],
          summaries: [],
          relationships: [],
          facts: [
            {
              id: "fact",
              text: "A slot is typed.",
              kind: "definition",
              position: 0,
              chapter_id: "old",
              chapter_index: 0,
              chapter_title: null,
              source_excerpt: "typed",
              book_id: "volume-1",
              book_title: "Basics",
              series_volume: 1,
              image: { position: 0, segments: [{ text: "A slot", image_id: "slot" }] },
            },
          ],
        },
      ],
    });
    await openReader();
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(await screen.findByLabelText("Begriff, Werkzeug oder Person"), {
      target: { value: "Slot" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    const image = await screen.findByRole("img", { name: "A slot" });
    expect(image).toHaveAttribute("src", "/api/books/volume-1/images/slot");
    expect(image.closest("figure")).toHaveTextContent("(Band 1 (Basics))");
  });

  it("says so when nothing has been explained yet", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([ada]);
    vi.mocked(api.getChapterOverview).mockResolvedValue({ position: 1, chapters: [] });
    await openReader();
    openView("Glossar");

    expect(
      await screen.findByText("Bis zu dieser Position enthält das Glossar keine Einträge."),
    ).toBeInTheDocument();
  });
});

describe("chapters of a non-fiction book", () => {
  it("shows the running overview, the summary, and the key takeaways", async () => {
    await openReader();
    openView("Kapitel");

    const covered = await screen.findByRole("region", { name: "Bisher behandelt" });
    expect(within(covered).getByText("So far the book covers slots.")).toBeInTheDocument();
    expect(screen.getByText("The chapter introduces slots.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Kernaussagen" })).toBeInTheDocument();
    expect(screen.getByText("Bind late.").tagName).toBe("LI");
    expect(api.getBookRecap).toHaveBeenCalledWith(guide.id, READING_POSITION);
  });

  it("offers a retry when the running overview fails", async () => {
    vi.mocked(api.getBookRecap).mockRejectedValueOnce(new Error("offline"));
    await openReader();
    openView("Kapitel");

    fireEvent.click(await screen.findByRole("button", { name: "Erneut versuchen" }));

    expect(await screen.findByText("So far the book covers slots.")).toBeInTheDocument();
  });

  it("does not load it for a novel", async () => {
    await openReader(novel);
    openView("Kapitel");

    await screen.findByText("The chapter introduces slots.");
    expect(api.getBookRecap).not.toHaveBeenCalled();
  });
});

describe("whole-book lookup", () => {
  it("is off by default and not offered for a novel", async () => {
    await openReader(novel);
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));

    await screen.findByLabelText("Figur, Ort oder Begriff");
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    cleanup();

    await openReader();
    await waitFor(() =>
      expect(api.getBookEntities).toHaveBeenLastCalledWith(guide.id, READING_POSITION),
    );
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));
    expect(await screen.findByRole("switch")).not.toBeChecked();
  });

  it("stores the choice and then loads and searches the whole book", async () => {
    await openReader();
    await switchWholeBook();

    expect(api.updateWholeBookLookup).toHaveBeenCalledWith(guide.id, true);
    await waitFor(() =>
      expect(api.getChapterOverview).toHaveBeenLastCalledWith(guide.id, LAST_POSITION),
    );
    expect(screen.getByRole("switch")).toBeChecked();
    expect(screen.getByText("Ganzes Buch")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Begriff, Werkzeug oder Person"), {
      target: { value: "Slot" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
    await waitFor(() =>
      expect(api.lookupBookEntity).toHaveBeenCalledWith(guide.id, "Slot", LAST_POSITION),
    );
  });

  it("searches selected text in the whole book", async () => {
    await openReader({ ...guide, whole_book_lookup: true });
    const range = document.createRange();
    range.selectNodeContents(screen.getByText("Paragraph 0."));
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);
    fireEvent.mouseUp(screen.getByLabelText("Buchtext"));
    fireEvent.click(screen.getByRole("button", { name: "Nachschlagen" }));

    fireEvent.click(await screen.findByRole("button", { name: "Suchen" }));

    await waitFor(() =>
      expect(api.lookupBookEntity).toHaveBeenCalledWith(
        guide.id,
        "Paragraph 0.",
        LAST_POSITION,
      ),
    );
    expect(screen.queryByText(/Markierter Text wird an Position/)).not.toBeInTheDocument();
  });

  it("returns to the reading position from the header", async () => {
    await openReader({ ...guide, whole_book_lookup: true });

    fireEvent.click(screen.getByRole("button", { name: "Reader-Position verwenden" }));

    expect(api.updateWholeBookLookup).toHaveBeenCalledWith(guide.id, false);
    await waitFor(() =>
      expect(api.getBookEntities).toHaveBeenLastCalledWith(guide.id, READING_POSITION),
    );
  });

  it("gives way to a manually chosen position", async () => {
    await openReader({ ...guide, whole_book_lookup: true });
    fireEvent.click(screen.getByRole("button", { name: "Ganzes Buch" }));
    fireEvent.change(await screen.findByLabelText("Kapitel für Notizen"), {
      target: { value: "chapter-1" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Position übernehmen" }));

    expect(api.updateWholeBookLookup).toHaveBeenCalledWith(guide.id, false);
    await waitFor(() =>
      expect(api.getBookEntities).toHaveBeenLastCalledWith(guide.id, 3),
    );
  });

  it("keeps the reading position when the backend refuses", async () => {
    vi.mocked(api.updateWholeBookLookup).mockRejectedValue(
      new api.ApiError("backend text", "whole_book_lookup_not_allowed"),
    );
    await openReader();
    await switchWholeBook();

    expect(
      await screen.findByText(/Nur Sachbücher lassen sich im ganzen Buch nachschlagen/),
    ).toBeInTheDocument();
    expect(screen.getByRole("switch")).not.toBeChecked();
    expect(api.getBookEntities).not.toHaveBeenCalledWith(guide.id, LAST_POSITION);
  });
});
