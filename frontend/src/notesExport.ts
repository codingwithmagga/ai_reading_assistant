import { strToU8, zipSync, Zippable } from "fflate";
import {
  Book,
  BookImageFile,
  NoteImage,
  NotesExportEntity,
  NotesExportResponse,
  Summary,
  VolumeLabel,
  getBookImage,
} from "./api";
import { Copy, copyForBookKind, getEntityTypeLabel } from "./i18n";
import { showsEvents } from "./readerViews";
import { volumeText } from "./volumeLabels";
import { illustratedParagraphs } from "./summaries";
import { visibleAliases } from "./aliasDisplay";

function escapeMarkdown(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\\/g, "\\\\")
    .replace(/([`*_{}\x5B\x5D()#+.!|>~-])/g, "\\$1");
}

function safeFileName(title: string): string {
  const slug = title
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 80);
  return slug || "book";
}

/** " [Band 1 (Titel)]" for entries of an earlier volume, otherwise empty. */
function volumeSuffix(label: VolumeLabel, copy: Copy): string {
  const volume = volumeText(copy, label);
  return volume ? ` [${escapeMarkdown(volume)}]` : "";
}

function chapterName(title: string | null, index: number, copy: Copy): string {
  return title || `${copy.chapter} ${index + 1}`;
}

/** Where the export keeps each image, by `imageKey`; image ids belong to one book. */
type ImagePaths = ReadonlyMap<string, string>;

function imageKey(bookId: string, imageId: string): string {
  return `${bookId}/${imageId}`;
}

/** The images of a note, each preceded by a blank line, and their caption. */
function imageLines(image: NoteImage, bookId: string, imagePaths: ImagePaths): string[] {
  const lines = image.segments.flatMap((segment) => {
    const path = segment.image_id && imagePaths.get(imageKey(bookId, segment.image_id));
    return path ? ["", `![${escapeMarkdown(singleLine(segment.text))}](${path})`] : [];
  });
  const caption = singleLine(
    image.segments
      .filter((segment) => segment.caption)
      .map((segment) => segment.text)
      .join(""),
  );
  return caption ? [...lines, "", `*${escapeMarkdown(caption)}*`] : lines;
}

function singleLine(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

/** Keeps the paragraphs of a summary, each preceded by a blank line. */
function paragraphLines(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .flatMap((paragraph) => ["", escapeMarkdown(paragraph.trim())]);
}

/** Each summary with the chapter it reaches to, because later facts are not in it. */
function summaryLines(
  summaries: Summary[],
  copy: Copy,
  bookId: string,
  imagePaths: ImagePaths,
): string[] {
  return summaries.flatMap((summary) => {
    const chapter = chapterName(summary.chapter_title, summary.chapter_index, copy);
    // A function as replacement keeps "$" in a chapter title literal.
    const until = copy.summaryUntil.replace("{chapter}", () => chapter);
    return [
      ...illustratedParagraphs(summary).flatMap(({ text, images }) => [
        ...(text ? paragraphLines(text) : []),
        ...images.flatMap((image) =>
          imageLines(image, summary.book_id ?? bookId, imagePaths),
        ),
      ]),
      "",
      `*${escapeMarkdown(until)}*${volumeSuffix(summary, copy)}`,
    ];
  });
}

function entityLines(
  entity: NotesExportEntity,
  copy: Copy,
  bookId: string,
  imagePaths: ImagePaths,
): string[] {
  const lines = [
    "",
    `### ${escapeMarkdown(entity.canonical_name)} (${escapeMarkdown(
      getEntityTypeLabel(entity.type, copy),
    )})${volumeSuffix(entity, copy)}`,
  ];
  const aliases = visibleAliases(entity.canonical_name, entity.aliases);
  if (aliases.length > 0) {
    lines.push(
      "",
      `- **${escapeMarkdown(copy.aliases)}:** ${aliases
        .map((alias) => escapeMarkdown(alias.alias) + volumeSuffix(alias, copy))
        .join(", ")}`,
    );
  }
  lines.push(...summaryLines(entity.summaries, copy, bookId, imagePaths));
  // Several facts can point to one image; like the reader, an entry shows it once.
  const shownImages = new Set(
    entity.summaries.flatMap((summary) =>
      (summary.images ?? []).map(
        (image) => `${summary.book_id ?? bookId}-${image.position}`,
      ),
    ),
  );
  if (entity.facts.length > 0) {
    lines.push("", `**${escapeMarkdown(copy.facts)}**`);
    for (const fact of entity.facts) {
      const chapter = chapterName(fact.chapter_title, fact.chapter_index, copy);
      lines.push(
        "",
        `- ${escapeMarkdown(fact.text)} (${escapeMarkdown(chapter)}, ${
          fact.position + 1
        })${volumeSuffix(fact, copy)}`,
        `  - **${escapeMarkdown(copy.source)}:** ${escapeMarkdown(
          fact.source_excerpt,
        )}`,
      );
      const imageBookId = fact.book_id ?? bookId;
      const shownKey = fact.image && `${imageBookId}-${fact.image.position}`;
      if (fact.image && shownKey && !shownImages.has(shownKey)) {
        shownImages.add(shownKey);
        lines.push(
          // Indented, the image belongs to the list item of its fact.
          ...imageLines(fact.image, imageBookId, imagePaths).map((line) => line && `  ${line}`),
        );
      }
    }
  }
  return lines;
}

/** Uses the labels of the book's kind, like the reader views. */
function toMarkdown(
  data: NotesExportResponse,
  book: Pick<Book, "kind" | "subject">,
  baseCopy: Copy,
  imagePaths: ImagePaths,
): string {
  const copy = copyForBookKind(baseCopy, book.kind);
  const lines = [
    `# ${escapeMarkdown(data.title)}`,
    "",
    `**${escapeMarkdown(copy.exportPosition)}:** ${data.position + 1}`,
  ];
  if (data.author) {
    lines.push("", `**${escapeMarkdown(copy.author)}:** ${escapeMarkdown(data.author)}`);
  }

  if (data.story_summaries.length > 0) {
    const heading = book.kind === "fiction" ? copy.recapTitle : copy.coveredSoFar;
    lines.push(
      "",
      `## ${escapeMarkdown(heading)}`,
      ...summaryLines(data.story_summaries, copy, data.book_id, imagePaths),
    );
  }
  if (data.chapters.length > 0) {
    lines.push("", `## ${escapeMarkdown(copy.chapterSummaries)}`);
  }
  for (const chapter of data.chapters) {
    const name = chapterName(chapter.title, chapter.index, copy);
    lines.push(
      "",
      `### ${escapeMarkdown(name)}${volumeSuffix(chapter, copy)}`,
      ...paragraphLines(chapter.summary),
    );
    if (chapter.key_points.length > 0) {
      lines.push(
        "",
        `**${escapeMarkdown(copy.keyPoints)}**`,
        "",
        ...chapter.key_points.map((point) => `- ${escapeMarkdown(point)}`),
      );
    }
  }

  const mainEntities = data.entities.filter((entity) => !entity.minor);
  const minorEntities = data.entities.filter((entity) => entity.minor);
  if (mainEntities.length > 0 || minorEntities.length === 0) {
    lines.push("", `## ${escapeMarkdown(copy.knownEntities)}`);
  }
  if (data.entities.length === 0) {
    lines.push("", escapeMarkdown(copy.noKnownEntities));
  }
  lines.push(...mainEntities.flatMap((entity) => entityLines(entity, copy, data.book_id, imagePaths)));
  if (minorEntities.length > 0) {
    lines.push(
      "",
      `## ${escapeMarkdown(copy.minorEntries)}`,
      ...minorEntities.flatMap((entity) => entityLines(entity, copy, data.book_id, imagePaths)),
    );
  }

  lines.push("", `## ${escapeMarkdown(copy.relationships)}`);
  if (data.relationships.length === 0) {
    lines.push("", escapeMarkdown(copy.noKnownRelationships));
  } else {
    for (const relationship of data.relationships) {
      lines.push(
        "",
        `- ${escapeMarkdown(relationship.entity_a.canonical_name)} ${escapeMarkdown(
          relationship.label,
        )} ${escapeMarkdown(relationship.entity_b.canonical_name)} (${
          relationship.position + 1
        })${volumeSuffix(relationship, copy)}`,
      );
    }
  }

  if (!showsEvents(book)) {
    return `${lines.join("\n")}\n`;
  }
  lines.push("", `## ${escapeMarkdown(copy.tabEvents)}`);
  if (data.events.length === 0) {
    lines.push("", escapeMarkdown(copy.noRecapEvents));
  } else {
    for (const event of data.events) {
      const chapter = chapterName(event.chapter_title, event.chapter_index, copy);
      lines.push(
        "",
        `- ${escapeMarkdown(event.text)} (${escapeMarkdown(chapter)}, ${
          event.position + 1
        })${volumeSuffix(event, copy)}`,
      );
    }
  }
  return `${lines.join("\n")}\n`;
}

