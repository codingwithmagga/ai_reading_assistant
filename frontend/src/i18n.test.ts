import { describe, expect, it } from "vitest";
import { ApiError } from "./api/apiRequest";
import { ENTITY_TYPES, FACT_KINDS } from "./api/entityKinds";
import { copyForBookKind, getEntityTypeLabel, getErrorMessage, translations } from "./i18n";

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

describe("book kind copy", () => {
  it("has the same keys in German and English", () => {
    expect(Object.keys(translations.en).sort()).toEqual(
      Object.keys(translations.de).sort(),
    );
  });

  it.each([
    ["extraction_job_active", "de", "Extraktion"],
    ["chapters_already_extracted", "de", "schon Notizen"],
    ["series_kind_mismatch", "de", "Reihe"],
    ["invalid_book_kind", "de", "Fachgebiet"],
    ["kind_change_needs_whole_book", "de", "ganze Buch"],
    ["book_kind_not_supported", "de", "dieses Fachgebiets sind noch nicht verfügbar"],
    ["extraction_job_active", "en", "extraction"],
    ["chapters_already_extracted", "en", "already have notes"],
    ["series_kind_mismatch", "en", "series"],
    ["invalid_book_kind", "en", "subject"],
    ["kind_change_needs_whole_book", "en", "whole book"],
    ["book_kind_not_supported", "en", "on this subject are not available yet"],
  ] as const)("explains %s in %s without backend text", (code, language, expected) => {
    const message = getErrorMessage(new ApiError("backend text", code), translations[language]);

    expect(message).toContain(expected);
    expect(message).not.toContain("backend text");
  });
});

describe("labels of entity types and fact kinds", () => {
  it.each(["de", "en"] as const)("name every type and kind in %s", (language) => {
    const copy = translations[language];

    for (const type of ENTITY_TYPES) {
      expect(getEntityTypeLabel(type, copy)).not.toBe(type);
    }
    for (const kind of FACT_KINDS) {
      expect(copy.factKinds[kind]).toBeTruthy();
    }
  });

  it.each([
    ["term", "Begriff", "Term"],
    ["tool", "Werkzeug", "Tool"],
    ["work", "Werk", "Work"],
  ] as const)("labels the type %s", (type, german, english) => {
    expect(getEntityTypeLabel(type, translations.de)).toBe(german);
    expect(getEntityTypeLabel(type, translations.en)).toBe(english);
  });

  it("words the type group by the kind of book", () => {
    const label = (language: "de" | "en", kind: "fiction" | "nonfiction") =>
      getEntityTypeLabel("group", copyForBookKind(translations[language], kind));

    expect(label("de", "fiction")).toBe("Gruppe");
    expect(label("de", "nonfiction")).toBe("Organisation");
    expect(label("en", "fiction")).toBe("Group");
    expect(label("en", "nonfiction")).toBe("Organization");
  });

  it("replaces the same texts for non-fiction in both languages", () => {
    expect(Object.keys(translations.en.nonfiction)).toEqual(
      Object.keys(translations.de.nonfiction),
    );
  });

  it.each([
    ["definition", "Definition", "Definition"],
    ["example", "Beispiel", "Example"],
    ["claim", "Aussage des Autors", "Author's claim"],
  ] as const)("labels the kind %s", (kind, german, english) => {
    expect(translations.de.factKinds[kind]).toBe(german);
    expect(translations.en.factKinds[kind]).toBe(english);
  });
});
