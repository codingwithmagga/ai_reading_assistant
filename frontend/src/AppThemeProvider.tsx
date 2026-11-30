import { CssBaseline, GlobalStyles, ThemeProvider } from "@mui/material";
import { ReactNode, useMemo } from "react";
import { createAppTheme } from "./appTheme";
import { ThemeMode, cssVariables } from "./designTokens";

interface AppThemeProviderProps {
  children: ReactNode;
  mode: ThemeMode;
}

export function AppThemeProvider({
  children,
  mode,
}: AppThemeProviderProps) {
  const theme = useMemo(() => createAppTheme(mode), [mode]);

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <GlobalStyles
        styles={{ ":root": { colorScheme: mode, ...cssVariables(mode) } }}
      />
      {children}
    </ThemeProvider>
  );
}
