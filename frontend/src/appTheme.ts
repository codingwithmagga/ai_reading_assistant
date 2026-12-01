import { createTheme } from "@mui/material";
import { ThemeMode, colors, spacingUnit } from "./designTokens";

export function createAppTheme(mode: ThemeMode) {
  const palette = colors[mode];

  return createTheme({
    spacing: spacingUnit,
    palette: {
      mode,
      primary: {
        main: palette.accent,
        contrastText: palette.accentText,
      },
      background: {
        default: palette.background,
        paper: palette.surface,
      },
      text: {
        primary: palette.text,
        secondary: palette.textSecondary,
      },
      divider: palette.border,
      error: {
        main: palette.error,
      },
      warning: {
        main: palette.warning,
        contrastText: palette.warningText,
      },
    },
    shape: {
      borderRadius: 8,
    },
    typography: {
      fontFamily:
        'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      h4: {
        fontWeight: 700,
      },
      h5: {
        fontWeight: 700,
      },
      h6: {
        fontWeight: 650,
      },
    },
    components: {
      MuiButton: {
        defaultProps: {
          disableElevation: true,
        },
        styleOverrides: {
          root: {
            textTransform: "none",
            minHeight: 44,
          },
        },
      },
      MuiTab: {
        styleOverrides: {
          root: { textTransform: "none" },
        },
      },
      MuiCard: {
        styleOverrides: {
          root: {
            borderWidth: 1,
            borderStyle: "solid",
          },
        },
      },
      MuiPaper: {
        styleOverrides: {
          // MUI's dark elevation overlay would gray out the warm surface.
          root: { backgroundImage: "none" },
        },
      },
      MuiDialog: {
        styleOverrides: {
          // The dialog itself receives focus when it opens; its controls keep
          // their own focus indicators.
          paper: { outline: "none" },
        },
      },
      MuiTextField: {
        defaultProps: {
          variant: "outlined",
        },
      },
    },
  });
}
