import {
  cleanup,
  fireEvent,
  render,
  screen,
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
  end_position: 0,
};

const STORAGE_KEY = "ui-reading-settings";

beforeEach(() => {
  window.localStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.spyOn(api, "getChapters").mockResolvedValue([chapter]);
  vi.spyOn(api, "getReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 0,
  });
  vi.spyOn(api, "getChapterContent").mockResolvedValue({
    ...chapter,
    paragraphs: [
      { id: "paragraph-0", chapter_id: chapter.id, position: 0, text: "Text." },
    ],
  });
  vi.spyOn(api, "saveReadingProgress").mockResolvedValue({
    book_id: book.id,
    current_position: 0,
  });
  vi.spyOn(api, "getBookEntities").mockResolvedValue([]);
  vi.spyOn(api, "getChapterOverview").mockResolvedValue({
    position: 0,
    chapters: [],
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

async function openReader(language: Language = "de") {
  render(<Reader book={book} copy={translations[language]} onBack={() => {}} onBookChange={() => {}} />);
  await screen.findByText("Text.");
}

function openSettings(name = "Darstellung") {
  fireEvent.click(screen.getByRole("button", { name }));
  return screen.getByRole("dialog", { name });
}

function choose(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function text() {
  return document.querySelector<HTMLElement>(".reader-text")!;
}

function textStyle() {
  const variable = (name: string) => text().style.getPropertyValue(name);
  return {
    fontSize: variable("--reader-font-size"),
    lineHeight: variable("--reader-line-height"),
    width: variable("--reader-text-width"),
    font: variable("--reader-font-family"),
    background: text().dataset.background,
  };
}

const defaults = {
  fontSize: "1.12rem",
  lineHeight: "1.85",
  width: "31em",
  font: 'Georgia, "Times New Roman", serif',
  background: "app",
};

describe("Reading settings", () => {
  it("starts with the book typography on the app background", async () => {
    await openReader();

    expect(textStyle()).toEqual(defaults);
  });

  it.each([
    ["Schriftgröße", "xlarge", { fontSize: "1.5rem" }],
    ["Zeilenabstand", "wide", { lineHeight: "2.1" }],
    ["Textbreite", "narrow", { width: "26em" }],
    ["Schriftart", "sans", { font: "system-ui, sans-serif" }],
    ["Lesehintergrund", "sepia", { background: "sepia" }],
  ])("applies %s and keeps it for the next visit", async (label, value, change) => {
    await openReader();
    openSettings();

    choose(label, value);

    expect(textStyle()).toEqual({ ...defaults, ...change });
    cleanup();
    await openReader();
    expect(textStyle()).toEqual({ ...defaults, ...change });
    openSettings();
    expect(screen.getByLabelText(label)).toHaveValue(value);
  });

  it.each(["not json", "null", '"sepia"'])(
    "uses the defaults for unreadable stored settings: %s",
    async (stored) => {
      window.localStorage.setItem(STORAGE_KEY, stored);

      await openReader();

      expect(textStyle()).toEqual(defaults);
    },
  );

  it("keeps valid stored values next to unknown ones", async () => {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ fontSize: "large", font: "toString", background: 3 }),
    );

    await openReader();

    expect(textStyle()).toEqual({ ...defaults, fontSize: "1.3rem" });
  });

  it("is labelled in English", async () => {
    await openReader("en");

    const dialog = openSettings("Reading settings");

    for (const label of [
      "Font size",
      "Line spacing",
      "Text width",
      "Font",
      "Reading background",
    ]) {
      expect(within(dialog).getByLabelText(label)).toBeInTheDocument();
    }
  });
});
