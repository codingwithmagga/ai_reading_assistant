# UI Rework Plan

Status: steps 1–8 implemented. Findings describe the state before the rework.

## Goal and scope

Make the book text the focus of the reader, move secondary functions out of
the way, and give the UI consistent spacing and colors. This is a frontend
rework: backend, API contracts, and backend-enforced spoiler filtering stay
unchanged. No new dependencies are needed; MUI covers the required components.

The analysis is based on the code. The running UI was not inspected in a
browser.

## Decisions

1. **Scrolling, not pagination.** Pagination is considerably more work and
   would change position detection.
2. **Source jumps do not change the saved reading position.** The reader offers
   "Zurück zur Leseposition" after a jump. This is an intended behavior change.
3. **Warm dark theme.** It replaces the current cool blue-gray dark palette.

## Findings

| Problem | Cause |
|---|---|
| Book text is hard to read | `style.css` sets Georgia, 1.12rem, and line height 1.85 on the `article`, but MUI `Typography` overrides them on each paragraph in `ReaderContent`. Measured: `system-ui`, 1rem, line height 1.5, margin 0. |
| Restless reading flow | The text scrolls in a 68vh box inside the page, and a colored paragraph highlight follows the scroll position. |
| Notes position takes too much space | `PositionControls` is always expanded above the content of every view. |
| Lookup is far from the text | `.reader-columns` always has one column, so the notes panel is below the text. The specification calls for a sidebar or mobile bottom sheet. |
| Backup dominates the library | Its card precedes upload and the book list. |
| Book cards are cluttered | The extraction form is always expanded; delete and read have similar prominence. |
| Inconsistent spacing | CSS, `sx` values, and MUI defaults are mixed without a shared scale; some containers have double padding. |
| Duplicated code | `LibraryView`, `UploadSection`, `BackupSection`, `useManualPosition`, `useReadingProgress`, and `useReaderPosition` are unused by the app; `ExtractionControls.tsx` is imported only by the unused `LibraryView`. `App.tsx` and `Reader.tsx` still contain the active logic inline, contrary to `ISSUE_38_PLAN.md` and `architecture.md`. |
| Events view defects | `EventsView` has hard-coded German text, displays the zero-based position, and shows the wrong empty-state text. The reader's events button label is also hard-coded. |

## Target design

### Library

Books come first. Language, theme, and backup move to a settings page.

```text
Lesebegleiter                          [+ Buch]  [⚙]
─────────────────────────────────────────────────────
Der Zauberberg                        [Lesen]  [⋮]
Thomas Mann · Notizen ▓▓▓▓░░ 64 %
─────────────────────────────────────────────────────
Effi Briest                           [Lesen]  [⋮]
Theodor Fontane · Keine Notizen
```

- The card menu (⋮) contains note extraction, opened as a dialog with the
  chapter range, and book deletion. Active progress and errors stay visible on
  the card.
- "+ Buch" opens an upload dialog. The retry-parsing option appears only after
  a failed import.
- Backup keeps its warnings and its restore and deletion confirmations remain.
- Implemented without the notes coverage bar: the API reports only the progress
  of the latest extraction run. Cards show the status and that run instead. The
  settings page is reachable from the library only.

### Reader

A slim sticky header sits above the text.

```text
←  Der Zauberberg      ☰ Kapitel 3 ▾     Aa  🔍  ⋮
 Lesen   Kapitel   Personen   Ereignisse   ◉ Stand: 34 %
─────────────────────────────────────┬──────────────
                                     │ Nachschlagen
    Book text, about 65 characters   │ [Suche…    ]
    per line, serif                  │ Personen …
                                     │
    ‹ Voriges         Nächstes ›     │ (collapsible)
```

- **Views:** accessible tabs with short names; a bottom bar on mobile.
- **Position chip:** replaces the position card and opens the existing
  chapter/percentage form. A manual position is shown prominently
  ("Manuell: 60 % ✕") because it can reveal later content.
- **Aa menu:** font size, line spacing, text width, font, and reading
  background, stored locally in the browser.
- **Lookup:** sidebar from about 1100px, drawer below that, bottom sheet on
  mobile. One search field with suggestions replaces the type filter, entity
  select, and search field. Selected text offers a "Nachschlagen" action.
- **Overflow menu (⋮):** notes export.

