import { useEffect, useState } from "react";
import AddIcon from "@mui/icons-material/Add";
import SettingsIcon from "@mui/icons-material/Settings";
import { Button, IconButton } from "@mui/material";
import { Book } from "./api";
import { Reader } from "./Reader";
import { LibraryView } from "./LibraryView";
import { SettingsView } from "./SettingsView";
import { UploadDialog } from "./UploadDialog";
import { Language, getSavedLanguage, translations } from "./i18n";
import { AppThemeProvider } from "./AppThemeProvider";
import { AppHeader } from "./AppHeader";
import { ThemePreference, isThemePreference } from "./themePreference";
import { ThemeMode, colors } from "./designTokens";
import { StatusNotice } from "./StatusNotice";
import { useBackup } from "./useBackup";
import { useLibraryBooks } from "./useLibraryBooks";
import { useUpload } from "./useUpload";

interface AppProps {
  updateServiceWorker?: () => Promise<void>;
}

function getThemePreference(): ThemePreference {
  const savedTheme = window.localStorage.getItem("ui-theme");
  return savedTheme && isThemePreference(savedTheme) ? savedTheme : "system";
}

function getSystemTheme(): ThemeMode {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

export function App({ updateServiceWorker }: AppProps = {}) {
  const [language, setLanguage] = useState<Language>(getSavedLanguage);
  const [themePreference, setThemePreference] =
    useState<ThemePreference>(getThemePreference);
  const [systemTheme, setSystemTheme] = useState<ThemeMode>(getSystemTheme);
  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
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
      ?.setAttribute("content", colors[theme].surface);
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
      {/* The reader has its own, slimmer header. */}
      {!selectedBook && (
        <AppHeader
          copy={copy}
          actions={
            !settingsOpen ? (
              <>
                <Button
                  variant="outlined"
                  startIcon={<AddIcon />}
                  onClick={upload.openDialog}
                  disabled={backup.backupBusy}
                >
                  {copy.addBook}
                </Button>
                <IconButton
                  aria-label={copy.settings}
                  onClick={() => setSettingsOpen(true)}
                >
                  <SettingsIcon />
                </IconButton>
              </>
            ) : undefined
          }
        />
      )}
      <main className="app-shell app-container" lang={language}>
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
      ) : settingsOpen ? (
        <SettingsView
          copy={copy}
          language={language}
          onLanguageChange={setLanguage}
          themePreference={themePreference}
          onThemePreferenceChange={(preference) => {
            window.localStorage.setItem("ui-theme", preference);
            setThemePreference(preference);
          }}
          backup={backup}
          uploading={upload.uploading}
          onBack={() => setSettingsOpen(false)}
        />
      ) : (
        <>
          <LibraryView
            copy={copy}
            library={library}
            uploading={upload.uploading}
            uploadMessage={upload.uploadMessage}
            backupBusy={backup.backupBusy}
            onOpen={setSelectedBook}
          />
          <UploadDialog copy={copy} upload={upload} backupBusy={backup.backupBusy} />
        </>
      )}
      </main>
    </AppThemeProvider>
  );
}
