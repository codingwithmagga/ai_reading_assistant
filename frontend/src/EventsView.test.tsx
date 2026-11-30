import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { EventsView } from "./EventsView";
import { translations } from "./i18n";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows extracted recap events at the reader's current position", async () => {
  const fetchMock = vi.fn(async (url: string) =>
    new Response(JSON.stringify(url.includes("/recap?") ? {
      position: 0,
      events: [{
        id: "event-1",
        text: "Marta finds the map.",
        position: 0,
        chapter_id: "chapter-1",
        chapter_index: 0,
        chapter_title: "The Map",
        source_excerpt: "Marta unfolded the map.",
        entity: { id: "marta", type: "person", canonical_name: "Marta", first_position: 0 },
      }],
      characters: [],
    } : []), { headers: { "Content-Type": "application/json" } }),
  );
  vi.stubGlobal("fetch", fetchMock);

  render(<EventsView bookId="book-1" position={0} copy={translations.en} />);

  await screen.findByText("Marta finds the map.");
  expect(fetchMock).toHaveBeenCalledWith("/api/books/book-1/recap?position=0", undefined);
});
