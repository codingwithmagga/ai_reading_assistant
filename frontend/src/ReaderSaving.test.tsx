import { act, cleanup, render, screen } from "@testing-library/react";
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

const chapter = {
  id: "chapter-1",
  book_id: book.id,
  index: 0,
  title: "Chapter",
  start_position: 0,
  end_position: 0,
};

let finishSave: () => void;

beforeEach(() => {
  // Faking the clocks as well would confuse the timeout of the cleanup hook.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(api, "getChapters").mockResolvedValue([chapter]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 0,
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    ...chapter,
    paragraphs: [],
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 0,
    chapters: [],
  });
  vi.spyOn(api, "saveReadingProgress").mockImplementation(
    () =>
      new Promise((resolve) => {
        finishSave = () => resolve({ book_id: book.id, current_position: 0 });
      }),
  );
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

function advance(milliseconds: number) {
  return act(() => vi.advanceTimersByTimeAsync(milliseconds));
}

/** Opens the book and waits until the debounced save has been sent. */
async function startSaving() {
  render(<Reader book={book} copy={translations.de} onBack={() => {}} onBookChange={() => {}} />);
  await advance(0);
  await advance(500);
  expect(api.saveReadingProgress).toHaveBeenCalledTimes(1);
}

const savingNotice = () => screen.queryByText("Leseposition wird gespeichert …");

describe("Saving the reading position", () => {
  // A notice that appears for every save makes the page flicker while reading.
  it("stays silent while a save finishes in normal time", async () => {
    await startSaving();

    expect(savingNotice()).not.toBeInTheDocument();
    await advance(1500);
    expect(savingNotice()).not.toBeInTheDocument();
    await act(async () => finishSave());
    await advance(5000);
    expect(savingNotice()).not.toBeInTheDocument();
  });

  it("reports a slow save below the text until it finishes", async () => {
    await startSaving();

    await advance(2000);

    const text = document.querySelector(".reader-text")!;
    expect(
      text.compareDocumentPosition(savingNotice()!) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    await act(async () => finishSave());
    expect(savingNotice()).not.toBeInTheDocument();
  });
});
