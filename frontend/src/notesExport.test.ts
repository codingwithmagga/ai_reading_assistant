import { afterEach, describe, expect, it, vi } from "vitest";

import { Book, NotesExportResponse } from "./api";
import { translations } from "./i18n";
import { downloadNotesExport } from "./notesExport";

const earlier = { book_id: "b0", book_title: "Eins", series_volume: 1 };

const data: NotesExportResponse = {
  book_id: "b1",
  title: "Zwei",
  author: null,
  language: "de",
  position: 2,
  entities: [
    {
      id: "e1",
      type: "person",
      canonical_name: "Liora",
      first_position: 0,
      ...earlier,
      aliases: [{ alias: "Lia", first_position: 1, ...earlier }],
      facts: [
        {
          id: "f1",
          text: "Wächst im Norden auf",
          kind: "description",
          position: 0,
          chapter_id: "c0",
          chapter_index: 0,
          chapter_title: null,
          source_excerpt: "Im Norden.",
          ...earlier,
        },
        {
          id: "f2",
          text: "Reist ab",
          kind: "event",
          position: 1,
          chapter_id: "c1",
          chapter_index: 0,
          chapter_title: null,
          source_excerpt: "Sie ging.",
        },
      ],
    },
  ],
  relationships: [],
  events: [],
};

afterEach(() => {
  vi.restoreAllMocks();
});

async function exportedText(
  format: "json" | "markdown",
  book: Pick<Book, "kind" | "subject"> = { kind: "fiction", subject: null },
): Promise<string> {
  let blob: Blob | undefined;
  URL.createObjectURL = vi.fn((value: Blob | MediaSource) => {
    blob = value as Blob;
    return "blob:test";
  });
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  downloadNotesExport(data, book, format, translations.de);

  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob!);
  });
}

describe("notes export", () => {
  it("names the volume of entries from earlier volumes in Markdown", async () => {
    const markdown = await exportedText("markdown");

    expect(markdown).toContain("Liora");
    expect(markdown).toContain("[Band 1 \\(Eins\\)]");
    expect(markdown).toContain("Lia [Band 1 \\(Eins\\)]");
    const currentFact = markdown.split("\n").find((line) => line.includes("Reist ab"))!;
    expect(currentFact).not.toContain("Band 1");
  });

  it("leaves out form-of-address names in Markdown but keeps them in JSON", async () => {
    data.entities[0].aliases.push({ alias: "Mrs Liora", first_position: 1 });
    try {
      expect(await exportedText("markdown")).not.toContain("Mrs Liora");
      expect(JSON.parse(await exportedText("json")).entities[0].aliases).toHaveLength(2);
    } finally {
      data.entities[0].aliases.pop();
    }
  });

  it("uses the labels of the book's kind in Markdown", async () => {
    const [person] = data.entities;
    data.entities = [
      { ...person, type: "group", canonical_name: "Orvik" },
      { ...person, type: "term", canonical_name: "Quellcode" },
    ];
    try {
      const novel = await exportedText("markdown");
      expect(novel).toContain("### Orvik (Gruppe)");
      expect(novel).toContain("## Was bisher geschah");

      const guide = await exportedText("markdown", {
        kind: "nonfiction",
        subject: "programming",
      });
      expect(guide).toContain("### Orvik (Organisation)");
      expect(guide).toContain("### Quellcode (Begriff)");
      expect(guide).not.toContain("Was bisher geschah");
      expect(guide).not.toContain("## Ereignisse");
    } finally {
      data.entities = [person];
    }
  });

  it("keeps the volume fields in the JSON export", async () => {
    const json = JSON.parse(await exportedText("json"));

    expect(json.entities[0].facts[0].series_volume).toBe(1);
    expect(json.entities[0].facts[1].series_volume).toBeUndefined();
  });
});
