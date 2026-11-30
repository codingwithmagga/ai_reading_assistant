import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import {
  Button,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Typography,
} from "@mui/material";
import { BackupSection } from "./BackupSection";
import { Copy, Language, isLanguage } from "./i18n";
import { ThemePreference, isThemePreference } from "./themePreference";
import { useBackup } from "./useBackup";

export function SettingsView({
  copy,
  language,
  onLanguageChange,
  themePreference,
  onThemePreferenceChange,
  backup,
  uploading,
  onBack,
}: {
  copy: Copy;
  language: Language;
  onLanguageChange: (language: Language) => void;
  themePreference: ThemePreference;
  onThemePreferenceChange: (preference: ThemePreference) => void;
  backup: ReturnType<typeof useBackup>;
  uploading: boolean;
  onBack: () => void;
}) {
  return (
    <section aria-labelledby="settings-heading" className="settings">
      <Button startIcon={<ArrowBackIcon />} onClick={onBack}>
        {copy.backToLibrary}
      </Button>
      <Typography component="h2" variant="h5" id="settings-heading">
        {copy.settings}
      </Typography>
      <div className="settings-pickers">
        <FormControl size="small">
          <InputLabel id="language-picker-label">{copy.language}</InputLabel>
          <Select
            labelId="language-picker-label"
            label={copy.language}
            value={language}
            onChange={(event) => {
              const nextLanguage = String(event.target.value);
              if (isLanguage(nextLanguage)) {
                onLanguageChange(nextLanguage);
              }
            }}
          >
            <MenuItem value="de">Deutsch</MenuItem>
            <MenuItem value="en">English</MenuItem>
          </Select>
        </FormControl>
        <FormControl size="small">
          <InputLabel id="theme-picker-label">{copy.theme}</InputLabel>
          <Select
            labelId="theme-picker-label"
            label={copy.theme}
            value={themePreference}
            onChange={(event) => {
              const nextPreference = String(event.target.value);
              if (isThemePreference(nextPreference)) {
                onThemePreferenceChange(nextPreference);
              }
            }}
          >
            <MenuItem value="system">{copy.themeSystem}</MenuItem>
            <MenuItem value="light">{copy.themeLight}</MenuItem>
            <MenuItem value="dark">{copy.themeDark}</MenuItem>
          </Select>
        </FormControl>
      </div>
      <BackupSection copy={copy} backup={backup} uploading={uploading} />
    </section>
  );
}
