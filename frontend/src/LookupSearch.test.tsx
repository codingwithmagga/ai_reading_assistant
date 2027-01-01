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

beforeEach(() => {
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
  vi.spyOn(api, "getBookEntities").mockResolvedValue([
    { ...liora, aliases: [{ alias: "the traveler", first_position: 1 }], summaries: [] },
    {
      id: "entity-2",
      type: "place",
      canonical_name: "Harbor",
      first_position: 1,
      aliases: [],
      summaries: [],
    },
  ]);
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
      matches: [{ entity: liora, aliases: [], summaries: [], facts: [], relationships: [] }],
    }),
  );
});

afterEach(() => {
  cleanup();
  window.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
});

async function openReader(language: Language = "de") {
  render(<Reader book={book} copy={translations[language]} onBack={() => {}} onBookChange={() => {}} />);
  await screen.findByText("Paragraph 2.");
  await waitFor(() => expect(api.getBookEntities).toHaveBeenCalled());
}

function openLookup(name = "Nachschlagen") {
  fireEvent.click(screen.getByRole("button", { name }));
}

function searchField(name = "Figur, Ort oder Begriff") {
  return screen.getByRole("combobox", { name });
}

function type(value: string) {
  act(() => searchField().focus());
  fireEvent.change(searchField(), { target: { value } });
}

function suggestions() {
  return within(screen.getByRole("listbox"))
    .getAllByRole("option")
    .map((option) => option.textContent);
}

async function chooseSuggestion(name: RegExp) {
  act(() => searchField().focus());
  fireEvent.keyDown(searchField(), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name }));
}

function selectParagraph(position: number) {
  const range = document.createRange();
  range.selectNodeContents(screen.getByText(`Paragraph ${position}.`));
  window.getSelection()?.removeAllRanges();
  window.getSelection()?.addRange(range);
  fireEvent.mouseUp(screen.getByLabelText("Buchtext"));
}

function search() {
  fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
}

function expectOnlyLookup(query: string, position: number) {
  expect(api.lookupBookEntity).toHaveBeenCalledTimes(1);
  expect(api.lookupBookEntity).toHaveBeenCalledWith(book.id, query, position);
}

describe("Lookup search field", () => {
  it("replaces the type filter and entry selection with one field", async () => {
    await openReader();
    openLookup();

    const dialog = screen.getByRole("dialog");

    expect(within(dialog).getAllByRole("combobox")).toEqual([searchField()]);
    expect(screen.queryByLabelText("Eintragstyp")).not.toBeInTheDocument();
  });

  it("suggests known names and aliases with their type", async () => {
    await openReader();
    openLookup();
    act(() => searchField().focus());
    fireEvent.keyDown(searchField(), { key: "ArrowDown" });

    await screen.findByRole("option", { name: /Liora/ });

    expect(suggestions()).toEqual([
      "LioraPerson",
      "the travelerPerson",
      "HarborOrt",
    ]);
    expect(api.getBookEntities).toHaveBeenCalledWith(book.id, 2);
  });

  it("narrows the suggestions while typing", async () => {
    await openReader();
    openLookup();

    type("trav");

    await screen.findByRole("option", { name: /traveler/ });
    expect(suggestions()).toEqual(["the travelerPerson"]);
  });

  it("lists minor entries last under their own heading and still searches them", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        id: "entity-3",
        type: "object",
        canonical_name: "Alarm clock",
        first_position: 0,
        aliases: [],
        summaries: [],
        minor: true,
      },
      { ...liora, aliases: [], summaries: [], minor: false },
    ]);
    await openReader();
    openLookup();
    act(() => searchField().focus());
    fireEvent.keyDown(searchField(), { key: "ArrowDown" });

    const minorOption = await screen.findByRole("option", { name: /Alarm clock/ });
    expect(suggestions()).toEqual(["LioraPerson", "Alarm clockGegenstand"]);
    const heading = screen.getByText("Weitere Einträge");
    expect(heading.compareDocumentPosition(minorOption)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(
      heading.compareDocumentPosition(screen.getByRole("option", { name: /Liora/ })),
    ).toBe(Node.DOCUMENT_POSITION_PRECEDING);

    fireEvent.click(minorOption);

    await screen.findByRole("heading", { name: "Liora" });
    expectOnlyLookup("Alarm clock", 2);
  });

  it("searches as soon as a suggestion is chosen, also a second time", async () => {
    await openReader();
    openLookup();

    await chooseSuggestion(/traveler/);

    expect(searchField()).toHaveValue("the traveler");
    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expectOnlyLookup("the traveler", 2);

    fireEvent.click(screen.getByRole("button", { name: "Suche leeren" }));
    expect(searchField()).toHaveValue("");
    await chooseSuggestion(/traveler/);
    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expect(api.lookupBookEntity).toHaveBeenCalledTimes(2);
  });

  it("searches free text on submit", async () => {
    await openReader();
    openLookup();
    type("Marta");

    search();

    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expect(searchField()).toHaveValue("Marta");
    expectOnlyLookup("Marta", 2);
  });

  it("uses the notes position for a suggestion chosen after a text selection", async () => {
    // Suggestions are narrowed by the selected text.
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        id: "entity-2",
        type: "place",
        canonical_name: "Paragraph 4. Inn",
        first_position: 1,
        aliases: [],
        summaries: [],
      },
    ]);
    await openReader();
    selectParagraph(4);
    openLookup();

    await chooseSuggestion(/Inn/);

    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expectOnlyLookup("Paragraph 4. Inn", 2);
  });

  it("is labelled in English", async () => {
    await openReader("en");

    openLookup("Look up");

    expect(searchField("Character, place, or concept")).toBeInTheDocument();
  });
});

describe("Lookup of selected text", () => {
  // Visible text below the reading position may be looked up while reading.
  it("uses the position of the selected paragraph while reading", async () => {
    await openReader();
    selectParagraph(4);
    openLookup();

    search();

    await screen.findByRole("heading", { name: "Liora" });
    expectOnlyLookup("Paragraph 4.", 4);
  });

  // A source visit shows other text, which must not reveal later notes.
  it.each([
    { selected: 4, used: 2 },
    { selected: 0, used: 0 },
  ])(
    "searches up to position $used for paragraph $selected during a source visit",
    async ({ selected, used }) => {
      await openReader();
      fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
      fireEvent.click(await screen.findByText("Textbeleg"));
      fireEvent.click(
        screen.getByRole("button", { name: "Zur Stelle im Buch" }),
      );
      await screen.findByText("Paragraph 4.");

      selectParagraph(selected);
      openLookup();
      search();

      await screen.findByRole("heading", { name: "Liora" });
      expectOnlyLookup(`Paragraph ${selected}.`, used);
    },
  );
});
