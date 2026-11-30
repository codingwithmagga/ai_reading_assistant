import {
  Box,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  Typography,
} from "@mui/material";
import { Copy, Language, isLanguage } from "./i18n";
import { ThemePreference, isThemePreference } from "./themePreference";

export function AppHeader({
  copy,
  language,
  onLanguageChange,
  themePreference,
  onThemePreferenceChange,
}: {
  copy: Copy;
  language: Language;
  onLanguageChange: (language: Language) => void;
  themePreference: ThemePreference;
  onThemePreferenceChange: (preference: ThemePreference) => void;
}) {
  return (
    <Box component="header" className="app-header">
      <div className="app-container app-header-content">
        <Box>
          <Typography component="h1" variant="h5">
            {copy.heading}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            {copy.description}
          </Typography>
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
                  onLanguageChange(nextLanguage);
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
        </Stack>
      </div>
    </Box>
  );
}
