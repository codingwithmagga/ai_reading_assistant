import { getContrastRatio } from "@mui/material/styles";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import indexHtml from "../index.html?raw";
import { AppThemeProvider } from "./AppThemeProvider";
import { colors, cssVariables, readingBackgrounds } from "./designTokens";
import stylesheet from "./style.css?raw";

const modes = ["light", "dark"] as const;

describe("design tokens", () => {
  afterEach(cleanup);

  it("uses the warm dark palette from the rework plan", () => {
    expect(colors.dark).toMatchObject({
      surface: "#1b1a17",
      text: "#ddd6c9",
      textSecondary: "#a39c8e",
      accent: "#a3b899",
    });
  });

  it.each(modes)("keeps %s colors readable", (mode) => {
    const palette = colors[mode];
    for (const surface of [palette.background, palette.surface]) {
      for (const text of [palette.text, palette.textSecondary, palette.accent, palette.error]) {
        expect(getContrastRatio(text, surface)).toBeGreaterThanOrEqual(4.5);
      }
      for (const outline of [palette.controlBorder, palette.focus]) {
        expect(getContrastRatio(outline, surface)).toBeGreaterThanOrEqual(3);
      }
    }
    expect(
      getContrastRatio(palette.accentText, palette.accent),
    ).toBeGreaterThanOrEqual(4.5);
  });

  it.each(modes)("keeps text on the %s warning color readable", (mode) => {
    const palette = colors[mode];
    expect(
      getContrastRatio(palette.warningText, palette.warning),
    ).toBeGreaterThanOrEqual(4.5);
    for (const surface of [palette.background, palette.surface]) {
      expect(getContrastRatio(palette.warning, surface)).toBeGreaterThanOrEqual(3);
    }
  });

  it("offers the sepia reading background from the rework plan", () => {
    expect(readingBackgrounds.sepia).toEqual({
      surface: "#f4ead7",
      text: "#3b3226",
    });
  });

  it.each(["light", "sepia", "dark"] as const)(
    "keeps text on the %s reading background readable",
    (name) => {
      const { surface, text } = readingBackgrounds[name];
      expect(getContrastRatio(text, surface)).toBeGreaterThanOrEqual(7);
    },
  );

  it.each(modes)("publishes the %s tokens as CSS variables", (mode) => {
    render(<AppThemeProvider mode={mode}>Text</AppThemeProvider>);

    const root = getComputedStyle(document.documentElement);
    expect(root.getPropertyValue("--color-surface")).toBe(colors[mode].surface);
    expect(root.getPropertyValue("--space-2")).toBe("16px");
  });

  it("defines every variable that the stylesheet uses", () => {
    const used = [...stylesheet.matchAll(/var\((--[\w-]+)/g)].map((match) => match[1]);

    expect(used.length).toBeGreaterThan(0);
    for (const mode of modes) {
      expect(Object.keys(cssVariables(mode))).toEqual(expect.arrayContaining(used));
    }
  });

  it("leaves colors and spacing values out of the stylesheet", () => {
    expect(stylesheet).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgb|hsl)a?\(/i);
    expect(stylesheet).not.toMatch(/\b(gap|margin[\w-]*|padding[\w-]*):[^;]*\drem/);
  });

  it("matches the initial browser theme color to the light header", () => {
    expect(indexHtml).toContain(
      `<meta name="theme-color" content="${colors.light.surface}" />`,
    );
  });
});
