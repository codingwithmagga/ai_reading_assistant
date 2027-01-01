import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";
import { App } from "./App";

const book: api.Book = {
  id: "book-1",
  title: "Test Book",
  author: "Test Author",
  language: "en",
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
const otherBook: api.Book = { ...book, id: "book-2", title: "Other Book", source_hash: "other" };

const NOT_FOUND = /Das verlinkte Buch ist nicht in der Bibliothek/;

beforeEach(() => {
  window.localStorage.clear();
  vi.spyOn(api, "getBooks").mockResolvedValue([otherBook, book]);
  vi.spyOn(api, "getBookJobs").mockResolvedValue([]);
  vi.spyOn(api, "getExtractionCoverage").mockResolvedValue([]);
  vi.spyOn(api, "getChapters").mockImplementation(async (bookId) => [
    { id: `${bookId}-c0`, book_id: bookId, index: 0, title: "Anfang", start_position: 0, end_position: 0 },
  ]);
  vi.spyOn(api, "getChapterContent").mockImplementation(async (bookId, chapterId) => ({
    id: chapterId,
    book_id: bookId,
    index: 0,
    title: "Anfang",
    start_position: 0,
    end_position: 0,
    paragraphs: [{ id: "p0", chapter_id: chapterId, position: 0, text: `Text von ${bookId}` }],
  }));
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 0,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({ position: 0, chapters: [] });
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: null,
  });
});

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  vi.restoreAllMocks();
});

async function backToLibrary() {
  fireEvent.click(await screen.findByRole("button", { name: "Zurück zur Bibliothek" }));
  await screen.findByRole("button", { name: "Buch hinzufügen" });
}

describe("link to a book", () => {
  it("opens the linked book and drops only its parameter on the way back", async () => {
    window.history.replaceState(null, "", "/?book=book-1&other=1#part");
    render(<App />);

    expect(await screen.findByText("Text von book-1")).toBeInTheDocument();
    expect(window.location.search).toBe("?book=book-1&other=1");

    await backToLibrary();
    expect(await screen.findByText("Test Book")).toBeInTheDocument();
    expect(window.location.search).toBe("?other=1");
    expect(window.location.hash).toBe("#part");
  });

  it("shows the library with a message for an unknown book", async () => {
    window.history.replaceState(null, "", "/?book=gone");
    render(<App />);

    expect(await screen.findByText(NOT_FOUND)).toBeInTheDocument();
    expect(screen.getByText("Test Book")).toBeInTheDocument();
    expect(window.location.search).toBe("");

    fireEvent.click(screen.getByRole("button", { name: "Fehlermeldung schließen" }));
    expect(screen.queryByText(NOT_FOUND)).not.toBeInTheDocument();
  });

  it("does not open a book whose import failed", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: "error" }]);
    window.history.replaceState(null, "", "/?book=book-1");
    render(<App />);

    expect(
      await screen.findByText(/Das verlinkte Buch konnte nicht eingelesen werden/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Zurück zur Bibliothek" }),
    ).not.toBeInTheDocument();
  });

  it("keeps the link while the library cannot be loaded", async () => {
    vi.mocked(api.getBooks).mockRejectedValueOnce(new Error("offline"));
    window.history.replaceState(null, "", "/?book=book-1");
    render(<App />);

    const retry = await screen.findByRole("button", { name: "Erneut versuchen" });
    expect(screen.queryByText(NOT_FOUND)).not.toBeInTheDocument();
    expect(window.location.search).toBe("?book=book-1");

    fireEvent.click(retry);
    expect(await screen.findByText("Text von book-1")).toBeInTheDocument();
  });

  it("opens the library without a link", async () => {
    render(<App />);

    expect(await screen.findByText("Test Book")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
