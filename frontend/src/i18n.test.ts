import { describe, expect, it } from "vitest";
import { ApiError } from "./api/apiRequest";
import { getErrorMessage, translations } from "./i18n";

describe("backup error messages", () => {
  it.each([
    ["backup_unrestorable_book", "de", "keinen vollständig verarbeiteten Text"],
    ["backup_notes_mismatch", "de", "passen nicht zum Buchtext"],
    ["backup_progress_invalid", "de", "Leseposition"],
    ["backup_job_inconsistent", "de", "Extraktionsjobs"],
    ["backup_layout_mismatch", "de", "Absatzstruktur"],
    ["backup_checkpoint_incompatible", "de", "Extraktionseinstellungen"],
    ["backup_unrestorable_book", "en", "no fully processed text"],
    ["backup_notes_mismatch", "en", "do not match the book text"],
    ["backup_progress_invalid", "en", "reading position"],
    ["backup_job_inconsistent", "en", "extraction jobs"],
    ["backup_layout_mismatch", "en", "paragraph structure"],
    ["backup_checkpoint_incompatible", "en", "extraction settings"],
  ] as const)("names the book for %s in %s", (code, language, expected) => {
    const error = new ApiError("backend text", code, "Mein Buch");

    const message = getErrorMessage(error, translations[language]);

    expect(message).toContain("„Mein Buch“");
    expect(message).toContain(expected);
    expect(message).not.toContain("backend text");
  });

  it("uses a placeholder when the backend sends no book title", () => {
    const error = new ApiError("x", "backup_notes_mismatch");

    expect(getErrorMessage(error, translations.de)).toContain("„?“");
  });
});
