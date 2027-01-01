import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "./api";
import { translations } from "./i18n";
import { Reader } from "./Reader";

const seriesBook: api.Book = {
  id: "book-2",
  title: "Band Zwei",
  author: null,
  language: "de",
  created_at: "2026-11-10T00:00:00Z",
  status: "parsed",
  series_id: "series-1",
  series_name: "Die Saga",
  series_volume: 2,
  kind: "fiction",
  subject: null,
  whole_book_lookup: false,
  source_hash: "hash",
};

const chapter = {
  id: "chapter-0",
  book_id: seriesBook.id,
  index: 0,
  title: "Kapitel 1",
  start_position: 0,
  end_position: 2,
};

const earlierLabel = { book_id: "book-1", book_title: "Band Eins", series_volume: 1 };
const lioraOne: api.LookupEntitySummary = {
  id: "liora-1",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
  ...earlierLabel,
};
const lioraTwo: api.LookupEntitySummary = {
  id: "liora-2",
  type: "person",
  canonical_name: "Liora",
  first_position: 0,
};
const mara: api.LookupEntitySummary = {
  id: "mara-1",
  type: "person",
  canonical_name: "Mara",
  first_position: 1,
  ...earlierLabel,
};
const fremde: api.LookupEntitySummary = {
  id: "fremde-2",
  type: "person",
  canonical_name: "Die Fremde",
  first_position: 1,
};

function entry(members: api.LookupEntitySummary[]): api.EntityListItem {
  return { ...members[0], aliases: [], summaries: [], members };
}

const hafenOne: api.LookupEntitySummary = {
  id: "hafen-1",
  type: "place",
  canonical_name: "Hafen",
  first_position: 0,
  ...earlierLabel,
};
const kai: api.LookupEntitySummary = {
  id: "kai-2",
  type: "place",
  canonical_name: "Die Kaimauer",
  first_position: 0,
};

const linkedEntries = [
  entry([lioraOne, lioraTwo]),
  entry([mara]),
  entry([fremde]),
  entry([hafenOne]),
  entry([kai]),
];

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "getChapters").mockResolvedValue([chapter]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: seriesBook.id,
    current_position: 2,
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    ...chapter,
    paragraphs: [0, 1, 2].map((position) => ({
      id: `paragraph-${position}`,
      chapter_id: chapter.id,
      position,
      text: `Absatz ${position}.`,
    })),
  });
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: seriesBook.id,
    current_position: 2,
  });
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({ position: 2, chapters: [] });
  vi.spyOn(api, "getBookEntities").mockResolvedValue(linkedEntries);
  vi.spyOn(api, "getEntityLinks").mockResolvedValue([]);
  vi.spyOn(api, "getMergeSuggestions").mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

async function openPerson(name: RegExp, book: api.Book = seriesBook) {
  render(<Reader book={book} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);
  fireEvent.click(await screen.findByRole("tab", { name: "Personen" }));
  const header = await screen.findByRole("button", { name });
  fireEvent.click(header);
  return header.closest("section") ?? document.body;
}

