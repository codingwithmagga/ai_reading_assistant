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
import { downloadNotesExport } from "./notesExport";
import { Reader } from "./Reader";

vi.mock("./notesExport", () => ({ downloadNotesExport: vi.fn() }));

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

const chapters = [0, 1].map((index) => ({
  id: `chapter-${index}`,
  book_id: book.id,
  index,
  title: `Chapter ${index}`,
  start_position: index * 3,
  end_position: index * 3 + 2,
}));

const onBack = vi.fn();

beforeEach(() => {
  onBack.mockReset();
  vi.mocked(downloadNotesExport).mockReset();
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getChapterContent").mockImplementation(async (_, chapterId) => ({
    ...chapters.find(({ id }) => id === chapterId)!,
    paragraphs: [],
  }));
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 4,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 4,
    chapters: [],
  });
  vi.spyOn(api, "getBookRecap").mockResolvedValue({
    position: 4,
    events: [],
    characters: [],
    story_summaries: [],
    chapter_summaries: [],
  });
  vi.spyOn(api, "getBookNotesExport").mockResolvedValue({
    book_id: book.id,
    title: book.title,
    author: null,
    language: "de",
    position: 4,
    story_summaries: [],
    chapters: [],
    entities: [],
    relationships: [],
    events: [],
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

async function openReader(language: Language = "de") {
  render(<Reader book={book} copy={translations[language]} onBack={onBack} onBookChange={() => {}} />);
  return screen.findByRole("heading", { level: 1, name: book.title });
}

async function openPositionDialog(chipName: RegExp = /^(Stand|Manuell):/) {
  fireEvent.click(screen.getByRole("button", { name: chipName }));
  return screen.findByRole("dialog", { name: "Position für Notizen" });
}

async function setManualPercentage(percent: string) {
  const dialog = await openPositionDialog();
  fireEvent.change(within(dialog).getByLabelText("Eingabemethode"), {
    target: { value: "percentage" },
  });
  fireEvent.change(within(dialog).getByLabelText("Fortschritt in Prozent"), {
    target: { value: percent },
  });
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Position übernehmen" }),
  );
}

function expectNoDialog() {
  return waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
}

describe("Reader frame", () => {
  it("returns to the library from the header", async () => {
    await openReader();

    fireEvent.click(
      screen.getByRole("button", { name: "Zurück zur Bibliothek" }),
    );

    expect(onBack).toHaveBeenCalled();
  });

  it.each([
    { language: "de" as const, tabs: ["Lesen", "Kapitel", "Personen", "Ereignisse"] },
    { language: "en" as const, tabs: ["Read", "Chapters", "Persons", "Events"] },
  ])("offers the views as tabs in $language", async ({ language, tabs }) => {
    await openReader(language);

    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(tabs);
    expect(screen.getByRole("tab", { name: tabs[0] })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.click(screen.getByRole("tab", { name: tabs[3] }));

    expect(screen.getByRole("tab", { name: tabs[3] })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tabpanel", { name: tabs[3] })).toBeInTheDocument();
  });

  it("shows the reading position as a percentage and its details on demand", async () => {
    await openReader();

    expect(screen.queryByLabelText("Eingabemethode")).not.toBeInTheDocument();
    const dialog = await openPositionDialog(/^Stand: 80 %$/);

    expect(within(dialog).getByText("Leseposition: 5 von 6")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Schließen" }));
    await expectNoDialog();
  });

  it("keeps a manual position visible in every view until it is removed", async () => {
    await openReader();

    await setManualPercentage("60");

    await expectNoDialog();
    for (const name of ["Kapitel", "Personen", "Ereignisse", "Lesen"]) {
      fireEvent.click(screen.getByRole("tab", { name }));
      expect(
        screen.getByRole("button", { name: "Manuell: 60 %" }),
      ).toBeVisible();
    }
    await waitFor(() =>
      expect(api.getChapterOverview).toHaveBeenLastCalledWith(book.id, 3),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Reader-Position verwenden" }),
    );

    expect(screen.getByRole("button", { name: "Stand: 80 %" })).toBeVisible();
    expect(
      screen.queryByRole("button", { name: /^Manuell:/ }),
    ).not.toBeInTheDocument();
  });

  it("keeps the position dialog open for an invalid value", async () => {
    await openReader();

    await setManualPercentage("101");

    expect(screen.getByRole("dialog")).toHaveTextContent(
      "Wert muss zwischen 0 und 100 liegen.",
    );
  });

  it("exports the notes from the header menu in any view", async () => {
    await openReader();
    fireEvent.click(screen.getByRole("tab", { name: "Personen" }));

    fireEvent.click(screen.getByRole("button", { name: "Weitere Aktionen" }));
    const menu = screen.getByRole("menu");
    expect(menu).toHaveTextContent("Enthält Wissen bis einschließlich Position: 5");
    fireEvent.click(
      within(menu).getByRole("menuitem", { name: "Markdown herunterladen" }),
    );

    await waitFor(() =>
      expect(downloadNotesExport).toHaveBeenCalledWith(
        expect.anything(),
        book,
        "markdown",
        translations.de,
      ),
    );
    expect(api.getBookNotesExport).toHaveBeenCalledWith(book.id, 4);
  });

  it("reports a failed export", async () => {
    vi.mocked(api.getBookNotesExport).mockRejectedValue(new Error("offline"));
    await openReader();

    fireEvent.click(screen.getByRole("button", { name: "Weitere Aktionen" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "JSON herunterladen" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      translations.de.exportFailed,
    );
  });
});
