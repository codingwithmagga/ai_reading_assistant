import { readingTypography } from "./designTokens";

/** How the book text looks. Stored in this browser only. */
export interface ReadingSettings {
  fontSize: keyof typeof readingTypography.fontSize;
  lineSpacing: keyof typeof readingTypography.lineSpacing;
  textWidth: keyof typeof readingTypography.textWidth;
  font: keyof typeof readingTypography.font;
  /** "app" follows the light or dark theme of the app. */
  background: "app" | "light" | "sepia" | "dark";
}

export const readingOptions: {
  [Key in keyof ReadingSettings]: readonly ReadingSettings[Key][];
} = {
  fontSize: ["small", "medium", "large", "xlarge"],
  lineSpacing: ["compact", "normal", "wide"],
  textWidth: ["narrow", "medium", "wide"],
  font: ["serif", "sans"],
  background: ["app", "light", "sepia", "dark"],
};

export const defaultReadingSettings: ReadingSettings = {
  fontSize: "medium",
  lineSpacing: "normal",
  textWidth: "medium",
  font: "serif",
  background: "app",
};

const STORAGE_KEY = "ui-reading-settings";

function parseStored(): Record<string, unknown> {
  try {
    const stored: unknown = JSON.parse(
      window.localStorage.getItem(STORAGE_KEY) ?? "null",
    );
    return typeof stored === "object" && stored !== null
      ? (stored as Record<string, unknown>)
      : {};
  } catch (error) {
    if (error instanceof SyntaxError) {
      return {};
    }
    throw error;
  }
}

/** Values that are missing or no longer offered fall back to the default. */
export function loadReadingSettings(): ReadingSettings {
  const stored = parseStored();
  const pick = <Key extends keyof ReadingSettings>(key: Key) =>
    readingOptions[key].find((option) => option === stored[key]) ??
    defaultReadingSettings[key];
  return {
    fontSize: pick("fontSize"),
    lineSpacing: pick("lineSpacing"),
    textWidth: pick("textWidth"),
    font: pick("font"),
    background: pick("background"),
  };
}

export function saveReadingSettings(settings: ReadingSettings) {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
}

/** The CSS variables that style.css applies to the book text. */
export function readingVariables(
  settings: ReadingSettings,
): Record<string, string> {
  return {
    "--reader-font-size": readingTypography.fontSize[settings.fontSize],
    "--reader-line-height": readingTypography.lineSpacing[settings.lineSpacing],
    "--reader-text-width": readingTypography.textWidth[settings.textWidth],
    "--reader-font-family": readingTypography.font[settings.font],
  };
}
