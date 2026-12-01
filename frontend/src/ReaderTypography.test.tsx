import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppThemeProvider } from "./AppThemeProvider";
import { ReaderContent } from "./ReaderComponents";
import stylesheet from "./style.css?raw";

describe("Reader typography", () => {
  const style = document.createElement("style");

  beforeEach(() => {
    style.textContent = stylesheet;
    document.head.append(style);
  });

  afterEach(() => {
    cleanup();
    style.remove();
  });

  function renderChapter() {
    render(
      <AppThemeProvider mode="light">
        <div className="reader-text">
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
                  text: "Ein Absatz.",
                  rich_text: null,
                },
              ],
            }}
            chapterLoading={false}
            currentPosition={0}
            copy={{ chapter: "Kapitel" } as never}
          />
        </div>
      </AppThemeProvider>,
    );
    return screen.getByText("Ein Absatz.");
  }

  it("applies the book typography to each paragraph", () => {
    const paragraph = getComputedStyle(renderChapter());

    // jsdom does not resolve var(); the defaults are checked on the root.
    expect(paragraph.fontFamily).toBe("var(--reader-font-family)");
    expect(paragraph.fontSize).toBe("var(--reader-font-size)");
    expect(paragraph.lineHeight).toBe("var(--reader-line-height)");
    expect(paragraph.marginBottom).toBe("1em");
    const root = getComputedStyle(document.documentElement);
    expect(root.getPropertyValue("--reader-font-family")).toContain("Georgia");
    expect(root.getPropertyValue("--reader-font-size")).toBe("1.12rem");
    expect(root.getPropertyValue("--reader-line-height")).toBe("1.85");
  });

  it("limits the line length of the book text", () => {
    const article = renderChapter().closest("article")!;

    expect(getComputedStyle(article).maxWidth).toBe("var(--reader-text-width)");
    expect(
      getComputedStyle(document.documentElement).getPropertyValue(
        "--reader-text-width",
      ),
    ).toBe("31em");
  });

  it("marks the current paragraph without highlighting it", () => {
    const paragraph = renderChapter();

    expect(paragraph).toHaveAttribute("aria-current", "location");
    // jsdom does not expand var() in the shorthand into backgroundColor.
    expect(getComputedStyle(paragraph).getPropertyValue("background")).toBe("");
  });
});
