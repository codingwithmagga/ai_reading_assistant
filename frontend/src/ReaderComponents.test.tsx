import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RichTextSegment } from "./api";
import { ReaderContent } from "./ReaderComponents";

describe("ReaderContent", () => {
  it("renders approved rich-text segments as semantic formatting", () => {
    render(
      <ReaderContent
        chapterContent={{
          id: "chapter-1",
          book_id: "book-1",
          index: 0,
          title: "Kapitel",
          start_position: 0,
          end_position: 0,
          paragraphs: [
            {
              id: "paragraph-1",
              chapter_id: "chapter-1",
              position: 0,
              text: "Ein wichtiger Satz.",
              rich_text: [
                { text: "Ein " },
                { text: "wichtiger", bold: true },
                { text: " Satz." },
              ],
            },
          ],
        }}
        chapterLoading={false}
        currentPosition={0}
        copy={{
          loadingChapter: "Kapitel wird geladen.",
          chapter: "Kapitel",
        } as never}
      />,
    );

    expect(screen.getByText("wichtiger").tagName).toBe("STRONG");
  });

  it("falls back to plain text when rich text is unavailable", () => {
    render(
      <ReaderContent
        chapterContent={{
          id: "chapter-1",
          book_id: "book-1",
          index: 0,
          title: "Kapitel",
          start_position: 0,
          end_position: 0,
          paragraphs: [
            {
              id: "paragraph-1",
              chapter_id: "chapter-1",
              position: 0,
              text: "Sicherer Klartext.",
              rich_text: null,
            },
          ],
        }}
        chapterLoading={false}
        currentPosition={null}
        copy={{
          loadingChapter: "Kapitel wird geladen.",
          chapter: "Kapitel",
        } as never}
      />,
    );

    expect(screen.getByText("Sicherer Klartext.")).toBeInTheDocument();
  });

  function renderParagraph(text: string, rich_text: RichTextSegment[] | null) {
    const { container } = render(
      <ReaderContent
        chapterContent={{
          id: "chapter-1",
          book_id: "book-1",
          index: 0,
          title: "Kapitel",
          start_position: 7,
          end_position: 7,
          paragraphs: [
            { id: "paragraph-1", chapter_id: "chapter-1", position: 7, text, rich_text },
          ],
        }}
        chapterLoading={false}
        currentPosition={7}
        copy={{ chapter: "Kapitel", enlargeImage: "Bild vergrößern", close: "Schließen" } as never}
      />,
    );
    return container.querySelector<HTMLElement>('[data-reading-position="7"]')!;
  }

  it("shows a code listing as a preformatted block with its layout", () => {
    const listing = "for x in y:\n    use(x)";
    const block = renderParagraph(listing, [
      { text: "for", bold: true, code: true },
      { text: " x in y:\n    use(x)", code: true },
    ]);

    expect(block.tagName).toBe("PRE");
    expect(block.textContent).toBe(listing);
    expect(block).toHaveAttribute("aria-current", "location");
    expect(screen.getByText("for").closest("strong")).not.toBeNull();
  });

  it("wraps a code paragraph without line breaks, such as a flattened old listing", () => {
    const text = "for x in y: use(x)";
    const paragraph = renderParagraph(text, [{ text, code: true }]);

    expect(paragraph.tagName).toBe("P");
    expect(screen.getByText(text).tagName).toBe("CODE");
  });

  it("shows a table with its rows, header cells, and spans", () => {
    const block = renderParagraph("Alter | Betrag\n50 Jahre", [
      { text: "Alter", row: 0, column: 0, header: true },
      { text: "Betrag", row: 0, column: 1, header: true },
      { text: "50 ", row: 1, column: 0, colspan: 2 },
      { text: "Jahre", bold: true, row: 1, column: 0, colspan: 2 },
    ]);

    expect(block).toHaveAttribute("aria-current", "location");
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getAllByRole("columnheader")).toHaveLength(2);
    const cell = screen.getByRole("cell", { name: "50 Jahre" });
    expect(cell).toHaveAttribute("colspan", "2");
    expect(screen.getByText("Jahre").tagName).toBe("STRONG");
  });

  it("shows a figure with its caption and opens the image in its own size", async () => {
    const block = renderParagraph("Ein Tal\nAbb. 1: Das Tal", [
      { text: "Ein Tal", image_id: "image 1", width: 1200, height: 800 },
      { text: "Abb. 1: ", caption: true },
      { text: "Das Tal", italic: true, caption: true },
    ]);

    expect(block.tagName).toBe("FIGURE");
    expect(block).toHaveAttribute("aria-current", "location");
    expect(block.querySelector("figcaption")).toHaveTextContent("Abb. 1: Das Tal");
    const image = screen.getByRole("img", { name: "Ein Tal" });
    expect(image).toHaveAttribute("src", "/api/books/book-1/images/image%201");
    expect(image).toHaveAttribute("width", "1200");
    expect(image).toHaveAttribute("height", "800");

    fireEvent.click(screen.getByRole("button", { name: "Bild vergrößern: Ein Tal" }));
    const dialog = screen.getByRole("dialog", { name: "Ein Tal" });
    expect(dialog.querySelector("img")).toHaveAttribute("src", image.getAttribute("src"));
    fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows an image without alt text at its place in a sentence", () => {
    const paragraph = renderParagraph("Drücke , dann los.", [
      { text: "Drücke " },
      { text: "", image_id: "image-1" },
      { text: ", dann los." },
    ]);

    expect(paragraph.tagName).toBe("P");
    expect(paragraph).toHaveTextContent("Drücke , dann los.");
    expect(
      screen.getByRole("button", { name: "Bild vergrößern" }).querySelector("img"),
    ).toHaveAttribute("alt", "");
  });

  it("shows an image in a table cell", () => {
    renderParagraph(" | A", [
      { text: "Symbol", image_id: "image-1", row: 0, column: 0 },
      { text: "A", row: 0, column: 1 },
    ]);

    expect(screen.getByRole("cell", { name: /Symbol/ }).querySelector("img")).not.toBeNull();
  });

  it("keeps a paragraph with inline code as running text", () => {
    const paragraph = renderParagraph("Nutze print hier.", [
      { text: "Nutze " },
      { text: "print", code: true },
      { text: " hier." },
    ]);

    expect(paragraph.tagName).toBe("P");
    expect(screen.getByText("print").tagName).toBe("CODE");
  });
});