describe("Entries across volumes", () => {
  it("shows the linked members and detaches one at the notes position", async () => {
    const detach = vi.spyOn(api, "detachEntry").mockResolvedValue([]);
    const person = within(await openPerson(/^Liora/));

    expect(person.getByText("Einträge aus der Reihe")).toBeVisible();
    expect(person.getByText("Liora (Band 1 (Band Eins))", { exact: false })).toBeVisible();
    expect(person.getByText("Liora (dieser Band)", { exact: false })).toBeVisible();

    fireEvent.click(person.getByRole("button", { name: "Liora (dieser Band) abtrennen" }));

    await waitFor(() => expect(detach).toHaveBeenCalledWith("book-2", "liora-2", 2));
    // The notes and corrections are loaded again.
    await waitFor(() => expect(api.getBookEntities).toHaveBeenCalledTimes(2));
    expect(api.getEntityLinks).toHaveBeenCalledTimes(2);
  });

  it("merges with an entry of another volume only", async () => {
    const merge = vi.spyOn(api, "mergeEntries").mockResolvedValue([]);
    const person = within(await openPerson(/^Die Fremde/));
    const select = person.getByLabelText("Zusammenführen mit");

    // Liora also has an entry of this volume, so it cannot be merged with this one.
    expect(
      within(select).getAllByRole("option").map((option) => option.textContent),
    ).toEqual(["Eintrag wählen…", "Mara (Band 1 (Band Eins))"]);
    expect(person.getByRole("button", { name: "Zusammenführen" })).toBeDisabled();

    fireEvent.change(select, { target: { value: "mara-1" } });
    fireEvent.click(person.getByRole("button", { name: "Zusammenführen" }));

    await waitFor(() => expect(merge).toHaveBeenCalledWith("book-2", "fremde-2", "mara-1", 2));
  });

  it("lists the corrections of an entry and undoes one", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      entry([lioraOne]),
      entry([lioraTwo]),
      entry([mara, fremde]),
    ]);
    vi.mocked(api.getEntityLinks).mockResolvedValue([
      { id: "split-1", kind: "split", entity_a: lioraOne, entity_b: lioraTwo, position: null },
      { id: "merge-1", kind: "merge", entity_a: mara, entity_b: fremde, position: null },
    ]);
    const undo = vi.spyOn(api, "deleteEntityLink").mockResolvedValue();
    const person = within(await openPerson(/^Mara/));

    const text = "Zusammengeführt: Mara (Band 1 (Band Eins)) und Die Fremde (dieser Band)";
    expect(await person.findByText(text, { exact: false })).toBeVisible();
    expect(person.queryByText(/^Getrennt/)).not.toBeInTheDocument();

    fireEvent.click(person.getByRole("button", { name: `Rückgängig machen – ${text}` }));

    await waitFor(() => expect(undo).toHaveBeenCalledWith("book-2", "merge-1", 2));
  });

  it("shows a failed correction with its reason", async () => {
    vi.spyOn(api, "detachEntry").mockRejectedValue(
      new api.ApiError("", "entity_link_not_linked"),
    );
    const person = within(await openPerson(/^Liora/));

    fireEvent.click(person.getByRole("button", { name: "Liora (dieser Band) abtrennen" }));

    expect(
      await screen.findByText(
        "Der Eintrag konnte nicht abgetrennt werden. Der Eintrag ist mit keinem anderen verknüpft.",
      ),
    ).toBeVisible();
  });

});

describe("Entries the extraction merged within a book", () => {
  const book: api.Book = {
    ...seriesBook,
    series_id: null,
    series_name: null,
    series_volume: null,
  };
  const dursley: api.LookupEntitySummary = {
    id: "dursley",
    type: "person",
    canonical_name: "Mr Dursley",
    first_position: 0,
  };
  const vernon: api.LookupEntitySummary = {
    id: "vernon",
    type: "person",
    canonical_name: "Onkel Vernon",
    first_position: 1,
  };
  const merged = {
    id: "merge-1",
    kind: "merge" as const,
    entity_a: dursley,
    entity_b: vernon,
    position: 1,
  };

  it("shows the merge with its position and detaches a member", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([entry([dursley, vernon]), entry([mara])]);
    vi.mocked(api.getEntityLinks).mockResolvedValue([merged]);
    const detach = vi.spyOn(api, "detachEntry").mockResolvedValue([]);
    const person = within(await openPerson(/^Mr Dursley/, book));

    expect(person.getByText("Zusammengeführte Einträge")).toBeVisible();
    expect(
      await person.findByText("Ab Position 2 zusammengeführt: Mr Dursley und Onkel Vernon", {
        exact: false,
      }),
    ).toBeVisible();
    expect(person.queryByText(/dieser Band/)).not.toBeInTheDocument();
    // Entries of one book are merged only where this is suggested.
    expect(person.queryByLabelText("Zusammenführen mit")).not.toBeInTheDocument();

    fireEvent.click(person.getByRole("button", { name: "Onkel Vernon abtrennen" }));

    await waitFor(() => expect(detach).toHaveBeenCalledWith("book-2", "vernon", 2));
  });

  it("keeps a split entry undoable and shows nothing for entries without links", async () => {
    vi.mocked(api.getBookEntities).mockResolvedValue([
      entry([dursley]),
      entry([vernon]),
      entry([mara]),
    ]);
    vi.mocked(api.getEntityLinks).mockResolvedValue([
      { ...merged, kind: "split", position: null },
    ]);
    const undo = vi.spyOn(api, "deleteEntityLink").mockResolvedValue();
    const person = within(await openPerson(/^Onkel Vernon/, book));

    const text = "Getrennt: Mr Dursley und Onkel Vernon";
    fireEvent.click(
      await person.findByRole("button", { name: `Rückgängig machen – ${text}` }),
    );

    await waitFor(() => expect(undo).toHaveBeenCalledWith("book-2", "merge-1", 2));
    cleanup();
    const other = within(await openPerson(/^Mara/, book));
    expect(other.queryByText("Zusammengeführte Einträge")).not.toBeInTheDocument();
    expect(other.queryByText("Einträge aus der Reihe")).not.toBeInTheDocument();
  });
});

