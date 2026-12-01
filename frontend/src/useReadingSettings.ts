import { useState } from "react";
import {
  ReadingSettings,
  loadReadingSettings,
  saveReadingSettings,
} from "./readingSettings";

export function useReadingSettings() {
  const [settings, setSettings] = useState(loadReadingSettings);

  function changeSettings(next: ReadingSettings) {
    saveReadingSettings(next);
    setSettings(next);
  }

  return [settings, changeSettings] as const;
}
