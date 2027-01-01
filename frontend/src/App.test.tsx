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
import { App } from "./App";
import { colors } from "./designTokens";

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

const extractionJob: api.ExtractionJob = {
  id: "job-1",
  book_id: book.id,
  type: "extraction",
  status: "pending",
  progress: 0,
  min_chapter_index: 0,
  max_chapter_index: null,
  last_completed_chapter_index: null,
  last_completed_block_index: null,
  error_code: null,
  error: null,
  input_tokens: 0,
  output_tokens: 0,
  created_at: "2026-11-11T00:00:00Z",
  lease_expires_at: null,
  paused: false,
  resume_at: null,
  stop_request: null,
  skipped_blocks: 0,
  blocks_without_facts: 0,
  dropped_items: 0,
  skipped_summaries: 0,
};

const automaticBackup: api.AutomaticBackup = {
  enabled: true,
  interval_hours: 24,
  keep: 14,
  last_success_at: null,
  last_error: null,
  last_error_at: null,
};

let systemThemeListener: ((event: MediaQueryListEvent) => void) | undefined;

beforeEach(() => {
  window.localStorage.clear();
  systemThemeListener = undefined;
  const themeColor = document.createElement("meta");
  themeColor.name = "theme-color";
  document.head.append(themeColor);
  Object.defineProperty(window.navigator, "onLine", {
    configurable: true,
    value: true,
  });
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => {
      const mediaQuery = {
        matches: false,
        media: "(prefers-color-scheme: dark)",
        onchange: null,
        addEventListener: (
          _type: string,
          listener: (event: MediaQueryListEvent) => void,
        ) => {
          systemThemeListener = listener;
        },
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      };
      return mediaQuery as unknown as MediaQueryList;
    }),
  );
  vi.spyOn(api, "getBooks").mockResolvedValue([]);
  vi.spyOn(api, "getAutomaticBackup").mockResolvedValue(automaticBackup);
  vi.spyOn(api, "getBookJobs").mockResolvedValue([]);
  vi.spyOn(api, "getExtractionCoverage").mockResolvedValue([]);
  vi.spyOn(api, "startExtractionJob").mockResolvedValue(extractionJob);
  vi.spyOn(api, "uploadBook").mockResolvedValue({
    ...book,
    source_hash: "test-hash",
    reused: false,
    error: null,
  });
  vi.spyOn(api, "getChapters").mockResolvedValue([]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: null,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 0,
    chapters: [],
  });
  vi.spyOn(api, "getBookNotesExport").mockResolvedValue({
    book_id: book.id,
    title: book.title,
    author: book.author,
    language: book.language,
    position: 0,
    story_summaries: [],
    chapters: [],
    entities: [],
    relationships: [],
    events: [],
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    id: "chapter-1",
    book_id: book.id,
    index: 0,
    title: "Chapter",
    start_position: 0,
    end_position: 0,
    paragraphs: [],
  });
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 0,
  });
});

afterEach(() => {
  cleanup();
  document
    .querySelectorAll('meta[name="theme-color"]')
    .forEach((meta) => meta.remove());
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // jsdom has no scrollIntoView; remove stubs assigned by single tests.
  delete (Element.prototype as Partial<Element>).scrollIntoView;
  Object.defineProperty(window, "scrollY", { configurable: true, value: 0 });
});

class TestIntersectionObserver {
  static latest: TestIntersectionObserver;
  root: Element | Document | null = null;
  rootMargin = "0px";
  thresholds: ReadonlyArray<number> = [];

  constructor(
    private readonly callback: IntersectionObserverCallback,
  ) {
    TestIntersectionObserver.latest = this;
  }

  observe() {}

  disconnect() {}

  unobserve() {}

  takeRecords(): IntersectionObserverEntry[] {
    return [];
  }

  trigger(target: Element) {
    const entry = {
      boundingClientRect: target.getBoundingClientRect(),
      intersectionRatio: 1,
      intersectionRect: target.getBoundingClientRect(),
      isIntersecting: true,
      rootBounds: null,
      target,
      time: 0,
    } as IntersectionObserverEntry;
    this.callback([entry], this as unknown as IntersectionObserver);
  }
}

async function selectMuiOption(
  labelName: string,
  optionName: string,
) {
  fireEvent.mouseDown(
    screen.getByRole("combobox", { name: labelName }),
  );
  fireEvent.click(
    await screen.findByRole("option", { name: optionName }),
  );
}

async function openBookMenu() {
  fireEvent.click(
    await screen.findByRole("button", { name: /Aktionen für|Actions for/ }),
  );
  return screen.getByRole("menu");
}

/** Opens the extraction dialog once the book's extraction state allows it. */
async function openExtraction(menuItem = "Notizen extrahieren") {
  await openBookMenu();
  const item = screen.getByRole("menuitem", { name: menuItem });
  await waitFor(() => expect(item).not.toHaveAttribute("aria-disabled"));
  fireEvent.click(item);
  return screen.findByRole("dialog");
}

function openUpload() {
  fireEvent.click(screen.getByRole("button", { name: "Buch hinzufügen" }));
  return screen.getByRole("dialog");
}

function openSettings() {
  fireEvent.click(screen.getByRole("button", { name: "Einstellungen" }));
}

function closeSettings() {
  fireEvent.click(screen.getByRole("button", { name: "Zurück zur Bibliothek" }));
}

async function expectNoDialog() {
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
}

/** The header chip shows the reading position as a percentage of the book. */
function expectReadingPosition(percent: number) {
  expect(
    screen.getByRole("button", { name: `Stand: ${percent} %` }),
  ).toBeInTheDocument();
}

async function openPosition() {
  fireEvent.click(
    await screen.findByRole("button", { name: /^(Stand|Manuell):/ }),
  );
  return screen.getByRole("dialog");
}

function applyPosition() {
  fireEvent.click(screen.getByRole("button", { name: "Position übernehmen" }));
}

async function applyManualChapter(chapterId: string) {
  await openPosition();
  fireEvent.change(screen.getByLabelText("Kapitel für Notizen"), {
    target: { value: chapterId },
  });
  applyPosition();
  await expectNoDialog();
}

function exportNotes(menuItem: string) {
  fireEvent.click(screen.getByRole("button", { name: "Weitere Aktionen" }));
  fireEvent.click(screen.getByRole("menuitem", { name: menuItem }));
}

async function openLookup() {
  fireEvent.click(await screen.findByRole("button", { name: "Nachschlagen" }));
  return screen.getByRole("dialog");
}

async function closeLookup() {
  fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
  await expectNoDialog();
}