describe("Entries that may be the same", () => {
  const book: api.Book = { ...seriesBook, series_id: null, series_name: null, series_volume: null };
  const konrad: api.LookupEntitySummary = { ...fremde, id: "konrad", canonical_name: "Konrad" };
  const seiler: api.LookupEntitySummary = {
    ...fremde, id: "seiler", canonical_name: "Konrad Seiler",
  };

  async function openPersons() {
    vi.mocked(api.getBookEntities).mockResolvedValue([entry([seiler]), entry([konrad])]);
    vi.mocked(api.getMergeSuggestions).mockResolvedValue([
      { entity_a: seiler, entity_b: konrad },
      // Not a person: belongs to the lookup, not to this list.
      { entity_a: kai, entity_b: hafenOne },
    ]);
    render(<Reader book={book} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);
    fireEvent.click(await screen.findByRole("tab", { name: "Personen" }));
    expect(await screen.findByRole("heading", { name: "Vielleicht doppelt" })).toBeVisible();
    expect(screen.queryByText(/Kaimauer/)).not.toBeInTheDocument();
  }

  it("merges a suggested pair at the notes position", async () => {
    const merge = vi.spyOn(api, "mergeEntries").mockResolvedValue([]);
    await openPersons();
    vi.mocked(api.getMergeSuggestions).mockResolvedValue([]);

    fireEvent.click(
      screen.getByRole("button", { name: "Zusammenführen: Konrad Seiler und Konrad" }),
    );

    await waitFor(() => expect(merge).toHaveBeenCalledWith("book-2", "seiler", "konrad", 2));
    await waitFor(() =>
      expect(screen.queryByText("Vielleicht doppelt")).not.toBeInTheDocument(),
    );
  });

  it("keeps a suggested pair apart and reports a failure", async () => {
    const keepApart = vi
      .spyOn(api, "keepEntriesApart")
      .mockRejectedValue(new api.ApiError("", "entity_link_same_entry"));
    await openPersons();

    fireEvent.click(
      screen.getByRole("button", { name: "Getrennt lassen: Konrad Seiler und Konrad" }),
    );

    await waitFor(() => expect(keepApart).toHaveBeenCalledWith("book-2", "seiler", "konrad", 2));
    expect(
      await screen.findByText(/Die Einträge konnten nicht getrennt gehalten werden\./),
    ).toBeVisible();
  });
});

describe("Entries of every type in the lookup", () => {
  function lookupMatch(position: number) {
    return {
      query: "Kaimauer",
      position,
      matches: [{ entity: kai, members: [kai], aliases: [], summaries: [], facts: [], relationships: [] }],
    };
  }

  async function searchKai() {
    render(<Reader book={seriesBook} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);
    await waitFor(() => expect(api.getBookEntities).toHaveBeenCalled());
    fireEvent.click(await screen.findByRole("button", { name: "Nachschlagen" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Figur, Ort oder Begriff" }), {
      target: { value: "Kaimauer" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
    return screen.findByRole("heading", { name: "Die Kaimauer" });
  }

  it("merges a place with a place of another volume and reloads the lookup", async () => {
    const lookup = vi
      .spyOn(api, "lookupBookEntity")
      .mockImplementation(async (_, __, position) => lookupMatch(position));
    const merge = vi.spyOn(api, "mergeEntries").mockResolvedValue([]);
    const result = within((await searchKai()).closest("article")!);
    const select = result.getByLabelText("Zusammenführen mit");

    // Only places are offered, never persons.
    expect(
      within(select).getAllByRole("option").map((option) => option.textContent),
    ).toEqual(["Eintrag wählen…", "Hafen (Band 1 (Band Eins))"]);

    fireEvent.change(select, { target: { value: "hafen-1" } });
    fireEvent.click(result.getByRole("button", { name: "Zusammenführen" }));

    await waitFor(() => expect(merge).toHaveBeenCalledWith("book-2", "kai-2", "hafen-1", 2));
    await waitFor(() => expect(lookup).toHaveBeenCalledTimes(2));
  });

  it("shows a suggested merge of the found entry", async () => {
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue(lookupMatch(2));
    vi.mocked(api.getMergeSuggestions).mockResolvedValue([
      { entity_a: hafenOne, entity_b: kai },
      { entity_a: mara, entity_b: fremde },
    ]);
    const result = within((await searchKai()).closest("article")!);

    expect(
      result.getByText("Hafen (Band 1 (Band Eins)) und Die Kaimauer (dieser Band)"),
    ).toBeVisible();
    expect(result.queryByText(/Mara .* und/)).not.toBeInTheDocument();
  });

  it("offers no corrections for a lookup at an earlier position than the notes", async () => {
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue(lookupMatch(0));
    const result = within((await searchKai()).closest("article")!);

    expect(result.queryByText("Einträge aus der Reihe")).not.toBeInTheDocument();
  });
});
