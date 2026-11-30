import { ThemeMode } from "./designTokens";

export type ThemePreference = "system" | ThemeMode;

export function isThemePreference(value: string): value is ThemePreference {
  return value === "system" || value === "light" || value === "dark";
}