describe("App", () => {
  it("deletes a book only after confirmation and refreshes the library", async () => {
    vi.mocked(api.getBooks)
      .mockResolvedValueOnce([book])
      .mockResolvedValue([]);
    vi.spyOn(api, "deleteBook").mockResolvedValue();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<App />);
    await openBookMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: "Buch löschen" }));
    await waitFor(() => expect(api.deleteBook).toHaveBeenCalledWith(book.id));
    expect(confirm).toHaveBeenCalledOnce();
    expect(await screen.findByText("Buch wurde gelöscht.")).toBeInTheDocument();
  });

  it("downloads a backup without opening or rendering its contents", async () => {
    const blob = new Blob(["backup"], { type: "application/json" });
    vi.spyOn(api, "getBackup").mockResolvedValue({ blob, skippedBooks: null });
    const createUrl = vi.fn().mockReturnValue("blob:backup");
    const revokeUrl = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, {
      createObjectURL: createUrl,
      revokeObjectURL: revokeUrl,
    }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openSettings();
    fireEvent.click(screen.getByRole("button", { name: "Backup herunterladen" }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    expect(createUrl).toHaveBeenCalledWith(blob);
    expect(revokeUrl).toHaveBeenCalledWith("blob:backup");
    expect(screen.queryByText("backup")).not.toBeInTheDocument();
  });

  it("names the books a backup left out and why", async () => {
    vi.spyOn(api, "getBackup").mockResolvedValue({
      blob: new Blob(["backup"]),
      skippedBooks: {
        count: 3,
        books: [
          { book_id: "b1", book_title: "Mein Buch", code: "backup_notes_mismatch" },
          { book_id: "b2", book_title: "Anderes Buch", code: "backup_progress_invalid" },
        ],
      },
    });
    vi.stubGlobal("URL", Object.assign(URL, {
      createObjectURL: vi.fn().mockReturnValue("blob:backup"),
      revokeObjectURL: vi.fn(),
    }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openSettings();

    fireEvent.click(screen.getByRole("button", { name: "Backup herunterladen" }));

    expect(await screen.findByText(/3 Buch\/Bücher nicht, weil/)).toBeVisible();
    expect(screen.getByText(/Die Notizen von „Mein Buch“ passen nicht zum Buchtext/)).toBeVisible();
    expect(screen.getByText(/Die Leseposition von „Anderes Buch“/)).toBeVisible();
    expect(screen.getByText("… und 1 weitere")).toBeVisible();
  });

  it("restores a selected backup only after confirmation and refreshes the library", async () => {
    const restore = vi.spyOn(api, "restoreBackup").mockResolvedValue({ restored: 1 });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openSettings();
    const file = new File(["{}"], "backup.json", { type: "application/json" });
    fireEvent.change(screen.getByLabelText("Backup-Datei auswählen"), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Backup wiederherstellen" }));
    expect(restore).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Backup wiederherstellen" }));
    expect(await screen.findByText("Backup wurde wiederhergestellt.")).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(restore).toHaveBeenCalledWith(file);
    expect(api.getBooks).toHaveBeenCalledTimes(2);
  });

  it("reports backup restore errors without losing the selected file", async () => {
    const restore = vi.spyOn(api, "restoreBackup").mockRejectedValue(new Error("failure"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openSettings();
    fireEvent.change(screen.getByLabelText("Backup-Datei auswählen"), {
      target: { files: [new File(["bad"], "backup.json")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Backup wiederherstellen" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Backup konnte nicht wiederhergestellt werden.");
    expect(restore).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Backup wiederherstellen" })).toBeEnabled();
  });

  it("prevents opening books while a restore is running", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    let finishRestore!: (value: { restored: number }) => void;
    vi.spyOn(api, "restoreBackup").mockReturnValue(
      new Promise((resolve) => { finishRestore = resolve; }),
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<App />);
    await screen.findByRole("button", { name: "Lesen" });
    openSettings();
    fireEvent.change(screen.getByLabelText("Backup-Datei auswählen"), {
      target: { files: [new File(["{}"], "backup.json")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Backup wiederherstellen" }));
    closeSettings();
    const open = screen.getByRole("button", { name: "Lesen" });
    expect(open).toBeDisabled();
    await act(async () => finishRestore({ restored: 1 }));
    expect(open).toBeEnabled();
  });

  it("starts extraction for a parsed book through the selected chapter", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
      {
        id: "chapter-2",
        book_id: book.id,
        index: 1,
        title: "Second chapter",
        start_position: 2,
        end_position: 3,
      },
    ]);

    render(<App />);

    await openExtraction();
    fireEvent.change(screen.getByLabelText("Extraktion bis"), {
      target: { value: "1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Extraktion starten" }));

    await waitFor(() => {
      expect(api.startExtractionJob).toHaveBeenCalledWith(book.id, 1, 0);
    });
    await expectNoDialog();
    expect(screen.getByText(/Wartet/)).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Extraktionsfortschritt" }),
    ).toHaveAttribute("aria-valuenow", "0");
    await openBookMenu();
    expect(
      screen.getByRole("menuitem", { name: "Notizen extrahieren" }),
    ).toHaveAttribute("aria-disabled", "true");
  });

  it("allows selecting the first and last extraction sections", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      { id: "c0", book_id: book.id, index: 0, title: "Vorwort", start_position: 0, end_position: 0 },
      { id: "c1", book_id: book.id, index: 1, title: "Geschichte", start_position: 1, end_position: 1 },
      { id: "c2", book_id: book.id, index: 2, title: "Nachwort", start_position: 2, end_position: 2 },
    ]);
    render(<App />);
    await openExtraction();
    fireEvent.change(screen.getByLabelText("Extraktion ab"), {
      target: { value: "1" },
    });
    fireEvent.change(await screen.findByLabelText("Extraktion bis"), {
      target: { value: "1" },
    });
    expect(screen.getByText(/Vorhandene Notizen bleiben/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Extraktion starten" }));
    await waitFor(() => expect(api.startExtractionJob).toHaveBeenCalledWith(book.id, 1, 1));
  });

  it.each(["error", "completed"] as const)(
    "allows selecting a narrower range after an extraction is %s",
    async (status) => {
      vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: status === "error" ? "error" : "ready" }]);
      vi.mocked(api.getChapters).mockResolvedValue([
        { id: "c0", book_id: book.id, index: 0, title: "Vorwort", start_position: 0, end_position: 0 },
        { id: "c1", book_id: book.id, index: 1, title: "Kapitel", start_position: 1, end_position: 1 },
        { id: "c2", book_id: book.id, index: 2, title: "Nachwort", start_position: 2, end_position: 2 },
      ]);
      vi.mocked(api.getBookJobs).mockResolvedValue([{
        ...extractionJob, status, max_chapter_index: null,
      }]);

      render(<App />);
      await openExtraction();
      fireEvent.change(screen.getByLabelText("Extraktion bis"), {
        target: { value: "1" },
      });
      fireEvent.click(screen.getByRole("button", {
        name: status === "error" ? "Extraktion erneut versuchen" : "Extraktion fortsetzen",
      }));
      await waitFor(() => expect(api.startExtractionJob).toHaveBeenCalledWith(book.id, 1, 0));
    },
  );

  it("continues a failed extraction from where it stopped", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: "error" }]);
    vi.mocked(api.getChapters).mockResolvedValue([
      { id: "c0", book_id: book.id, index: 0, title: "Vorwort", start_position: 0, end_position: 0 },
      { id: "c1", book_id: book.id, index: 1, title: "Geschichte", start_position: 1, end_position: 1 },
      { id: "c2", book_id: book.id, index: 2, title: "Nachwort", start_position: 2, end_position: 2 },
    ]);
    vi.mocked(api.getBookJobs).mockResolvedValue([{
      ...extractionJob,
      status: "error",
      min_chapter_index: 0,
      last_completed_chapter_index: 1,
      last_completed_block_index: 3,
      error_code: "ValueError",
    }]);

    render(<App />);
    await openExtraction();

    expect(screen.getByText("Fortsetzen ab")).toBeInTheDocument();
    expect(screen.getByText("Geschichte", { selector: "p" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Extraktion ab")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Extraktion erneut versuchen" }));
    await waitFor(() => expect(api.startExtractionJob).toHaveBeenCalledWith(book.id, null, 0));
  });

  it("shows active extraction status and progress without another start action", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      { ...extractionJob, status: "running", progress: 35 },
    ]);

    render(<App />);

    expect(await screen.findByText(/Läuft/)).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Extraktionsfortschritt" }),
    ).toHaveAttribute("aria-valuenow", "35");
    await openBookMenu();
    expect(
      screen.getByRole("menuitem", { name: "Notizen extrahieren" }),
    ).toHaveAttribute("aria-disabled", "true");
  });

  it("offers recovery when a running extraction lease has expired", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      {
        ...extractionJob,
        status: "running",
        progress: 35,
        lease_expires_at: "2000-01-01T00:00:00Z",
        paused: false,
        resume_at: null,
        stop_request: null,
      },
    ]);

    render(<App />);

    expect(await screen.findByText(/Unterbrochen/)).toBeInTheDocument();
    await openExtraction();
    expect(
      screen.getByRole("button", { name: "Extraktion wiederaufnehmen" }),
    ).toBeInTheDocument();
  });

  it("explains an extraction error and retries the failed chapter limit", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      {
        ...extractionJob,
        status: "error",
        max_chapter_index: 0,
        error_code: "OpenAIError",
        error: "Internal provider detail",
      },
    ]);
    vi.mocked(api.startExtractionJob).mockResolvedValue({
      ...extractionJob,
      max_chapter_index: 0,
    });

    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Die KI-Extraktion ist fehlgeschlagen.",
    );
    expect(screen.getByRole("alert")).not.toHaveTextContent(
      "Internal provider detail",
    );
    await openExtraction();
    fireEvent.click(screen.getByRole("button", { name: "Extraktion erneut versuchen" }));

    await waitFor(() => {
      expect(api.startExtractionJob).toHaveBeenCalledWith(book.id, 0, 0);
    });
  });

  it.each([
    ["ExtractionConfigurationError", "Zugangsdaten für den KI-Anbieter"],
    ["ClaudeAuthenticationError", "Anmeldung beim KI-Anbieter"],
    ["ClaudeConnectionError", "Verbindung zum KI-Anbieter"],
    ["ClaudeError", "Der KI-Anbieter hat die Anfrage nicht"],
    ["InvalidExtractionOutputError", "nach mehreren Versuchen keine gültige Antwort"],
    ["UnsupportedBookKindError", "Notizen für Sachbücher dieses Fachgebiets sind noch nicht verfügbar"],
    ["RateLimitError", "Limit"],
    ["APIConnectionError", "Verbindung"],
    ["ValueError", "Verarbeitung"],
    ["TypeError", "Verarbeitung"],
    [null, "Verarbeitung"],
  ])("shows a safe diagnosis for extraction error %s", async (errorCode, expected) => {
    vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: "error" }]);
    vi.mocked(api.getBookJobs).mockResolvedValue([{
      ...extractionJob,
      status: "error",
      error_code: errorCode,
      error: "private source text and secret",
    }]);

    render(<App />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(expected);
    expect(alert).toHaveTextContent("Fehlerreferenz: job-1");
    expect(alert).not.toHaveTextContent("null");
    expect(alert).not.toHaveTextContent("private source text");
    expect(alert).not.toHaveTextContent("secret");
  });

  it("does not offer extraction for a book that has not been parsed", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: "parsing" }]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);

    render(<App />);

    expect(await screen.findByRole("heading", { name: "Test Book" })).toBeVisible();
    await openBookMenu();
    expect(
      screen.queryByRole("menuitem", { name: "Notizen extrahieren" }),
    ).not.toBeInTheDocument();
  });

  it("translates extraction controls into English", async () => {
    window.localStorage.setItem("ui-language", "en");
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);

    render(<App />);

    await openExtraction("Extract notes");
    expect(screen.getByLabelText("Extract through")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Start extraction" }),
    ).toBeInTheDocument();
  });

  it("shows a first-load error without showing an empty-library state, then recovers", async () => {
    vi.mocked(api.getBooks)
      .mockReset()
      .mockRejectedValueOnce(new Error("server unavailable"))
      .mockResolvedValueOnce([]);

    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Die Anfrage ist fehlgeschlagen.",
    );
    expect(screen.queryByText(/Noch keine Bücher/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));

    expect(await screen.findByText(/Noch keine Bücher/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(api.getBooks).toHaveBeenCalledTimes(2);
  });

  it("keeps an upload retryable after a server error", async () => {
    vi.mocked(api.uploadBook).mockRejectedValueOnce(
      new Error("server unavailable"),
    );

    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openUpload();
    const file = new File(["epub"], "retry.epub", {
      type: "application/epub+zip",
    });
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Das Buch konnte nicht hochgeladen werden.",
    );
    expect(screen.getByLabelText("EPUB-Datei auswählen")).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));

    await expectNoDialog();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Buch wurde hochgeladen.",
    );
  });

  it("offers the retry option only after a failed import and resets it", async () => {
    vi.mocked(api.uploadBook).mockRejectedValueOnce(
      new api.ApiError("invalid", "invalid_epub"),
    );
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openUpload();
    const retryName = { name: "Fehlgeschlagene Imports erneut parsen" };
    expect(screen.queryByRole("checkbox", retryName)).not.toBeInTheDocument();
    const file = new File(["epub"], "retry.epub");
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));
    await screen.findByRole("alert");

    fireEvent.click(screen.getByRole("checkbox", retryName));
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));

    expect(await screen.findByText("Buch wurde hochgeladen.")).toBeInTheDocument();
    expect(api.uploadBook).toHaveBeenLastCalledWith(file, true, {
      kind: "fiction",
      subject: null,
    });
    await expectNoDialog();
    openUpload();
    expect(screen.queryByRole("checkbox", retryName)).not.toBeInTheDocument();
  });

  it("does not offer the retry option after a server error", async () => {
    vi.mocked(api.uploadBook).mockRejectedValueOnce(new Error("offline"));
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openUpload();
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [new File(["epub"], "book.epub")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));
    await screen.findByRole("alert");

    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("does not report a reused failed import as successful", async () => {
    vi.mocked(api.uploadBook).mockResolvedValueOnce({
      ...book,
      status: "error",
      source_hash: "test-hash",
      reused: true,
      error: "parse error",
    });
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    openUpload();
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [new File(["epub"], "broken.epub")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Der frühere Import ist fehlgeschlagen. Aktiviere die Checkbox",
    );
    expect(
      screen.getByRole("checkbox", { name: "Fehlgeschlagene Imports erneut parsen" }),
    ).not.toBeChecked();
    expect(screen.queryByText("Dieses Buch war bereits vorhanden.")).not.toBeInTheDocument();
  });

  it("offers a retry when the reader cannot load chapters", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters)
      .mockResolvedValueOnce([])
      .mockRejectedValueOnce(new Error("server unavailable"))
      .mockResolvedValueOnce([]);

    render(<App />);
    await screen.findByRole("heading", { name: "Test Book" });
    fireEvent.click(screen.getByRole("button", { name: "Lesen" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Die Anfrage ist fehlgeschlagen.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));

    expect(await screen.findByText(/keine lesbaren Kapitel/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(api.getChapters).toHaveBeenCalledTimes(3);
  });

  it("follows the system theme until a user choice is saved", async () => {
    const { unmount } = render(<App />);
    openSettings();
    const themePicker = screen.getByRole("combobox", { name: "Darstellung" });

    expect(themePicker).toHaveTextContent("System");
    expect(document.documentElement.dataset.theme).toBe("light");

    act(() => systemThemeListener?.({ matches: true } as MediaQueryListEvent));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(
      document.querySelector('meta[name="theme-color"]'),
    ).toHaveAttribute("content", colors.dark.surface);

    await selectMuiOption("Darstellung", "Hell");
    expect(window.localStorage.getItem("ui-theme")).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");

    act(() => systemThemeListener?.({ matches: true } as MediaQueryListEvent));
    expect(document.documentElement.dataset.theme).toBe("light");

    unmount();
    render(<App />);
    openSettings();
    expect(
      screen.getByRole("combobox", { name: "Darstellung" }),
    ).toHaveTextContent("Hell");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("offers adding a book and the settings in the library header", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    render(<App />);
    await screen.findByRole("heading", { name: "Test Book" });

    const header = screen.getByRole("banner");
    expect(
      within(header).getByRole("button", { name: "Buch hinzufügen" }),
    ).toBeInTheDocument();
    expect(
      within(header).getByRole("button", { name: "Einstellungen" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("main")).not.toContainElement(header);
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByText(/Backup/)).not.toBeInTheDocument();
    expect(
      screen.queryByLabelText("EPUB-Datei auswählen"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Lesen" }));
    await screen.findByRole("button", { name: "Zurück zur Bibliothek" });
    // The reader brings its own header.
    expect(header).not.toBeInTheDocument();
  });

  it("shows language, theme, and backup on the settings page", async () => {
    render(<App />);
    openSettings();

    expect(
      screen.getByRole("heading", { name: "Einstellungen" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Sprache" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Darstellung" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Backup herunterladen" }),
    ).toBeInTheDocument();

    closeSettings();
    expect(await screen.findByText(/Noch keine Bücher/)).toBeInTheDocument();
  });

  it("shows when the last automatic backup was written", async () => {
    vi.mocked(api.getAutomaticBackup).mockResolvedValue({
      ...automaticBackup,
      last_success_at: "2026-12-29T12:34:00Z",
    });
    render(<App />);
    openSettings();

    expect(
      await screen.findByText(/Letztes automatisches Backup: 29\.12\.2026.*:34/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows why an automatic backup failed next to the last good one", async () => {
    vi.mocked(api.getAutomaticBackup).mockResolvedValue({
      ...automaticBackup,
      last_success_at: "2026-12-27T12:34:00Z",
      last_error: "directory_missing",
      last_error_at: "2026-12-29T12:56:00Z",
    });
    render(<App />);
    openSettings();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/fehlgeschlagen \(29\.12\.2026.*:56\)/);
    expect(alert).toHaveTextContent("Der Backup-Ordner fehlt.");
    expect(screen.getByText(/Letztes automatisches Backup: 27\.12\.2026/)).toBeInTheDocument();
  });

  it.each([
    [{ ...automaticBackup, enabled: false }, /nicht eingerichtet/],
    [automaticBackup, /noch kein automatisches Backup/],
  ])("says when there is no automatic backup", async (status, expected) => {
    vi.mocked(api.getAutomaticBackup).mockResolvedValue(status);
    render(<App />);
    openSettings();

    expect(await screen.findByText(expected)).toBeInTheDocument();
  });

  it("says when the state of the automatic backups is unknown", async () => {
    vi.mocked(api.getAutomaticBackup).mockRejectedValue(new Error("offline"));
    render(<App />);
    openSettings();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Der Stand der automatischen Backups konnte nicht geladen werden.",
    );
  });

  it("keeps a failed extraction start in the dialog and on the card", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      { id: "c0", book_id: book.id, index: 0, title: "Kapitel", start_position: 0, end_position: 0 },
    ]);
    vi.mocked(api.startExtractionJob).mockRejectedValue(new Error("offline"));
    render(<App />);
    const dialog = await openExtraction();
    fireEvent.click(screen.getByRole("button", { name: "Extraktion starten" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Die KI-Extraktion konnte nicht gestartet werden.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    await expectNoDialog();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Die KI-Extraktion konnte nicht gestartet werden.",
    );
  });

  async function openReExtraction() {
    await openBookMenu();
    const item = screen.getByRole("menuitem", { name: "Neu extrahieren" });
    await waitFor(() => expect(item).not.toHaveAttribute("aria-disabled"));
    fireEvent.click(item);
    return screen.findByRole("dialog", { name: "Neu extrahieren" });
  }

  const threeChapters = [
    { id: "c0", book_id: book.id, index: 0, title: "Vorwort", start_position: 0, end_position: 0 },
    { id: "c1", book_id: book.id, index: 1, title: "Geschichte", start_position: 1, end_position: 1 },
    { id: "c2", book_id: book.id, index: 2, title: "Nachwort", start_position: 2, end_position: 2 },
  ];

  it("re-extracts the whole book only after confirmation", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue(threeChapters);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      { ...extractionJob, status: "completed", progress: 100 },
    ]);
    vi.spyOn(api, "reExtractBook").mockResolvedValue(extractionJob);
    render(<App />);

    let dialog = await openReExtraction();
    expect(within(dialog).getByText(/Kosten für KI-Aufrufe/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Abbrechen" }));
    await expectNoDialog();
    expect(api.reExtractBook).not.toHaveBeenCalled();

    dialog = await openReExtraction();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Verwerfen und neu extrahieren" }),
    );

    await waitFor(() => expect(api.reExtractBook).toHaveBeenCalledWith(book.id, 0, null));
    expect(await screen.findByText(/Wartet/)).toBeInTheDocument();
  });

  it("re-extracts only the selected chapter range", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue(threeChapters);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      { ...extractionJob, status: "completed", progress: 100 },
    ]);
    vi.spyOn(api, "reExtractBook").mockResolvedValue(extractionJob);
    render(<App />);

    const dialog = await openReExtraction();
    fireEvent.change(within(dialog).getByLabelText("Extraktion ab"), {
      target: { value: "1" },
    });
    fireEvent.change(within(dialog).getByLabelText("Extraktion bis"), {
      target: { value: "1" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Verwerfen und neu extrahieren" }),
    );

    await waitFor(() => expect(api.reExtractBook).toHaveBeenCalledWith(book.id, 1, 1));
  });

  it("shows an error when re-extraction fails", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue(threeChapters);
    vi.mocked(api.getBookJobs).mockResolvedValue([
      { ...extractionJob, status: "completed", progress: 100 },
    ]);
    vi.spyOn(api, "reExtractBook").mockRejectedValue(new Error("offline"));
    render(<App />);

    const dialog = await openReExtraction();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Verwerfen und neu extrahieren" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Die Notizen konnten nicht neu extrahiert werden.",
    );
  });

  describe("pausing and cancelling an extraction", () => {
    const chapter = {
      id: "c0",
      book_id: book.id,
      index: 0,
      title: "Kapitel",
      start_position: 0,
      end_position: 0,
    };
    const running = { ...extractionJob, status: "running" as const, progress: 40 };

    beforeEach(() => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      vi.mocked(api.getChapters).mockResolvedValue([chapter]);
    });

    async function clickMenuItem(name: string) {
      await openBookMenu();
      const item = screen.getByRole("menuitem", { name });
      await waitFor(() => expect(item).not.toHaveAttribute("aria-disabled"));
      fireEvent.click(item);
    }

    it("pauses a running extraction and shows it as paused", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...running, lease_expires_at: "2999-01-01T00:00:00Z" },
      ]);
      vi.spyOn(api, "pauseExtractionJob").mockResolvedValue({
        ...running,
        stop_request: "pause",
        lease_expires_at: "2999-01-01T00:00:00Z",
      });
      render(<App />);

      await clickMenuItem("Extraktion pausieren");

      await waitFor(() =>
        expect(api.pauseExtractionJob).toHaveBeenCalledWith(book.id, "job-1"),
      );
      expect(await screen.findByText(/Wird pausiert/)).toBeInTheDocument();
      await openBookMenu();
      expect(
        screen.getByRole("menuitem", { name: "Extraktion fortsetzen" }),
      ).not.toHaveAttribute("aria-disabled");
    });

    it("resumes a paused extraction, which is not startable meanwhile", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, paused: true, progress: 40 },
      ]);
      vi.spyOn(api, "resumeExtractionJob").mockResolvedValue({
        ...extractionJob,
        progress: 40,
      });
      render(<App />);

      expect(await screen.findByText(/Pausiert/)).toBeInTheDocument();
      await openBookMenu();
      expect(
        screen.getByRole("menuitem", { name: "Notizen extrahieren" }),
      ).toHaveAttribute("aria-disabled", "true");
      fireEvent.click(screen.getByRole("menuitem", { name: "Extraktion fortsetzen" }));

      await waitFor(() =>
        expect(api.resumeExtractionJob).toHaveBeenCalledWith(book.id, "job-1"),
      );
      expect(await screen.findByText(/Wartet/)).toBeInTheDocument();
    });

    it("shows when a limited extraction continues and lets the user try earlier", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, progress: 40, resume_at: "2999-01-01T12:34:00Z" },
      ]);
      vi.spyOn(api, "resumeExtractionJob").mockResolvedValue({
        ...extractionJob,
        progress: 40,
      });
      render(<App />);

      expect(
        await screen.findByText(/KI-Limit erreicht, geht weiter ab .*:34/),
      ).toBeInTheDocument();
      await clickMenuItem("Extraktion fortsetzen");

      await waitFor(() =>
        expect(api.resumeExtractionJob).toHaveBeenCalledWith(book.id, "job-1"),
      );
    });

    it("shows skipped blocks of a finished extraction and retries only those", async () => {
      const completed = {
        ...extractionJob,
        status: "completed" as const,
        progress: 100,
        skipped_blocks: 2,
      };
      vi.mocked(api.getBookJobs).mockResolvedValue([completed]);
      vi.spyOn(api, "retrySkippedExtractionBlocks").mockResolvedValue({
        ...completed,
        status: "pending",
      });
      render(<App />);

      expect(await screen.findByText("2 Abschnitte übersprungen")).toBeInTheDocument();
      fireEvent.click(
        screen.getByRole("button", { name: "Fehlendes wiederholen" }),
      );

      await waitFor(() =>
        expect(api.retrySkippedExtractionBlocks).toHaveBeenCalledWith(book.id, "job-1"),
      );
      expect(await screen.findByText(/Wartet/)).toBeInTheDocument();
    });

    it("shows blocks without facts and retries them", async () => {
      const completed = {
        ...extractionJob,
        status: "completed" as const,
        progress: 100,
        blocks_without_facts: 1,
      };
      vi.mocked(api.getBookJobs).mockResolvedValue([completed]);
      vi.spyOn(api, "retrySkippedExtractionBlocks").mockResolvedValue({
        ...completed,
        status: "pending",
      });
      render(<App />);

      expect(await screen.findByText("Abschnitte ohne Fakten: 1")).toBeInTheDocument();
      expect(screen.queryByText(/übersprungen/)).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Fehlendes wiederholen" }));

      await waitFor(() =>
        expect(api.retrySkippedExtractionBlocks).toHaveBeenCalledWith(book.id, "job-1"),
      );
    });

    it("shows skipped summaries and retries them with the skipped blocks", async () => {
      const completed = {
        ...extractionJob,
        status: "completed" as const,
        progress: 100,
        skipped_summaries: 1,
      };
      vi.mocked(api.getBookJobs).mockResolvedValue([completed]);
      vi.spyOn(api, "retrySkippedExtractionBlocks").mockResolvedValue({
        ...completed,
        status: "pending",
      });
      render(<App />);

      expect(await screen.findByText("Zusammenfassung für 1 Kapitel übersprungen")).toBeInTheDocument();
      expect(screen.queryByText(/Abschnitte übersprungen/)).not.toBeInTheDocument();
      fireEvent.click(
        screen.getByRole("button", { name: "Fehlendes wiederholen" }),
      );

      await waitFor(() =>
        expect(api.retrySkippedExtractionBlocks).toHaveBeenCalledWith(book.id, "job-1"),
      );
    });

    it("rewrites the summaries of a finished extraction after a confirmation", async () => {
      const completed = { ...extractionJob, status: "completed" as const, progress: 100 };
      vi.mocked(api.getBookJobs).mockResolvedValue([completed]);
      vi.spyOn(api, "rewriteSummaries").mockResolvedValue({ ...completed, status: "pending" });
      render(<App />);

      expect(await screen.findByText(/Abgeschlossen/)).toBeInTheDocument();
      await clickMenuItem("Zusammenfassungen neu schreiben");
      const dialog = await screen.findByRole("dialog", {
        name: "Zusammenfassungen neu schreiben",
      });
      expect(dialog).toHaveTextContent("Die Notizen selbst bleiben erhalten");
      expect(dialog).toHaveTextContent("Kosten für KI-Aufrufe");
      expect(api.rewriteSummaries).not.toHaveBeenCalled();
      fireEvent.click(within(dialog).getByRole("button", { name: "Neu schreiben" }));

      await waitFor(() => expect(api.rewriteSummaries).toHaveBeenCalledWith(book.id, "job-1"));
      expect(await screen.findByText(/Wartet/)).toBeInTheDocument();
    });

    it("offers no summary rewrite while an extraction is unfinished", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, status: "error", error_code: "ExtractionCancelled" },
      ]);
      render(<App />);

      expect(await screen.findByText(/Abgebrochen/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: /Aktionen/ }));
      expect(
        screen.getByRole("menuitem", { name: "Zusammenfassungen neu schreiben" }),
      ).toHaveAttribute("aria-disabled", "true");
    });

    it("shows no skipped-block notice when nothing was skipped", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, status: "completed", progress: 100 },
      ]);
      render(<App />);

      expect(await screen.findByText(/Abgeschlossen/)).toBeInTheDocument();
      expect(screen.queryByText(/übersprungen/)).not.toBeInTheDocument();
    });

    it.each([
      { choice: "Notizen behalten", keep: true },
      { choice: "Notizen verwerfen", keep: false },
    ])("cancels after asking what happens to the notes: $choice", async ({ choice, keep }) => {
      vi.mocked(api.getBookJobs)
        .mockResolvedValueOnce([{ ...running, lease_expires_at: "2999-01-01T00:00:00Z" }])
        .mockResolvedValue([]);
      vi.spyOn(api, "cancelExtractionJob").mockResolvedValue();
      render(<App />);

      expect(await screen.findByText(/Läuft/)).toBeInTheDocument();
      await clickMenuItem("Extraktion abbrechen…");
      const dialog = await screen.findByRole("dialog", { name: "Extraktion abbrechen?" });
      expect(dialog).toHaveTextContent("Verworfene Notizen werden gelöscht");
      expect(api.cancelExtractionJob).not.toHaveBeenCalled();
      fireEvent.click(within(dialog).getByRole("button", { name: choice }));

      await waitFor(() =>
        expect(api.cancelExtractionJob).toHaveBeenCalledWith(book.id, "job-1", keep),
      );
      await waitFor(() => expect(screen.queryByText(/Läuft/)).not.toBeInTheDocument());
    });

    it("does not cancel when the dialog is dismissed", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...running, lease_expires_at: "2999-01-01T00:00:00Z" },
      ]);
      vi.spyOn(api, "cancelExtractionJob").mockResolvedValue();
      render(<App />);

      await clickMenuItem("Extraktion abbrechen…");
      const dialog = await screen.findByRole("dialog", { name: "Extraktion abbrechen?" });
      fireEvent.click(within(dialog).getByRole("button", { name: "Zurück" }));

      expect(api.cancelExtractionJob).not.toHaveBeenCalled();
    });

    it("shows a cancelled extraction as cancelled, not as a failure, and offers to continue", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        {
          ...extractionJob,
          status: "error",
          progress: 40,
          error_code: "ExtractionCancelled",
          error: "Extraktion abgebrochen.",
        },
      ]);
      render(<App />);

      expect(await screen.findByText(/Abgebrochen, bisherige Notizen/)).toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      await openExtraction();
      expect(screen.getByRole("button", { name: "Extraktion fortsetzen" })).toBeInTheDocument();
    });

    it("offers nothing to pause or cancel without a running extraction", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, status: "completed", progress: 100 },
      ]);
      render(<App />);

      await openBookMenu();
      await waitFor(() =>
        expect(screen.getByRole("menuitem", { name: "Neu extrahieren" })).not.toHaveAttribute(
          "aria-disabled",
        ),
      );
      for (const name of ["Extraktion pausieren", "Extraktion abbrechen…"]) {
        expect(screen.getByRole("menuitem", { name })).toHaveAttribute("aria-disabled", "true");
      }
    });

    it("explains why a pause failed", async () => {
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...running, lease_expires_at: "2999-01-01T00:00:00Z" },
      ]);
      vi.spyOn(api, "pauseExtractionJob").mockRejectedValue(
        new api.ApiError("x", "extraction_job_cancelling"),
      );
      render(<App />);

      await clickMenuItem("Extraktion pausieren");

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Die Extraktion wird gerade abgebrochen.",
      );
    });
  });

  describe("book card status during an extraction", () => {
    const running = {
      ...extractionJob,
      status: "running" as const,
      progress: 40,
      lease_expires_at: "2999-01-01T00:00:00Z",
    };

    beforeEach(() => {
      vi.mocked(api.getChapters).mockResolvedValue([
        { id: "c0", book_id: book.id, index: 0, title: "Kapitel", start_position: 0, end_position: 0 },
      ]);
    });

    it.each([
      {
        ending: "completes",
        laterJobs: [{ ...running, status: "completed" as const, progress: 100 }],
        laterStatus: "ready",
        label: "Bereit",
      },
      { ending: "disappears", laterJobs: [], laterStatus: "parsed", label: "Bereit zum Lesen" },
      {
        ending: "fails",
        laterJobs: [{ ...running, status: "error" as const, error_code: "ValueError" }],
        laterStatus: "error",
        label: "Fehler",
      },
    ])(
      "updates the card label without a reload when the polled job $ending",
      async ({ laterJobs, laterStatus, label }) => {
        vi.mocked(api.getBooks)
          .mockResolvedValueOnce([{ ...book, status: "extracting" }])
          .mockResolvedValue([{ ...book, status: laterStatus }]);
        vi.mocked(api.getBookJobs)
          .mockResolvedValueOnce([running])
          .mockResolvedValue(laterJobs);
        render(<App />);

        expect(
          await screen.findByText(/Notizen werden erstellt/),
        ).toBeInTheDocument();

        expect(
          await screen.findByText(`Test Author · ${label}`, {}, { timeout: 3000 }),
        ).toBeInTheDocument();
        expect(api.getBooks).toHaveBeenCalledTimes(2);
      },
    );

    it("updates the card label when an extraction is started", async () => {
      vi.mocked(api.getBooks)
        .mockResolvedValueOnce([book])
        .mockResolvedValue([{ ...book, status: "extracting" }]);
      vi.mocked(api.getBookJobs).mockResolvedValueOnce([]).mockResolvedValue([running]);
      vi.mocked(api.startExtractionJob).mockResolvedValue(running);
      render(<App />);

      await openExtraction();
      fireEvent.click(screen.getByRole("button", { name: "Extraktion starten" }));

      expect(
        await screen.findByText("Test Author · Notizen werden erstellt"),
      ).toBeInTheDocument();
    });

    it("does not reload the library just because the job status was loaded", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([{ ...book, status: "ready" }]);
      vi.mocked(api.getBookJobs).mockResolvedValue([
        { ...extractionJob, status: "completed", progress: 100 },
      ]);
      render(<App />);

      expect(await screen.findByText(/Abgeschlossen/)).toBeInTheDocument();
      expect(api.getBooks).toHaveBeenCalledTimes(1);
    });
  });

  describe("series in the library", () => {
    const saga = { id: "series-1", name: "Saga", created_at: "2026-11-10T00:00:00Z" };
    const inSaga = (id: string, title: string, volume: number): api.Book => ({
      ...book,
      id,
      title,
      series_id: saga.id,
      series_name: saga.name,
      series_volume: volume,
    });

    async function openSeriesDialog() {
      await openBookMenu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Reihe zuordnen…" }));
      return screen.findByRole("dialog");
    }

    it("lists the books of a series together, in volume order", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([
        { ...book, id: "c", title: "Loses Buch" },
        inSaga("b", "Zweiter Band", 2),
        inSaga("a", "Erster Band", 1),
      ]);
      render(<App />);

      await screen.findByText("Erster Band");

      expect(
        screen.getAllByRole("heading", { level: 3 }).map((item) => item.textContent),
      ).toEqual(["Saga", "Erster Band", "Zweiter Band", "Ohne Reihe", "Loses Buch"]);
      expect(screen.getByText(/Saga · Band 1/)).toBeInTheDocument();
    });

    it("keeps a library without series ungrouped", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      render(<App />);

      await screen.findByText(book.title);

      expect(screen.queryByText("Ohne Reihe")).not.toBeInTheDocument();
    });

    it("creates a series and assigns the book to it", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      vi.spyOn(api, "getSeries").mockResolvedValue([]);
      vi.spyOn(api, "createSeries").mockResolvedValue(saga);
      vi.spyOn(api, "setBookSeries").mockResolvedValue(inSaga(book.id, book.title, 2));
      render(<App />);

      const dialog = await openSeriesDialog();
      fireEvent.change(within(dialog).getByLabelText("Name der neuen Reihe"), {
        target: { value: " Saga " },
      });
      fireEvent.change(within(dialog).getByLabelText("Band"), { target: { value: "2" } });
      vi.mocked(api.getBooks).mockResolvedValue([inSaga(book.id, book.title, 2)]);
      fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));

      await waitFor(() => expect(api.setBookSeries).toHaveBeenCalledWith(book.id, saga.id, 2));
      expect(api.createSeries).toHaveBeenCalledWith("Saga");
      expect(await screen.findByText(/Saga · Band 2/)).toBeInTheDocument();
      await expectNoDialog();
    });

    it("assigns the book to an existing series without creating one", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      vi.spyOn(api, "getSeries").mockResolvedValue([saga]);
      vi.spyOn(api, "createSeries").mockResolvedValue(saga);
      vi.spyOn(api, "setBookSeries").mockResolvedValue(inSaga(book.id, book.title, 3));
      render(<App />);

      const dialog = await openSeriesDialog();
      await waitFor(() => expect(within(dialog).getByLabelText("Reihe")).toHaveValue(saga.id));
      fireEvent.change(within(dialog).getByLabelText("Band"), { target: { value: "3" } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));

      await waitFor(() => expect(api.setBookSeries).toHaveBeenCalledWith(book.id, saga.id, 3));
      expect(api.createSeries).not.toHaveBeenCalled();
    });

    it("removes a book from its series", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([inSaga(book.id, book.title, 1)]);
      vi.spyOn(api, "getSeries").mockResolvedValue([saga]);
      vi.spyOn(api, "removeBookFromSeries").mockResolvedValue(book);
      render(<App />);

      const dialog = await openSeriesDialog();
      expect(within(dialog).getByLabelText("Band")).toHaveValue(1);
      fireEvent.click(within(dialog).getByRole("button", { name: "Aus Reihe entfernen" }));

      await waitFor(() => expect(api.removeBookFromSeries).toHaveBeenCalledWith(book.id));
      await expectNoDialog();
    });

    it("keeps the dialog open and explains a taken volume number", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      vi.spyOn(api, "getSeries").mockResolvedValue([saga]);
      vi.spyOn(api, "setBookSeries").mockRejectedValue(
        new api.ApiError("taken", "series_volume_taken"),
      );
      render(<App />);

      const dialog = await openSeriesDialog();
      await waitFor(() => expect(within(dialog).getByLabelText("Reihe")).toHaveValue(saga.id));
      fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));

      expect(await within(dialog).findByRole("alert")).toHaveTextContent(
        "Diese Bandnummer ist in der Reihe bereits vergeben.",
      );
      expect(dialog).toBeInTheDocument();
    });

    it("only offers saving a new series with a name", async () => {
      vi.mocked(api.getBooks).mockResolvedValue([book]);
      vi.spyOn(api, "getSeries").mockResolvedValue([]);
      render(<App />);

      const dialog = await openSeriesDialog();

      await waitFor(() =>
        expect(within(dialog).getByRole("button", { name: "Speichern" })).toBeDisabled(),
      );
    });
  });

  it("uses a saved dark theme on startup", () => {
    window.localStorage.setItem("ui-theme", "dark");

    render(<App />);
    openSettings();

    expect(
      screen.getByRole("combobox", { name: "Darstellung" }),
    ).toHaveTextContent("Dunkel");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("explains that library data requires a server connection while offline", () => {
    vi.mocked(api.getBooks)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([book]);
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: false,
    });

    render(<App />);

    expect(
      screen.getByText(/Du bist offline/),
    ).toBeInTheDocument();

    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: true,
    });
    act(() => window.dispatchEvent(new Event("online")));

    expect(screen.queryByText(/Du bist offline/)).not.toBeInTheDocument();
    return waitFor(() => {
      expect(screen.getByRole("heading", { name: "Test Book" })).toBeVisible();
      expect(api.getBooks).toHaveBeenCalledTimes(2);
    });
  });

  it("keeps the existing library visible when a refresh fails and retries", async () => {
    vi.mocked(api.getBooks)
      .mockReset()
      .mockResolvedValueOnce([book])
      .mockRejectedValueOnce(new Error("server unavailable"))
      .mockResolvedValueOnce([book]);

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Test Book" })).toBeVisible();

    openSettings();
    await selectMuiOption("Sprache", "English");
    fireEvent.click(screen.getByRole("button", { name: "Back to library" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request failed.",
    );
    expect(screen.getByRole("heading", { name: "Test Book" })).toBeVisible();
    expect(screen.queryByText(/No books yet/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
    expect(screen.getByRole("heading", { name: "Test Book" })).toBeVisible();
    expect(api.getBooks).toHaveBeenCalledTimes(3);
  });

  it("defaults to German and persists the selected interface language", async () => {
    const { unmount } = render(<App />);

    expect(
      screen.getByRole("heading", { name: "Spoilerfreier Lesebegleiter" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/aktuellen Leseposition/)).toBeInTheDocument();

    openSettings();
    await selectMuiOption("Sprache", "English");

    expect(
      screen.getByRole("heading", { name: "Spoiler-Free Reading Assistant" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/current reading position/)).toBeInTheDocument();
    expect(window.localStorage.getItem("ui-language")).toBe("en");

    unmount();
    render(<App />);
    expect(
      screen.getByRole("heading", { name: "Spoiler-Free Reading Assistant" }),
    ).toBeInTheDocument();
  });

  it("uploads a book and restores the reader to its saved paragraph", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks)
      .mockResolvedValueOnce([])
      .mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
      {
        id: "chapter-2",
        book_id: book.id,
        index: 1,
        title: "Second chapter",
        start_position: 2,
        end_position: 3,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 3,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-2",
      book_id: book.id,
      index: 1,
      title: "Second chapter",
      start_position: 2,
      end_position: 3,
      paragraphs: [
        {
          id: "paragraph-2",
          chapter_id: "chapter-2",
          position: 2,
          text: "A paragraph.",
        },
        {
          id: "paragraph-3",
          chapter_id: "chapter-2",
          position: 3,
          text: "The restored paragraph.",
        },
      ],
    });

    render(<App />);
    await screen.findByText(/Noch keine Bücher/);

    openUpload();
    const file = new File(["epub"], "test.epub", {
      type: "application/epub+zip",
    });
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));

    await expectNoDialog();
    await screen.findByRole("heading", { name: "Test Book" });
    expect(api.uploadBook).toHaveBeenCalledWith(file, false, {
      kind: "fiction",
      subject: null,
    });
    fireEvent.click(screen.getByRole("button", { name: "Lesen" }));

    expect(await screen.findByText("The restored paragraph.")).toBeInTheDocument();
    expectReadingPosition(100);
    expect(api.getChapterContent).toHaveBeenCalledWith(book.id, "chapter-2");

    await waitFor(() => {
      expect(api.saveReadingProgress).toHaveBeenCalledWith(book.id, 3);
    });
    vi.mocked(api.saveReadingProgress).mockClear();
    await openPosition();
    vi.useFakeTimers();

    fireEvent.change(screen.getByLabelText("Kapitel für Notizen"), {
      target: { value: "chapter-1" },
    });
    expect(screen.queryByLabelText("Absatz im Kapitel")).not.toBeInTheDocument();
    applyPosition();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(api.saveReadingProgress).not.toHaveBeenCalled();
    vi.useRealTimers();
    await expectNoDialog();
    expect(
      screen.getByRole("button", { name: "Manuell: 0 %" }),
    ).toBeInTheDocument();

    const manual = await openPosition();
    expect(screen.getByText(/Manuelle Position aktiv/)).toHaveTextContent(
      "Manuelle Position aktiv",
    );
    expect(manual).toHaveTextContent("Position für Notizen: 1 von 4");
    expect(manual).toHaveTextContent("Leseposition: 4 von 4");
    fireEvent.change(screen.getByLabelText("Eingabemethode"), {
      target: { value: "percentage" },
    });
    fireEvent.change(screen.getByLabelText("Fortschritt in Prozent"), {
      target: { value: "101" },
    });
    applyPosition();
    expect(screen.getByRole("alert")).toHaveTextContent("zwischen 0 und 100");

    fireEvent.change(screen.getByLabelText("Fortschritt in Prozent"), {
      target: { value: "50" },
    });
    applyPosition();
    await expectNoDialog();
    expect(await openPosition()).toHaveTextContent(
      "Position für Notizen: 3 von 4",
    );
    fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
    await expectNoDialog();
    fireEvent.click(
      screen.getByRole("button", { name: "Reader-Position verwenden" }),
    );
    expectReadingPosition(100);
    expect(await openPosition()).toHaveTextContent(
      "Folgt der aktuellen Leseposition",
    );
    fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
    await expectNoDialog();

    const readerScroll = document.querySelector(".reader-text");
    const firstParagraph = screen.getByText("A paragraph.");
    expect(readerScroll).not.toBeNull();
    vi.spyOn(readerScroll as HTMLDivElement, "getBoundingClientRect").mockReturnValue(
      { top: 0, bottom: 100 } as DOMRect,
    );
    vi.spyOn(firstParagraph, "getBoundingClientRect").mockReturnValue({
      top: 10,
      bottom: 40,
    } as DOMRect);
    Object.defineProperty(window, "scrollY", {
      configurable: true,
      value: -10,
    });
    TestIntersectionObserver.latest.trigger(firstParagraph);

    await waitFor(() => {
      expect(api.saveReadingProgress).toHaveBeenCalledWith(book.id, 2);
    });
  });

  it("keeps the library selection and notices while a book is open", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.uploadBook).mockRejectedValue(new Error("offline"));
    render(<App />);
    await screen.findByRole("heading", { name: "Test Book" });
    openUpload();
    fireEvent.change(screen.getByLabelText("EPUB-Datei auswählen"), {
      target: { files: [new File(["epub"], "kept.epub")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "EPUB hochladen" }));
    await screen.findByRole("alert");

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    await expectNoDialog();

    fireEvent.click(screen.getByRole("button", { name: "Lesen" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Zurück zur Bibliothek" }),
    );

    await screen.findByRole("heading", { name: "Test Book" });
    openUpload();
    expect(screen.getByText("kept.epub")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "EPUB hochladen" })).toBeEnabled();
  });

  it("reports a failed progress save and saves again on retry", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "Chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 1,
    });
    vi.mocked(api.saveReadingProgress).mockRejectedValueOnce(new Error("offline"));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));

    const alert = await screen.findByRole("alert", {}, { timeout: 2000 });
    expect(alert).toHaveTextContent("Leseposition konnte nicht gespeichert werden");
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));

    await waitFor(
      () => expect(api.saveReadingProgress).toHaveBeenCalledTimes(2),
      { timeout: 2000 },
    );
    expect(api.saveReadingProgress).toHaveBeenLastCalledWith(book.id, 1);
    await waitFor(() =>
      expect(screen.queryByRole("alert")).not.toBeInTheDocument(),
    );
  });

  it("keeps the restored position until the reader is scrolled", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "Chapter",
        start_position: 0,
        end_position: 2,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 2,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "Chapter",
      start_position: 0,
      end_position: 2,
      paragraphs: [0, 1, 2].map((position) => ({
        id: `paragraph-${position}`,
        chapter_id: "chapter-1",
        position,
        text: `Paragraph ${position}.`,
      })),
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    const previous = await screen.findByText("Paragraph 1.");
    await waitFor(() => expect(scrollIntoView).toHaveBeenCalled());
    // An animated restore would be observed halfway through.
    expect(scrollIntoView).toHaveBeenCalledWith({
      block: "start",
      behavior: "instant",
    });

    // The previous paragraph stays visible, as at the end of a chapter.
    const container = document.querySelector(".reader-text") as HTMLDivElement;
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue(
      { top: 0, bottom: 100 } as DOMRect,
    );
    vi.spyOn(screen.getByText("Paragraph 0."), "getBoundingClientRect")
      .mockReturnValue({ top: -80, bottom: -20 } as DOMRect);
    vi.spyOn(previous, "getBoundingClientRect").mockReturnValue(
      { top: -10, bottom: 20 } as DOMRect,
    );
    vi.spyOn(screen.getByText("Paragraph 2."), "getBoundingClientRect")
      .mockReturnValue({ top: 30, bottom: 60 } as DOMRect);
    act(() => TestIntersectionObserver.latest.trigger(previous));

    expectReadingPosition(100);
    await waitFor(
      () => expect(api.saveReadingProgress).toHaveBeenCalledWith(book.id, 2),
      { timeout: 2000 },
    );

    Object.defineProperty(window, "scrollY", {
      configurable: true,
      value: -5,
    });
    act(() => TestIntersectionObserver.latest.trigger(previous));

    expectReadingPosition(50);
    await waitFor(
      () =>
        expect(api.saveReadingProgress).toHaveBeenLastCalledWith(book.id, 1),
      { timeout: 2000 },
    );
    expect(api.saveReadingProgress).toHaveBeenCalledTimes(2);
  });

  it.each([
    { name: "a saved position of 0", saved: 0, selectFirstChapter: false },
    { name: "a book without saved progress", saved: null, selectFirstChapter: false },
    { name: "a selected chapter starting at 0", saved: 2, selectFirstChapter: true },
  ])("tracks scrolling for $name", async ({ saved, selectFirstChapter }) => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const chapters = [0, 1].map((index) => ({
      id: `chapter-${index}`,
      book_id: book.id,
      index,
      title: `Chapter ${index}`,
      start_position: index * 2,
      end_position: index * 2 + 1,
    }));
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue(chapters);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: saved,
    });
    vi.mocked(api.getChapterContent).mockImplementation(async (_, chapterId) => {
      const chapter = chapters.find(({ id }) => id === chapterId)!;
      return {
        ...chapter,
        paragraphs: [chapter.start_position, chapter.end_position].map(
          (position) => ({
            id: `paragraph-${position}`,
            chapter_id: chapter.id,
            position,
            text: `Paragraph ${position}.`,
          }),
        ),
      };
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    if (selectFirstChapter) {
      await screen.findByText("Paragraph 2.");
      fireEvent.change(screen.getByLabelText("Kapitel auswählen"), {
        target: { value: "chapter-0" },
      });
    }
    const first = await screen.findByText("Paragraph 0.");
    await waitFor(() => expect(scrollIntoView.mock.contexts).toContain(first));
    const next = screen.getByText("Paragraph 1.");

    const container = document.querySelector(".reader-text") as HTMLDivElement;
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue(
      { top: 0, bottom: 100 } as DOMRect,
    );
    vi.spyOn(first, "getBoundingClientRect")
      .mockReturnValue({ top: -80, bottom: -20 } as DOMRect);
    vi.spyOn(next, "getBoundingClientRect").mockReturnValue(
      { top: 10, bottom: 40 } as DOMRect,
    );
    Object.defineProperty(window, "scrollY", {
      configurable: true,
      value: 90,
    });
    act(() => TestIntersectionObserver.latest.trigger(next));

    expectReadingPosition(33);
    await waitFor(
      () =>
        expect(api.saveReadingProgress).toHaveBeenLastCalledWith(book.id, 1),
      { timeout: 2000 },
    );
  });

  it.each([
    { name: "returning to the reader", selectChapter: null, shown: 2, next: 1 },
    { name: "selecting a chapter in another view", selectChapter: "chapter-1", shown: 3, next: 4 },
  ])("tracks the shown position after $name", async ({ selectChapter, shown, next }) => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const chapters = [0, 1].map((index) => ({
      id: `chapter-${index}`,
      book_id: book.id,
      index,
      title: `Chapter ${index}`,
      start_position: index * 3,
      end_position: index * 3 + 2,
    }));
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue(chapters);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 1,
    });
    vi.mocked(api.getChapterContent).mockImplementation(async (_, chapterId) => {
      const chapter = chapters.find(({ id }) => id === chapterId)!;
      return {
        ...chapter,
        paragraphs: [0, 1, 2].map((offset) => {
          const position = chapter.start_position + offset;
          return {
            id: `paragraph-${position}`,
            chapter_id: chapter.id,
            position,
            text: `Paragraph ${position}.`,
          };
        }),
      };
    });
    const scrollTo = (paragraph: HTMLElement) => {
      const container = document.querySelector(".reader-text") as HTMLDivElement;
      vi.spyOn(container, "getBoundingClientRect").mockReturnValue(
        { top: 0, bottom: 100 } as DOMRect,
      );
      container.querySelectorAll("p").forEach((other) => {
        vi.spyOn(other, "getBoundingClientRect").mockReturnValue(
          (other === paragraph
            ? { top: 10, bottom: 40 }
            : { top: -80, bottom: -20 }) as DOMRect,
        );
      });
      Object.defineProperty(window, "scrollY", {
        configurable: true,
        // A restore leaves the page elsewhere than the next scroll does.
        value: 90 + Number(paragraph.dataset.readingPosition),
      });
      act(() => TestIntersectionObserver.latest.trigger(paragraph));
    };

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    const initial = await screen.findByText("Paragraph 1.");
    await waitFor(() => expect(scrollIntoView.mock.contexts).toContain(initial));
    scrollTo(screen.getByText("Paragraph 2."));

    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    if (selectChapter) {
      fireEvent.change(screen.getByLabelText("Kapitel auswählen"), {
        target: { value: selectChapter },
      });
      await waitFor(() => expect(api.getChapterContent).toHaveBeenCalledTimes(2));
    }
    scrollIntoView.mockClear();
    fireEvent.click(screen.getByRole("tab", { name: "Lesen" }));

    const restored = await screen.findByText(`Paragraph ${shown}.`);
    await waitFor(() =>
      expect(scrollIntoView.mock.contexts).toContain(restored),
    );
    expectReadingPosition(shown * 20);
    scrollTo(screen.getByText(`Paragraph ${next}.`));

    expectReadingPosition(next * 20);
    await waitFor(
      () =>
        expect(api.saveReadingProgress).toHaveBeenLastCalledWith(
          book.id,
          next,
        ),
      { timeout: 2000 },
    );
  });

  it("looks up the entered term at the manual position and renders result data as text", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 1,
      paragraphs: [
        {
          id: "paragraph-0",
          chapter_id: "chapter-1",
          position: 0,
          text: "Liora enters the room.",
        },
        {
          id: "paragraph-1",
          chapter_id: "chapter-1",
          position: 1,
          text: "She notices a map.",
        },
      ],
    });
    const lookupResponse: api.EntityLookupResponse = {
      query: "Liora",
      position: 1,
      matches: [
        {
          entity: {
            id: "entity-1",
            type: "person",
            canonical_name: "Liora",
            first_position: 0,
          },
          aliases: [{ alias: "the traveler", first_position: 1 }],
          summaries: [],
          facts: [
            {
              id: "fact-1",
              text: "<script>not executable</script>",
              kind: "description",
              position: 1,
              chapter_id: "chapter-1",
              chapter_index: 0,
              chapter_title: "First chapter",
              source_excerpt: "<img src=x onerror=alert(1)>",
            },
          ],
          relationships: [],
        },
      ],
    };
    let resolveLookup!: (response: api.EntityLookupResponse) => void;
    vi.spyOn(api, "lookupBookEntity").mockReturnValue(
      new Promise((resolve) => {
        resolveLookup = resolve;
      }),
    );

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    await screen.findByText("She notices a map.");

    await applyManualChapter("chapter-1");
    await openLookup();
    fireEvent.change(screen.getByLabelText("Figur, Ort oder Begriff"), {
      target: { value: "Liora" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));
    fireEvent.submit(
      screen.getByLabelText("Figur, Ort oder Begriff").closest("form")!,
    );
    expect(api.lookupBookEntity).toHaveBeenCalledTimes(1);
    resolveLookup(lookupResponse);

    expect(
      await screen.findByRole("heading", { name: "Liora" }),
    ).toBeInTheDocument();
    expect(api.lookupBookEntity).toHaveBeenCalledWith(book.id, "Liora", 0);
    expect(screen.getByText("<script>not executable</script>")).toBeInTheDocument();
    const factSource = screen.getByText("<img src=x onerror=alert(1)>");
    expect(factSource).not.toBeVisible();
    fireEvent.click(screen.getByText("Textbeleg"));
    expect(factSource).toBeVisible();
    expect(document.querySelector("script, img")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Zur Stelle im Buch" }),
    );
    // A source jump shows the passage without moving the reading position.
    expect(screen.getByText("She notices a map.")).toHaveAttribute(
      "aria-current",
      "location",
    );
    await expectNoDialog();
    expect(await openPosition()).toHaveTextContent("Leseposition: 1 von 2");
  });

  it("exports notes at the active notes position in JSON and Markdown", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 1,
      paragraphs: [],
    });
    vi.mocked(api.getBookNotesExport).mockResolvedValue({
      book_id: book.id,
      title: "<Test Book>",
      author: "Test Author",
      language: "en",
      position: 1,
      story_summaries: [],
      chapters: [],
      entities: [
        {
          id: "entity-1",
          type: "person",
          canonical_name: "<Liora>",
          first_position: 0,
          aliases: [{ alias: "*Traveler*", first_position: 1 }],
          summaries: [],
          facts: [
            {
              id: "fact-1",
              text: "Finds a key.",
              kind: "event",
              position: 1,
              chapter_id: "chapter-1",
              chapter_index: 0,
              chapter_title: "First chapter",
              source_excerpt: "<img src=x onerror=alert(1)>",
            },
          ],
        },
      ],
      relationships: [],
      events: [],
    });
    const downloads: string[] = [];
    const createdBlobs: Blob[] = [];
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn((blob: Blob) => {
        createdBlobs.push(blob);
        return "blob:test";
      }),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      downloads.push(this.download);
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    await applyManualChapter("chapter-1");

    exportNotes("JSON herunterladen");
    await waitFor(() => {
      expect(api.getBookNotesExport).toHaveBeenCalledWith(book.id, 0);
    });
    await waitFor(() => expect(downloads).toHaveLength(1));
    exportNotes("Markdown herunterladen");
    await waitFor(() => {
      expect(api.getBookNotesExport).toHaveBeenCalledTimes(2);
    });

    expect(downloads).toEqual(["test-book-notes.json", "test-book-notes.md"]);
    expect(createdBlobs).toHaveLength(2);
    expect(createdBlobs[0].type).toBe("application/json;charset=utf-8");
    expect(createdBlobs[1].type).toBe("text/markdown;charset=utf-8");
    const markdown = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(createdBlobs[1]);
    });
    expect(markdown).toContain("# &lt;Test Book&gt;");
    expect(markdown).toContain("### &lt;Liora&gt;");
    expect(markdown).toContain("\\*Traveler\\*");
    expect(markdown).toContain("&lt;img src=x onerror=alert\\(1\\)&gt;");
  });

  it("prefills selected text and searches using the selected paragraph position", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 1,
      paragraphs: [
        {
          id: "paragraph-0",
          chapter_id: "chapter-1",
          position: 0,
          text: "Liora enters the room.",
        },
        {
          id: "paragraph-1",
          chapter_id: "chapter-1",
          position: 1,
          text: "She notices a map.",
        },
      ],
    });
    vi.spyOn(api, "lookupBookEntity").mockResolvedValue({
      query: "notices a map",
      position: 1,
      matches: [],
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    const paragraph = await screen.findByText("She notices a map.");
    const range = document.createRange();
    range.selectNodeContents(paragraph);
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);
    fireEvent.mouseUp(screen.getByLabelText("Buchtext"));
    await openLookup();

    expect(screen.getByLabelText("Figur, Ort oder Begriff")).toHaveValue(
      "She notices a map.",
    );
    expect(screen.getByText(/Markierter Text wird an Position 2 gesucht/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    expect(await screen.findByText(/Keine passenden Einträge/)).toBeInTheDocument();
    expect(api.lookupBookEntity).toHaveBeenCalledWith(
      book.id,
      "She notices a map.",
      1,
    );
  });

  it("shows a localized error when the entity lookup fails", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 0,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 0,
      paragraphs: [],
    });
    vi.spyOn(api, "lookupBookEntity").mockRejectedValue(new Error("network down"));

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    await openLookup();
    fireEvent.change(screen.getByLabelText("Figur, Ort oder Begriff"), {
      target: { value: "Liora" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Suchen" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "Die Suche ist fehlgeschlagen. Die Anfrage ist fehlgeschlagen.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Fehlermeldung schließen" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("loads known entities and the chapter overview at the active notes position", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 1,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 1,
      paragraphs: [
        {
          id: "paragraph-0",
          chapter_id: "chapter-1",
          position: 0,
          text: "Liora enters.",
        },
        {
          id: "paragraph-1",
          chapter_id: "chapter-1",
          position: 1,
          text: "Liora finds the key.",
        },
      ],
    });
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        id: "liora",
        type: "person",
        canonical_name: "Liora",
        first_position: 0,
        aliases: [{ alias: "the traveler", first_position: 1 }],
        summaries: [],
      },
    ]);
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      position: 0,
      chapters: [
        {
          id: "chapter-1",
          index: 0,
          title: "First chapter",
          start_position: 0,
          end_position: 1,
          summary: null,
          key_points: [],
          facts: [
            {
              id: "fact-1",
              text: "Liora finds a key.",
              kind: "event",
              position: 1,
              source_excerpt: "She found a small key.",
              entity: {
                id: "liora",
                type: "person",
                canonical_name: "Liora",
                first_position: 0,
              },
            },
          ],
          relationships: [],
        },
      ],
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Kapitel" }));
    expect(await screen.findByRole("heading", { name: "First chapter" })).toBeInTheDocument();
    expect(screen.getByText("Liora:", { exact: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Lesen" }));
    await openLookup();
    const search = screen.getByRole("combobox", {
      name: "Figur, Ort oder Begriff",
    });
    fireEvent.keyDown(search, { key: "ArrowDown" });
    expect(
      await screen.findByRole("option", { name: /Liora/ }),
    ).toBeInTheDocument();
    expect(api.getBookEntities).toHaveBeenCalledWith(book.id, 0);
    await closeLookup();

    await applyManualChapter("chapter-1");

    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    expect(await screen.findByText("Liora finds a key.")).toBeInTheDocument();
    const overviewSource = screen.getByText("She found a small key.");
    expect(overviewSource).not.toBeVisible();
    fireEvent.click(screen.getByText("Textbeleg"));
    expect(overviewSource).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "Zur Stelle im Buch" }),
    );
    expect(screen.getByText("Liora finds the key.")).toHaveAttribute(
      "aria-current",
      "location",
    );
    await waitFor(() => {
      expect(api.getBookEntities).toHaveBeenCalledWith(book.id, 0);
      expect(api.getChapterOverview).toHaveBeenLastCalledWith(book.id, 0);
    });
  });

  it("shows discovered persons and their spoiler-filtered relationships", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 2,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 2,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 2,
      paragraphs: [
        {
          id: "paragraph-0",
          chapter_id: "chapter-1",
          position: 0,
          text: "Liora enters.",
        },
        {
          id: "paragraph-1",
          chapter_id: "chapter-1",
          position: 1,
          text: "Mara appears.",
        },
        {
          id: "paragraph-2",
          chapter_id: "chapter-1",
          position: 2,
          text: "They make a promise.",
        },
      ],
    });
    vi.mocked(api.getBookEntities).mockResolvedValue([
      {
        id: "liora",
        type: "person",
        canonical_name: "Liora",
        first_position: 0,
        aliases: [{ alias: "the traveler", first_position: 1 }],
        summaries: [],
      },
      {
        id: "mara",
        type: "person",
        canonical_name: "Mara",
        first_position: 1,
        aliases: [],
        summaries: [],
      },
    ]);
    vi.mocked(api.getChapterOverview).mockResolvedValue({
      position: 2,
      chapters: [
        {
          id: "chapter-1",
          index: 0,
          title: "First chapter",
          start_position: 0,
          end_position: 2,
          summary: null,
          key_points: [],
          facts: [
            {
              id: "fact-liora",
              text: "Liora keeps a secret.",
              kind: "motivation",
              position: 2,
              source_excerpt: "She kept a secret.",
              entity: {
                id: "liora",
                type: "person",
                canonical_name: "Liora",
                first_position: 0,
              },
            },
          ],
          relationships: [
            {
              id: "relationship-1",
              entity_a: {
                id: "liora",
                type: "person",
                canonical_name: "Liora",
                first_position: 0,
              },
              entity_b: {
                id: "mara",
                type: "person",
                canonical_name: "Mara",
                first_position: 1,
              },
              label: "trusts",
              position: 2,
            },
          ],
        },
      ],
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));
    fireEvent.click(
      await screen.findByRole("tab", { name: "Personen" }),
    );

    fireEvent.click(await screen.findByRole("button", { name: /^Liora/ }));
    fireEvent.click(
      screen.getByRole("button", { name: "Beziehungen zwischen Personen" }),
    );
    expect(screen.getByRole("heading", { name: /^Mara/ })).toBeInTheDocument();
    expect(screen.getByText("the traveler")).toBeInTheDocument();
    expect(screen.getByText("Liora keeps a secret.", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Liora trusts Mara")).toBeInTheDocument();
    expect(api.getBookEntities).toHaveBeenCalledWith(book.id, 2);
  });

  it("keeps the reader usable and retries when a notes request fails", async () => {
    vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
    vi.mocked(api.getBooks).mockResolvedValue([book]);
    vi.mocked(api.getChapters).mockResolvedValue([
      {
        id: "chapter-1",
        book_id: book.id,
        index: 0,
        title: "First chapter",
        start_position: 0,
        end_position: 0,
      },
    ]);
    vi.mocked(api.getReadingProgress).mockResolvedValue({
      book_id: book.id,
      current_position: 0,
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      id: "chapter-1",
      book_id: book.id,
      index: 0,
      title: "First chapter",
      start_position: 0,
      end_position: 0,
      paragraphs: [
        {
          id: "paragraph-0",
          chapter_id: "chapter-1",
          position: 0,
          text: "The reader remains available.",
        },
      ],
    });
    vi.mocked(api.getChapterOverview)
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValue({
        position: 0,
        chapters: [],
      });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Lesen" }));

    expect(await screen.findByText("The reader remains available.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Kapitel" }));
    expect(
      await screen.findByText(/Notizen konnten nicht geladen/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));

    expect(
      await screen.findByText(/Bis zu dieser Position gibt es keine Kapitelübersicht/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Lesen" }));
    expect(screen.getByText("The reader remains available.")).toBeInTheDocument();
  });
});
