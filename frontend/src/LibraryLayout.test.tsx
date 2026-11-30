import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";
import { App } from "./App";
import stylesheet from "./style.css?raw";

describe("Library layout", () => {
  const style = document.createElement("style");

  afterEach(() => {
    cleanup();
    style.remove();
    vi.restoreAllMocks();
  });

  it("separates the library heading from the content below it", async () => {
    vi.spyOn(api, "getBooks").mockResolvedValue([]);
    render(<App />);
    await screen.findByText(/Noch keine Bücher/);
    // jsdom ignores specificity, so load the stylesheet after the MUI styles.
    style.textContent = stylesheet;
    document.head.append(style);

    const heading = screen.getByRole("heading", { name: "Bibliothek" });
    expect(getComputedStyle(heading).marginBottom).toBe("var(--space-2)");
  });
});
