/**
 * The single source of colors and spacing. The MUI theme, the CSS variables
 * used by style.css, and the PWA manifest are all derived from these values.
 * Keep this module free of imports: vite.config.ts loads it too.
 */
export type ThemeMode = "light" | "dark";

interface Colors {
  background: string;
  surface: string;
  text: string;
  textSecondary: string;
  border: string;
  controlBorder: string;
  accent: string;
  accentText: string;
  focus: string;
  error: string;
  warning: string;
  warningText: string;
}

export const colors: Record<ThemeMode, Colors> = {
  light: {
    background: "#f5f2eb",
    surface: "#fffefa",
    text: "#24231f",
    textSecondary: "#5f5b52",
    border: "#d5d0c4",
    controlBorder: "#908a7d",
    accent: "#53634d",
    accentText: "#ffffff",
    focus: "#bd7d35",
    error: "#b5483d",
    warning: "#8f4a0b",
    warningText: "#ffffff",
  },
  dark: {
    background: "#131210",
    surface: "#1b1a17",
    text: "#ddd6c9",
    textSecondary: "#a39c8e",
    border: "#3a362e",
    controlBorder: "#7a7466",
    accent: "#a3b899",
    accentText: "#151a12",
    focus: "#e0a95f",
    error: "#e58b7f",
    warning: "#e8a85c",
    warningText: "#1d1305",
  },
};

/** Book text backgrounds that stay the same in both app themes. */
export const readingBackgrounds = {
  light: { surface: colors.light.surface, text: colors.light.text },
  sepia: { surface: "#f4ead7", text: "#3b3226" },
  dark: { surface: colors.dark.surface, text: colors.dark.text },
};

/** Book text choices; style.css reads the selected values as CSS variables. */
export const readingTypography = {
  fontSize: { small: "1rem", medium: "1.12rem", large: "1.3rem", xlarge: "1.5rem" },
  lineSpacing: { compact: "1.6", normal: "1.85", wide: "2.1" },
  // In em of the font size; "medium" is about 65 characters per line.
  textWidth: { narrow: "26em", medium: "31em", wide: "40em" },
  font: {
    serif: 'Georgia, "Times New Roman", serif',
    sans: "system-ui, sans-serif",
  },
};

/** Book images with a transparent background are drawn for white paper. */
const imagePaper = "#ffffff";

export const spacingUnit = 8;

/** Spacing steps available to style.css, as multiples of the spacing unit. */
const spaceSteps = {
  half: 0.5,
  "1": 1,
  "1-5": 1.5,
  "2": 2,
  "3": 3,
  "4": 4,
  "6": 6,
  "8": 8,
};

export function cssVariables(mode: ThemeMode): Record<string, string> {
  const palette = colors[mode];
  return {
    "--color-background": palette.background,
    "--color-surface": palette.surface,
    "--color-text": palette.text,
    "--color-muted": palette.textSecondary,
    "--color-border": palette.border,
    "--color-control-border": palette.controlBorder,
    "--color-accent": palette.accent,
    "--color-focus": palette.focus,
    "--image-paper": imagePaper,
    // The reader sets the measured header height on the lookup sidebar.
    "--lookup-top": "0px",
    ...Object.fromEntries(
      Object.entries(readingBackgrounds).flatMap(([name, background]) => [
        [`--reading-${name}-surface`, background.surface],
        [`--reading-${name}-text`, background.text],
      ]),
    ),
    // Defaults; the reader overrides them with the stored reading settings.
    "--reader-font-size": readingTypography.fontSize.medium,
    "--reader-line-height": readingTypography.lineSpacing.normal,
    "--reader-text-width": readingTypography.textWidth.medium,
    "--reader-font-family": readingTypography.font.serif,
    ...Object.fromEntries(
      Object.entries(spaceSteps).map(([name, factor]) => [
        `--space-${name}`,
        `${factor * spacingUnit}px`,
      ]),
    ),
  };
}
