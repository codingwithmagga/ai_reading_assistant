import { useEffect, useState } from "react";
import {
  Box,
  Button,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  Typography,
} from "@mui/material";
import { Book } from "./api";
import { Reader } from "./Reader";
import { LibraryView } from "./LibraryView";
import { Language, getSavedLanguage, isLanguage, translations } from "./i18n";
import { AppThemeProvider } from "./AppThemeProvider";
import { StatusNotice } from "./StatusNotice";
import { useBackup } from "./useBackup";
import { useLibraryBooks } from "./useLibraryBooks";
import { useUpload } from "./useUpload";

type Theme = "light" | "dark";
type ThemePreference = "system" | Theme;

interface AppProps {
  updateServiceWorker?: () => Promise<void>;
}

function getThemePreference(): ThemePreference {
  const savedTheme = window.localStorage.getItem("ui-theme");
  return savedTheme === "light" || savedTheme === "dark" ? savedTheme : "system";
}

function getSystemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

export function App({ updateServiceWorker }: AppProps = {}) {
  const [language, setLanguage] = useState<Language>(getSavedLanguage);
  const [themePreference, setThemePreference] =
    useState<ThemePreference>(getThemePreference);
  const [systemTheme, setSystemTheme] = useState<Theme>(getSystemTheme);
  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const copy = translations[language];
  const theme = themePreference === "system" ? systemTheme : themePreference;
  const library = useLibraryBooks(copy);
  const { refreshBooks } = library;
  const upload = useUpload(copy, refreshBooks);
  const backup = useBackup(copy, refreshBooks);

  useEffect(() => {
    window.localStorage.setItem("ui-language", language);
    document.documentElement.lang = language;
    document.title = translations[language].heading;
  }, [language]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute(
        "content",
        theme === "dark" ? "hsl(220, 30%, 7%)" : "#f5f2eb",
      );
  }, [theme]);

  useEffect(() => {
    if (!window.matchMedia) {
      return;
    }

    const colorScheme = window.matchMedia("(prefers-color-scheme: dark)");
    const updateSystemTheme = (event: MediaQueryListEvent) => {
      setSystemTheme(event.matches ? "dark" : "light");
    };

    colorScheme.addEventListener("change", updateSystemTheme);
    return () => colorScheme.removeEventListener("change", updateSystemTheme);
  }, []);

  useEffect(() => {
    const updateOnlineStatus = () => {
      const online = navigator.onLine;
      setIsOnline(online);
      if (online) {
        void refreshBooks();
      }
    };
    const showUpdateAvailable = () => setUpdateAvailable(true);

    window.addEventListener("online", updateOnlineStatus);
    window.addEventListener("offline", updateOnlineStatus);
    window.addEventListener("pwa-update-available", showUpdateAvailable);
    return () => {
      window.removeEventListener("online", updateOnlineStatus);
      window.removeEventListener("offline", updateOnlineStatus);
      window.removeEventListener("pwa-update-available", showUpdateAvailable);
    };
  }, [refreshBooks]);


  return (
    <AppThemeProvider mode={theme}>
      <main className="app-shell" lang={language}>
      <Box component="header" className="app-header">
        <Box>
          <Typography component="h1" variant="h4">
            {copy.heading}
          </Typography>
          <Typography color="text.secondary">{copy.description}</Typography>
        </Box>
        <Stack direction="row" spacing={1.5} className="header-controls">
          <FormControl size="small" className="language-picker">
            <InputLabel id="language-picker-label">{copy.language}</InputLabel>
            <Select
              labelId="language-picker-label"
              label={copy.language}
              value={language}
              onChange={(event) => {
                const nextLanguage = String(event.target.value);
                if (isLanguage(nextLanguage)) {
                  setLanguage(nextLanguage);
                }
              }}
            >
              <MenuItem value="de">Deutsch</MenuItem>
              <MenuItem value="en">English</MenuItem>
            </Select>
          </FormControl>
          <FormControl size="small" className="theme-picker">
            <InputLabel id="theme-picker-label">{copy.theme}</InputLabel>
            <Select
              labelId="theme-picker-label"
              label={copy.theme}
              value={themePreference}
              onChange={(event) => {
                const nextTheme = String(event.target.value);
                if (
                  nextTheme === "system" ||
                  nextTheme === "light" ||
                  nextTheme === "dark"
                ) {
                  window.localStorage.setItem("ui-theme", nextTheme);
                  setThemePreference(nextTheme);
                }
              }}
            >
              <MenuItem value="system">{copy.themeSystem}</MenuItem>
              <MenuItem value="light">{copy.themeLight}</MenuItem>
              <MenuItem value="dark">{copy.themeDark}</MenuItem>
            </Select>
          </FormControl>
        </Stack>
      </Box>

      {!isOnline && (
        <StatusNotice className="offline-notice">
          {copy.offlineNotice}
        </StatusNotice>
      )}
      {updateAvailable && updateServiceWorker && (
        <StatusNotice
          className="update-notice"
          action={
            <Button
              color="inherit"
              size="small"
              onClick={() => void updateServiceWorker()}
            >
              {copy.updateNow}
            </Button>
          }
        >
          {copy.updateAvailable}
        </StatusNotice>
      )}

      {selectedBook ? (
        <Reader
          key={selectedBook.id}
          book={selectedBook}
          copy={copy}
          onBack={() => setSelectedBook(null)}
        />
      ) : (
        <LibraryView
          copy={copy}
          library={library}
          upload={upload}
          backup={backup}
          onOpen={setSelectedBook}
        />
      )}
      </main>
    </AppThemeProvider>
  );
}
