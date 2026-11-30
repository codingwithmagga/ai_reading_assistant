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
      MuiCard: {
        styleOverrides: {
          root: {
            borderWidth: 1,
            borderStyle: "solid",
          },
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
