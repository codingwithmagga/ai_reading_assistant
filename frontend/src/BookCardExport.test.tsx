import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";
import { BookCard } from "./BookCard";
import { translations } from "./i18n";
import { downloadNotesExport } from "./notesExport";

vi.mock("./notesExport", () => ({ downloadNotesExport: vi.fn() }));

const copy = translations.de;

const guide: api.Book = {
  id: "book-1",
  title: "Leitfaden",
  author: null,
  language: "de",
  created_at: "2026-11-10T00:00:00Z",
  status: "extracted",
  series_id: null,
  series_name: null,
  series_volume: null,
  kind: "nonfiction",
  subject: "programming",
  whole_book_lookup: false,
  source_hash: "hash",
};

const notes: api.NotesExportResponse = {
  book_id: guide.id,
  title: guide.title,
  author: null,
  language: "de",
  position: 4,
  story_summaries: [],
  chapters: [],
  entities: [],
  relationships: [],
  events: [],
};

function chapter(index: number, start: number, end: number): api.Chapter {
  return {
    id: `c${index}`,
    book_id: guide.id,
    index,
    title: null,
    start_position: start,
    end_position: end,
  };
}

beforeEach(() => {
  vi.mocked(downloadNotesExport).mockReset();
  vi.spyOn(api, "getBookJobs").mockResolvedValue([]);
  vi.spyOn(api, "getExtractionCoverage").mockResolvedValue([]);
  vi.spyOn(api, "getChapters").mockResolvedValue([chapter(0, 0, 3), chapter(1, 4, 9)]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: guide.id,
    current_position: 4,
  });
  vi.spyOn(api, "getBookNotesExport").mockResolvedValue(notes);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function openMenu(book: api.Book, openDisabled = false) {
  render(
    <ul>
      <BookCard
        book={book}
        copy={copy}
        onOpen={() => {}}
        onDelete={() => {}}
        onSeriesChanged={() => {}}
        onKindChanged={() => {}}
        onJobPhaseChanged={() => {}}
        openDisabled={openDisabled}
        deleteDisabled={false}
        deleting={false}
      />
    </ul>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Aktionen für Leitfaden" }));
  return screen.getByRole("menuitem", { name: "Notizen als Markdown exportieren" });
}

describe("notes export from the library", () => {
  it("exports the notes up to the saved reading position and says so", async () => {
    fireEvent.click(openMenu(guide));

    expect(
      await screen.findByText("Notizen bis zu deiner Leseposition (5) exportiert."),
    ).toBeInTheDocument();
    expect(api.getBookNotesExport).toHaveBeenCalledWith(guide.id, 4);
    expect(downloadNotesExport).toHaveBeenCalledWith(notes, guide, "markdown", copy);
  });

  it("starts at the first paragraph when the book was never opened", async () => {
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: guide.id,
      current_position: null,
    });
    fireEvent.click(openMenu(guide));

    await waitFor(() => expect(api.getBookNotesExport).toHaveBeenCalledWith(guide.id, 0));
  });

  it("exports the whole book while whole-book lookup is on", async () => {
    fireEvent.click(openMenu({ ...guide, whole_book_lookup: true }));

    expect(await screen.findByText("Notizen zum ganzen Buch exportiert.")).toBeInTheDocument();
    expect(api.getBookNotesExport).toHaveBeenCalledWith(guide.id, 9);
  });

  it("reports a failure without downloading anything", async () => {
    vi.mocked(api.getReadingProgress).mockRejectedValue(new Error("offline"));
    fireEvent.click(openMenu(guide));

    expect(await screen.findByRole("alert")).toHaveTextContent(copy.exportFailed);
    expect(downloadNotesExport).not.toHaveBeenCalled();
  });

  it("offers no export for a book that cannot be opened", () => {
    expect(openMenu(guide, true)).toHaveAttribute("aria-disabled", "true");
  });
});
