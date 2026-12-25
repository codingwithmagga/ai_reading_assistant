import { Book, BookSubject } from "./api";

const VIEW_LABELS = {
  reader: "tabReader",
  overview: "tabChapters",
  glossary: "tabGlossary",
  persons: "tabPersons",
  events: "tabEvents",
} as const;

export type ReaderViewId = keyof typeof VIEW_LABELS;

/** Subjects whose notes tell a sequence of events, such as a later "history". */
const SUBJECTS_WITH_EVENTS: readonly BookSubject[] = [];

function viewIds(book: Pick<Book, "kind" | "subject">): ReaderViewId[] {
  if (book.kind === "fiction") {
    return ["reader", "overview", "persons", "events"];
  }
  const views: ReaderViewId[] = ["reader", "overview", "glossary", "persons"];
  return book.subject !== null && SUBJECTS_WITH_EVENTS.includes(book.subject)
    ? [...views, "events"]
    : views;
}

/** The views that suit the kind of book, in tab order. */
export function readerViewsFor(book: Pick<Book, "kind" | "subject">) {
  return viewIds(book).map((id) => ({ id, label: VIEW_LABELS[id] }));
}

export function showsEvents(book: Pick<Book, "kind" | "subject">): boolean {
  return viewIds(book).includes("events");
}

export const LOOKUP_TOGGLE_ID = "reader-lookup-toggle";
export const READER_PANEL_ID = "reader-panel";

export function readerTabId(view: ReaderViewId): string {
  return `reader-tab-${view}`;
}