### Colors and spacing

- Keep the light palette. Calculated contrast is sufficient: text 15.6:1,
  secondary text 6.1:1.
- Dark palette starting values: surface `#1b1a17`, text `#ddd6c9` (12.1:1),
  secondary text `#a39c8e` (6.4:1), accent `#a3b899` (8.2:1).
- Sepia reading background: `#f4ead7` with text `#3b3226` (10.5:1).
- Define colors and an 8px spacing scale centrally in the theme. Keep the
  `theme-color` metadata and PWA manifest consistent.

## Implementation steps

Each step is a separate branch and pull request, based on the previous one
being merged. Sizes are relative estimates.

1. **Reading text fix (S).** Make the intended font, size, line height, and
   paragraph spacing effective; limit line length; remove the visible moving
   highlight while keeping `aria-current`.
   *Done when:* a regression test that first fails checks the computed
   paragraph typography.
2. **Connect existing modules (M).** Use the extracted components and hooks,
   or remove those that are no longer useful. Current `App.tsx` and
   `Reader.tsx` behavior is authoritative: the copies have diverged
   (`LibraryView`, for example, still uses plain HTML buttons).
   *Done when:* duplicates are gone, existing tests pass, and there is no
   visible change.
3. **Design foundation (M).** Add theme tokens, spacing, the warm dark
   palette, and the app header.
   *Done when:* colors have one source and light, dark, and system modes work.
4. **Library (M).** Add book cards, card menu, upload and extraction dialogs,
   and settings page with backup.
   *Done when:* all existing library actions remain available and books are
   the first content below the header.
5. **Reader frame (L).** Add the header, tabs, chapter selection, and position
   chip. Separate source navigation from the saved position and add the return
   action. The Aa menu and the lookup button of the target design belong to
   steps 6 and 7.
   *Done when:* a source jump, and scrolling after it, neither save progress
   nor change the notes position until the user returns or explicitly resumes
   reading there; a manual position is always visible.
6. **Reading experience (M).** Switch to page scrolling and add
   previous/next-chapter navigation and the Aa menu.
   *Done when:* position tracking, restore, and the sticky-header offset are
   covered by tests written before the change.
   Delivered in two parts: page scrolling with chapter navigation first, then
   the Aa menu. Opening or returning to the reader scrolls to the reading
   position (replacing the page-top behavior of #98). Because lookup would sit
   below the text, the first part already moves it into a drawer opened from the
   header, ahead of step 7. In the Aa menu, "reading background" offers the app
   theme (default), light, sepia, and dark for the text area only.
7. **Lookup (L).** Add the sidebar, drawer, bottom sheet, combined search, and
   selection action.
   *Done when:* lookup uses the same position rules as before in all layouts.
   Delivered in two parts: the combined search field first, then the layouts and
   the selection action. The sidebar starts closed, is toggled with the
   magnifier, and the browser remembers it. The selection action searches at
   once. One position rule changes: during a source visit, selected text is
   never searched later than the notes position.
8. **Content views (M).** Make chapters, persons, and events consistent and
   collapsible; fix the `EventsView` defects listed above. The hard-coded
   text, position display, and empty-state text of `EventsView` are already
   fixed (#91), and the events tab label is translated (step 5).
   *Done when:* all text is available in German and English and displayed
   positions match the other views.
   Chapters and events group by chapter in reading order with the newest one
   open; persons and relationships start closed. Events and relationships gained
   the source jump, and fact kinds are translated.

## Risks

- **Spoiler boundary in step 6:** position tracking depends on the scroll box.
  An incorrect observer root or header offset shifts the saved position and
  therefore what notes are shown.
- **Navigation in step 5:** source jumps currently overwrite the saved
  position. Selecting a later chapter still advances it and reveals later
  notes; decision 2 does not cover that behavior.
- **Language changes:** reader data effects depend on `copy`, so changing the
  language reloads reader data. Preserve the position when moving this setting.

## Validation

For every step:

- Update affected tests and add new ones without reducing coverage.
- Run `npm test`, `npm run lint`, and `npm run build` from `frontend/`.
- Check German and English, keyboard operation, visible focus, and light and
  dark modes; inspect at 360, 768, and 1440px.
- Update `PROJECT_SPEC.md` and `architecture.md` where behavior or module
  boundaries change.