/** The files of every image the exported notes point to, by `imageKey`. */
async function loadImages(data: NotesExportResponse): Promise<Map<string, BookImageFile>> {
  const requests = new Map<string, Promise<BookImageFile>>();
  function request(image: NoteImage, note: VolumeLabel) {
    const bookId = note.book_id ?? data.book_id;
    for (const { image_id: imageId } of image.segments) {
      if (imageId && !requests.has(imageKey(bookId, imageId))) {
        requests.set(imageKey(bookId, imageId), getBookImage(bookId, imageId));
      }
    }
  }
  for (const entity of data.entities) {
    for (const summary of entity.summaries) {
      summary.images?.forEach((image) => request(image, summary));
    }
    for (const fact of entity.facts) {
      if (fact.image) request(fact.image, fact);
    }
  }
  const files = await Promise.all(requests.values());
  return new Map([...requests.keys()].map((key, index) => [key, files[index]]));
}

/** The Markdown file alone, or a ZIP file with the images its notes point to. */
async function markdownDownload(
  data: NotesExportResponse,
  book: Pick<Book, "kind" | "subject">,
  copy: Copy,
): Promise<{ blob: Blob; extension: string }> {
  const images = await loadImages(data);
  if (images.size === 0) {
    return {
      blob: new Blob([toMarkdown(data, book, copy, new Map())], {
        type: "text/markdown;charset=utf-8",
      }),
      extension: "md",
    };
  }
  const fileName = safeFileName(data.title);
  const paths = new Map<string, string>();
  const files: Zippable = {};
  for (const [key, { extension, content }] of images) {
    // Named after the book, so that several exports can share a folder.
    const path = `${fileName}-images/${String(paths.size + 1).padStart(3, "0")}.${extension}`;
    paths.set(key, path);
    // Image formats are compressed already.
    files[path] = [content, { level: extension === "svg" ? 6 : 0 }];
  }
  files[`${fileName}-notes.md`] = strToU8(toMarkdown(data, book, copy, paths));
  return { blob: new Blob([zipSync(files)], { type: "application/zip" }), extension: "zip" };
}

export async function downloadNotesExport(
  data: NotesExportResponse,
  book: Pick<Book, "kind" | "subject">,
  format: "json" | "markdown",
  copy: Copy,
): Promise<void> {
  const { blob, extension } =
    format === "markdown"
      ? await markdownDownload(data, book, copy)
      : {
          blob: new Blob([`${JSON.stringify(data, null, 2)}\n`], {
            type: "application/json;charset=utf-8",
          }),
          extension: "json",
        };
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${safeFileName(data.title)}-notes.${extension}`;
  link.click();
  URL.revokeObjectURL(url);
}
