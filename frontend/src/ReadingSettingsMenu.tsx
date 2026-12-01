import { MouseEvent, useState } from "react";
import { Button, IconButton, Popover, TextField, Typography } from "@mui/material";

import { Copy } from "./i18n";
import { ReadingSettings, readingOptions } from "./readingSettings";

/** The "Aa" button of the reader header with the text appearance choices. */
export function ReadingSettingsMenu({
  copy,
  settings,
  onChange,
}: {
  copy: Copy;
  settings: ReadingSettings;
  onChange: (settings: ReadingSettings) => void;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);

  function select<Key extends keyof ReadingSettings>(
    key: Key,
    label: string,
    optionLabels: Record<ReadingSettings[Key], string>,
  ) {
    return (
      <TextField
        select
        fullWidth
        size="small"
        label={label}
        value={settings[key]}
        onChange={(event) => {
          const value = readingOptions[key].find(
            (option) => option === event.target.value,
          );
          if (value) {
            onChange({ ...settings, [key]: value });
          }
        }}
        SelectProps={{ native: true }}
      >
        {readingOptions[key].map((option) => (
          <option key={option} value={option}>
            {optionLabels[option]}
          </option>
        ))}
      </TextField>
    );
  }

  return (
    <>
      <IconButton
        aria-label={copy.readingSettings}
        aria-haspopup="dialog"
        onClick={(event: MouseEvent<HTMLElement>) => setAnchor(event.currentTarget)}
      >
        <span className="reading-settings-icon" aria-hidden="true">
          Aa
        </span>
      </IconButton>
      <Popover
        anchorEl={anchor}
        open={anchor !== null}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        transformOrigin={{ vertical: "top", horizontal: "right" }}
        slotProps={{
          paper: {
            className: "reading-settings",
            role: "dialog",
            "aria-labelledby": "reading-settings-heading",
          },
        }}
      >
        <Typography component="h2" variant="subtitle1" id="reading-settings-heading">
          {copy.readingSettings}
        </Typography>
        {select("fontSize", copy.fontSize, copy.fontSizes)}
        {select("lineSpacing", copy.lineSpacing, copy.lineSpacings)}
        {select("textWidth", copy.textWidth, copy.textWidths)}
        {select("font", copy.fontFamily, copy.fontFamilies)}
        {select("background", copy.readingBackground, copy.readingBackgrounds)}
        <Button onClick={() => setAnchor(null)}>{copy.close}</Button>
      </Popover>
    </>
  );
}
