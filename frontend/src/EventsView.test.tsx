import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EventsView } from "./EventsView";
import { translations } from "./i18n";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubRecap(chapterTitle: string | null) {
  const fetchMock = vi.fn(async (url: string) =>
    new Response(JSON.stringify(url.includes("/recap?") ? {
      position: 0,
      events: [{
        id: "event-1",
        text: "Marta finds the map.",
        position: 0,
        chapter_id: "chapter-1",
        chapter_index: 0,
        chapter_title: chapterTitle,
        source_excerpt: "Marta unfolded the map.",
        entity: { id: "marta", type: "person", canonical_name: "Marta", first_position: 0 },
      }],
      characters: [],
      story_summaries: [],
      chapter_summaries: [],
    } : []), { headers: { "Content-Type": "application/json" } }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function renderEvent() {
  render(
    <EventsView
      bookId="book-1"
      position={0}
      copy={translations.en}
      sections={{ isExpanded: (_, initially) => initially, setExpanded: () => {} }}
      onJumpToSource={() => {}}
    />,
  );
  await screen.findByText("Marta finds the map.", { exact: false });
}

describe("EventsView", () => {
  it("shows extracted recap events at the reader's current position", async () => {
    const fetchMock = stubRecap("The Map");

    await renderEvent();

    expect(fetchMock).toHaveBeenCalledWith("/api/books/book-1/recap?position=0", undefined);
    expect(screen.getByText("The Map")).toBeInTheDocument();
  });

  it("shows the source excerpt as evidence for an event", async () => {
    stubRecap("The Map");

    await renderEvent();

    expect(screen.getByText(translations.en.source)).toBeInTheDocument();
    expect(screen.getByText("Marta unfolded the map.")).toBeInTheDocument();
  });

  it("displays the position counting from one like the other views", async () => {
    stubRecap("The Map");

    await renderEvent();

    expect(screen.getByText("Position 1")).toBeInTheDocument();
  });

  it("names the chapter by number when it has no title", async () => {
    stubRecap(null);

    await renderEvent();

    expect(screen.getByText("Chapter 1")).toBeInTheDocument();
  });
});
