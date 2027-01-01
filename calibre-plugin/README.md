# calibre plugin "Lesebegleiter"

Adds a button to [calibre](https://calibre-ebook.com) that opens the selected book in the
reading assistant. It needs calibre 7 or later (tested with 7.6) and an app version whose
`GET /api/books` reports `source_hash`.

## Install

Build the ZIP from the repository root; this needs only Python:

```bash
python3 calibre-plugin/build.py
```

In calibre, open Preferences → Plugins → "Load plugin from file", choose
`calibre-plugin/dist/Lesebegleiter.zip`, and restart calibre. calibre asks where the button
should appear; Preferences → Toolbars & menus changes that later. The plugin expects the app at
`http://127.0.0.1:8080`; the plugin menu has a settings entry for another address.

To update, build the ZIP again and load it the same way.

## Use

- **Button or "Im Lesebegleiter öffnen":** opens the selected book in the default browser. If
  the app does not have it, the plugin asks whether it is a novel or non-fiction (with a
  subject), uploads the EPUB, and opens it. It never starts the AI extraction. An EPUB the app
  cannot read stays in the app's library as a failed import.
- **"Abgleichen":** compares the EPUBs of the calibre library with the app's books. Afterwards
  the plugin offers once per library to create the yes/no column `#lesebegleiter`, which shows
  the books that are in the app. "Spalte „Lesebegleiter“ anlegen …" offers it again. calibre
  shows a new column after a restart; search it with `#lesebegleiter:true`.

Only identical files are recognized. A book uploaded from a different EPUB file counts as
missing, and the button would upload it a second time.

## How it works

- `lesebegleiter/` is the content of the ZIP. `api_client.py` and `matching.py` import neither
  calibre nor Qt and hold the HTTP client and the matching. `jobs.py` runs in calibre's job
  threads, so requests and hashing do not block the window; `ui.py`, `kind_dialog.py`, and
  `config.py` are the interface.
- `library.py` stores the app book of each calibre book in calibre's per-book plugin data: the
  app's book id and the file hash the app knows. The id keeps the link when the EPUB changes in
  calibre, the hash finds the book again when it got a new id (for example from a restored
  backup). A link is removed when the app no longer has the book. The column only displays the
  links, so changing it by hand has no effect beyond the next refresh.

## Tests

Run the unit tests and Ruff from `backend/`, whose environment they use:

```bash
uv run pytest ../calibre-plugin/tests
uv run ruff check ../calibre-plugin
uv run ruff format --check ../calibre-plugin
```

The calibre-facing modules have no automated tests, because CI has no calibre. Try changes to
them with a separate configuration and library, never with your own:

```bash
CALIBRE_CONFIG_DIRECTORY=/tmp/calibre-test/config calibre --with-library /tmp/calibre-test/library
```
