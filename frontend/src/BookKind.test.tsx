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
import { App } from "./App";

const novel: api.Book = {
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

const guide: api.Book = { ...novel, kind: "nonfiction", subject: "programming" };

const job: api.ExtractionJob = {
  id: "job-1",
  book_id: novel.id,
  type: "extraction",
  status: "completed",
  progress: 100,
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

const chapters = [
  { id: "c0", book_id: novel.id, index: 0, title: "Vorwort", start_position: 0, end_position: 0 },
];

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      media: "",
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  vi.spyOn(api, "getBooks").mockResolvedValue([]);
  vi.spyOn(api, "getBookJobs").mockResolvedValue([]);
  vi.spyOn(api, "getExtractionCoverage").mockResolvedValue([]);
  vi.spyOn(api, "getChapters").mockResolvedValue(chapters);
  vi.spyOn(api, "uploadBook").mockResolvedValue({
    ...novel,
    source_hash: "hash",
    reused: false,
    error: null,
  });
  vi.spyOn(api, "updateBookKind").mockResolvedValue(guide);
  vi.spyOn(api, "reExtractBook").mockResolvedValue({ ...job, status: "pending" });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function openUpload() {
  fireEvent.click(screen.getByRole("button", { name: "Buch hinzufügen" }));
  return screen.getByRole("dialog");
}

function chooseFile(dialog: HTMLElement) {
  const file = new File(["epub"], "book.epub", { type: "application/epub+zip" });
  fireEvent.change(within(dialog).getByLabelText("EPUB-Datei auswählen"), {
    target: { files: [file] },
  });
  return file;
}

describe("book kind in the upload dialog", () => {
  it("uploads a novel by default, without a subject", async () => {
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    const dialog = openUpload();

    expect(within(dialog).getByRole("radio", { name: "Roman" })).toBeChecked();
    expect(within(dialog).queryByLabelText("Fachgebiet")).not.toBeInTheDocument();
    const file = chooseFile(dialog);
    fireEvent.click(within(dialog).getByRole("button", { name: "EPUB hochladen" }));

    await waitFor(() =>
      expect(api.uploadBook).toHaveBeenCalledWith(file, false, {
        kind: "fiction",
        subject: null,
      }),
    );
  });

  it("needs a subject for a non-fiction book before it can be uploaded", async () => {
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    const dialog = openUpload();
    const file = chooseFile(dialog);
    const upload = within(dialog).getByRole("button", { name: "EPUB hochladen" });
    expect(upload).toBeEnabled();

    fireEvent.click(within(dialog).getByRole("radio", { name: "Sachbuch" }));

    const subject = within(dialog).getByLabelText("Fachgebiet");
    expect(subject).toHaveValue("");
    expect(
      within(subject).getAllByRole("option").map((option) => option.textContent),
    ).toEqual(["Fachgebiet wählen…", "Programmierung", "Finanzen", "Kindererziehung"]);
    expect(upload).toBeDisabled();

    fireEvent.change(subject, { target: { value: "finance" } });
    expect(upload).toBeEnabled();
    fireEvent.click(upload);

    await waitFor(() =>
      expect(api.uploadBook).toHaveBeenCalledWith(file, false, {
        kind: "nonfiction",
        subject: "finance",
      }),
    );
  });

  it("forgets the subject when switching back to a novel or closing the dialog", async () => {
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    let dialog = openUpload();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Sachbuch" }));
    fireEvent.change(within(dialog).getByLabelText("Fachgebiet"), {
      target: { value: "programming" },
    });

    fireEvent.click(within(dialog).getByRole("radio", { name: "Roman" }));
    expect(within(dialog).queryByLabelText("Fachgebiet")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Sachbuch" }));
    expect(within(dialog).getByLabelText("Fachgebiet")).toHaveValue("");

    fireEvent.click(within(dialog).getByRole("button", { name: "Abbrechen" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    dialog = openUpload();
    expect(within(dialog).getByRole("radio", { name: "Roman" })).toBeChecked();
    expect(within(dialog).queryByLabelText("Fachgebiet")).not.toBeInTheDocument();
  });
});

describe("book kind on the book card", () => {
  async function openMenu() {
    fireEvent.click(await screen.findByRole("button", { name: /Aktionen für/ }));
  }

  async function openChangeDialog() {
    await openMenu();
    const item = screen.getByRole("menuitem", { name: "Buchart ändern…" });
    await waitFor(() => expect(item).not.toHaveAttribute("aria-disabled"));
    fireEvent.click(item);
    return screen.findByRole("dialog", { name: /Buchart ändern/ });
  }

  it("labels the kind and, for non-fiction, the subject", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([novel, { ...guide, id: "book-2", title: "Guide" }]);
    render(<App />);

    expect(await screen.findByText("Roman", { selector: ".MuiChip-label" })).toBeInTheDocument();
    expect(screen.getByText("Sachbuch · Programmierung")).toBeInTheDocument();
  });

  it("prefills the change dialog with the current kind and subject", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([guide]);
    render(<App />);

    const dialog = await openChangeDialog();

    expect(within(dialog).getByRole("radio", { name: "Sachbuch" })).toBeChecked();
    expect(within(dialog).getByLabelText("Fachgebiet")).toHaveValue("programming");
  });

  it("changes the kind of a book without notes directly", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([novel]);
    render(<App />);
    const dialog = await openChangeDialog();
    const save = within(dialog).getByRole("button", { name: "Speichern" });
    expect(save).toBeDisabled();

    fireEvent.click(within(dialog).getByRole("radio", { name: "Sachbuch" }));
    expect(save).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Fachgebiet"), {
      target: { value: "programming" },
    });
    vi.mocked(api.getBooks).mockResolvedValue([guide]);
    fireEvent.click(save);

    await waitFor(() =>
      expect(api.updateBookKind).toHaveBeenCalledWith(novel.id, {
        kind: "nonfiction",
        subject: "programming",
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(api.reExtractBook).not.toHaveBeenCalled();
    expect(await screen.findByText("Sachbuch · Programmierung")).toBeInTheDocument();
  });

  it("re-extracts the whole book when the book has notes", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([guide]);
    vi.mocked(api.updateBookKind).mockRejectedValue(
      new api.ApiError("has notes", "book_has_notes"),
    );
    render(<App />);
    const dialog = await openChangeDialog();
    fireEvent.change(within(dialog).getByLabelText("Fachgebiet"), {
      target: { value: "finance" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));

    expect(await within(dialog).findByText(/Notizen.*verworfen.*ganze Buch/)).toBeInTheDocument();
    expect(api.reExtractBook).not.toHaveBeenCalled();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Verwerfen und neu extrahieren" }),
    );

    await waitFor(() =>
      expect(api.reExtractBook).toHaveBeenCalledWith(guide.id, 0, null, {
        kind: "nonfiction",
        subject: "finance",
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText(/Wartet/)).toBeInTheDocument();
  });

  it("explains that a series cannot mix kinds", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([novel]);
    vi.mocked(api.updateBookKind).mockRejectedValue(
      new api.ApiError("backend text", "series_kind_mismatch"),
    );
    render(<App />);
    const dialog = await openChangeDialog();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Sachbuch" }));
    fireEvent.change(within(dialog).getByLabelText("Fachgebiet"), {
      target: { value: "finance" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));

    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("Die Buchart konnte nicht geändert werden.");
    expect(alert).toHaveTextContent("Reihe");
    expect(alert).not.toHaveTextContent("backend text");
    expect(screen.getByRole("dialog", { name: /Buchart ändern/ })).toBeInTheDocument();
  });

  it("disables the change while an extraction job is active", async () => {
    vi.mocked(api.getBooks).mockResolvedValue([novel]);
    vi.mocked(api.getBookJobs).mockResolvedValue([{ ...job, status: "running", progress: 10 }]);
    render(<App />);

    await openMenu();

    await waitFor(() =>
      expect(screen.getByRole("menuitem", { name: "Buchart ändern…" })).toHaveAttribute(
        "aria-disabled",
        "true",
      ),
    );
  });
});
