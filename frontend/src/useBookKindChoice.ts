import { useState } from "react";
import type { BookKind, BookKindChoice, BookSubject } from "./api";

/** The kind and subject fields of a form; `choice` is null until they are complete. */
export function useBookKindChoice(initial?: { kind: BookKind; subject: BookSubject | null }) {
  const [kind, setKind] = useState<BookKind>(initial?.kind ?? "fiction");
  const [subject, setSubject] = useState<BookSubject | null>(initial?.subject ?? null);

  function changeKind(next: BookKind) {
    setKind(next);
    // A subject belongs to non-fiction only; a later switch back must ask again.
    setSubject(null);
  }

  const choice: BookKindChoice | null =
    kind === "fiction"
      ? { kind, subject: null }
      : subject === null
        ? null
        : { kind, subject };

  function reset(next?: { kind: BookKind; subject: BookSubject | null }) {
    setKind(next?.kind ?? "fiction");
    setSubject(next?.subject ?? null);
  }

  return { kind, subject, changeKind, setSubject, choice, reset };
}
