export const READER_VIEWS = [
  { id: "reader", label: "tabReader" },
  { id: "overview", label: "tabChapters" },
  { id: "persons", label: "tabPersons" },
  { id: "events", label: "tabEvents" },
] as const;

export type ReaderViewId = (typeof READER_VIEWS)[number]["id"];

export const LOOKUP_TOGGLE_ID = "reader-lookup-toggle";
export const READER_PANEL_ID = "reader-panel";

export function readerTabId(view: ReaderViewId): string {
  return `reader-tab-${view}`;
}
