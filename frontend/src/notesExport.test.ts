import { afterEach, describe, expect, it, vi } from "vitest";

import { Book, NotesExportEntity, NotesExportResponse } from "./api";
import { translations } from "./i18n";
import { downloadNotesExport } from "./notesExport";

const earlier = { book_id: "b0", book_title: "Eins", series_volume: 1 };

const data: NotesExportResponse = {
  book_id: "b1",
  title: "Zwei",
  author: null,
  language: "de",
  position: 2,
  story_summaries: [
    {
      text: "Alles beginnt.\n\nDann geht es weiter.",
      position: 2,
      chapter_id: "c1",
      chapter_index: 0,
      chapter_title: null,
    },
  ],
  chapters: [
    {
      id: "c0",
      index: 0,
      title: "Aufbruch",
      summary: "Aus dem ersten Band.",
      key_points: [],
      ...earlier,
    },
    {
      id: "c1",
      index: 0,
      title: null,
      summary: "Absatz eins.\n\n# Absatz zwei.",
      key_points: ["Module sind <tief>.", "Zweitens."],
    },
  ],
  entities: [
    {
      id: "e1",
      type: "person",
      canonical_name: "Liora",
      first_position: 0,
      ...earlier,
      aliases: [{ alias: "Lia", first_position: 1, ...earlier }],
      summaries: [
        {
          text: "Liora kommt [[Bild:0]] aus dem Norden.",
          position: 0,
          chapter_id: "c0",
          chapter_index: 0,
          chapter_title: "Aufbruch",
          ...earlier,
        },
      ],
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
  notes: NotesExportResponse = data,
): Promise<string> {
  let blob: Blob | undefined;
  URL.createObjectURL = vi.fn((value: Blob | MediaSource) => {
    blob = value as Blob;
    return "blob:test";
  });
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  downloadNotesExport(notes, book, format, translations.de);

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

  it("sets minor entries aside in their own section after the others", async () => {
    const clock: NotesExportEntity = {
      id: "e0",
      type: "object",
      canonical_name: "Wecker",
      first_position: 0,
      aliases: [],
      summaries: [],
      facts: [],
      minor: true,
    };
    const lines = (
      await exportedText("markdown", undefined, {
        ...data,
        entities: [clock, ...data.entities],
      })
    ).split("\n");
    const order = [
      "## Bekannte Einträge",
      "### Liora (Person) [Band 1 \\(Eins\\)]",
      "## Weitere Einträge",
      "### Wecker (Gegenstand)",
      "## Beziehungen",
    ].map((line) => lines.indexOf(line));

    expect(order).not.toContain(-1);
    expect(order).toEqual([...order].sort((a, b) => a - b));
  });

  it("puts the overview and the chapters before the entries and their facts", async () => {
    const markdown = await exportedText("markdown", {
      kind: "nonfiction",
      subject: "programming",
    });
    const lines = markdown.split("\n");
    const order = [
      "## Bisher behandelt",
      "Alles beginnt\\.",
      "Dann geht es weiter\\.",
      "*Stand: Ende von Kapitel 1*",
      "## Kapitelzusammenfassungen",
      "### Aufbruch [Band 1 \\(Eins\\)]",
      "Aus dem ersten Band\\.",
      "### Kapitel 1",
      "Absatz eins\\.",
      "\\# Absatz zwei\\.",
      "**Kernaussagen**",
      "- Module sind &lt;tief&gt;\\.",
      "- Zweitens\\.",
      "## Bekannte Einträge",
      "Liora kommt aus dem Norden\\.",
      "*Stand: Ende von Aufbruch* [Band 1 \\(Eins\\)]",
      "**Fakten**",
    ].map((line) => lines.indexOf(line));

    expect(order).not.toContain(-1);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // Only a chapter with key points gets their heading.
    expect(lines.filter((line) => line === "**Kernaussagen**")).toHaveLength(1);
  });

  it("leaves out the summary sections of a book without summaries", async () => {
    const { story_summaries, chapters } = data;
    data.story_summaries = [];
    data.chapters = [];
    try {
      const markdown = await exportedText("markdown");
      expect(markdown).not.toContain("Was bisher geschah");
      expect(markdown).not.toContain("Kapitelzusammenfassungen");
    } finally {
      Object.assign(data, { story_summaries, chapters });
    }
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
      expect(novel).toContain("## Ereignisse");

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
