import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";
import { BookCard } from "./BookCard";
import { translations } from "./i18n";

const copy = translations.de;

const book: api.Book = {
  id: "book-1",
  title: "Leitfaden",
  author: null,
  language: "de",
  created_at: "2026-12-01T00:00:00Z",
  status: "parsed",
  series_id: null,
  series_name: null,
  series_volume: null,
  kind: "nonfiction",
  subject: "programming",
  whole_book_lookup: false,
  source_hash: "hash",
};

const runningJob: api.ExtractionJob = {
  id: "job-1",
  book_id: book.id,
  type: "extraction",
  status: "running",
  progress: 10,
  min_chapter_index: 0,
  max_chapter_index: null,
  last_completed_chapter_index: 0,
  last_completed_block_index: 0,
  error_code: null,
  error: null,
  input_tokens: 0,
  output_tokens: 0,
  created_at: "2026-12-01T00:00:00Z",
  lease_expires_at: null,
  paused: false,
  resume_at: null,
  stop_request: null,
  skipped_blocks: 0,
  blocks_without_facts: 0,
  dropped_items: 0,
  skipped_summaries: 0,
};

function coverage(...extracted: number[]): api.ExtractionCoverageChapter[] {
  const titles = ["Vorwort", "Komplexität", null];
  return extracted.map((count, index) => ({
    chapter_index: index,
    chapter_title: titles[index],
    paragraph_count: 300,
    extracted_paragraph_count: count,
  }));
}

function renderCard() {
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
        openDisabled={false}
        deleteDisabled={false}
        deleting={false}
      />
    </ul>,
  );
}

beforeEach(() => {
  vi.spyOn(api, "getBookJobs").mockResolvedValue([]);
  vi.spyOn(api, "getChapters").mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("extracted parts of a book", () => {
  it("sums up the chapters on the card and lists the state of each one", async () => {
    vi.spyOn(api, "getExtractionCoverage").mockResolvedValue(coverage(300, 1, 0));
    renderCard();

    expect(
      await screen.findByText("Extrahiert: 1 von 3 Kapiteln, 1 teilweise"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Kapitel anzeigen" }));

    const dialog = screen.getByRole("dialog", { name: "Extrahierte Kapitel: Leitfaden" });
    expect(
      within(dialog).getAllByRole("listitem").map((item) => item.textContent),
    ).toEqual(["VorwortExtrahiert", "KomplexitätTeilweise (1 %)", "Kapitel 3Offen"]);
  });

  it("says that nothing is extracted yet", async () => {
    vi.spyOn(api, "getExtractionCoverage").mockResolvedValue(coverage(0, 0));
    renderCard();

    expect(await screen.findByText("Extrahiert: 0 von 2 Kapiteln")).toBeInTheDocument();
  });

  it("follows a running extraction", async () => {
    vi.useFakeTimers();
    vi.mocked(api.getBookJobs)
      .mockResolvedValueOnce([runningJob])
      .mockResolvedValue([{ ...runningJob, last_completed_chapter_index: 1 }]);
    vi.spyOn(api, "getExtractionCoverage")
      .mockResolvedValueOnce(coverage(300, 0))
      .mockResolvedValue(coverage(300, 300));
    renderCard();
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("Extrahiert: 1 von 2 Kapiteln")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(3000));

    expect(screen.getByText("Extrahiert: 2 von 2 Kapiteln")).toBeInTheDocument();
    // Polls without progress do not load the coverage again.
    expect(api.getExtractionCoverage).toHaveBeenCalledTimes(2);
  });

  it("reports a failure instead of showing outdated chapters", async () => {
    vi.spyOn(api, "getExtractionCoverage").mockRejectedValue(new Error("offline"));
    renderCard();

    expect(await screen.findByText(copy.extractionCoverageFailed)).toBeInTheDocument();
  });
});
