# Development Guide

## Prerequisites

- Git
- Docker with Docker Compose for the recommended full-stack workflow
- For local checks: Python 3.12+, `uv`, and Node.js 22+

## Run the application

The recommended local workflow starts the production-style backend and
frontend through Compose from the repository root:

```bash
docker compose up --build
```

This is the default Compose configuration: it does not bind source directories
and Uvicorn does not use reload mode. The frontend port binds only to loopback
by default. For Python source changes and Uvicorn reload mode, use the explicit
development override:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

Do not name the development file `compose.override.yaml`; Compose loads that
file automatically whenever `docker compose` is run. Keeping development opt-in
prevents source mounts and reload mode from being enabled on a server by
accident.

The application is available at <http://localhost:8080>. To stop it:

```bash
docker compose down
```

For environment variables and privacy details, see the root
[README](../README.md) and `.env.example`. Keep local secrets in `.env`, which
must not be committed.

Compose passes each backend setting to the container by name, so a setting
missing from the backend `environment` list in `compose.yaml` is silently
ignored there. When you add a setting, add it to that list with the same
default as in `backend/app/config.py`; `tests/test_compose_environment.py`
fails otherwise.

## Backend dependencies

The backend uses `uv` and a committed `uv.lock` lockfile. From `backend/`:

```bash
uv sync --locked --extra dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

CI rejects unformatted backend code; `uv run ruff format .` fixes it. To make
`git blame` skip formatting-only commits, run this once per clone:

```bash
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

After changing runtime or development dependencies in `pyproject.toml`, update
the lockfile and review the resulting dependency changes:

```bash
cd backend
uv lock
git diff --stat uv.lock pyproject.toml
```

Commit `pyproject.toml` and `uv.lock` together. Use `uv lock --check` to verify
that the manifest and lockfile agree. The Docker build and CI install the same
locked resolution; CI does not resolve dependencies from version ranges alone.

## Backend log files

`docker compose logs` loses a container's output when `docker compose up
--build` replaces it. The backend therefore also writes its logs to
`/app/data/logs/backend.log` in the `reading-data` volume. At midnight the file
is renamed with the date appended (`backend.log.2026-12-21`) and a new one
starts; files older than `LOG_RETENTION_DAYS` (default 14) are deleted at that
rotation. `LOG_LEVEL` (default `INFO`) applies to the console and the file.
Uvicorn's access log stays on the console only, because the container health
check calls the API every ten seconds.

Follow the current file, or list the kept days:

```bash
docker compose exec backend tail -f /app/data/logs/backend.log
```

```bash
docker compose exec backend ls -l /app/data/logs
```

Outside Compose, `LOG_DIR` is unset and logs go to the console only. Set
`LOG_DIR` in the environment to write files there as well; `CONTAINER_LOG_DIR`
in `.env` only sets the directory inside the container.

## Extraction yield report

To see how many items of the model's answers reached a book's notes, and why
the others were dropped, sum the counts of its extraction checkpoints. With the Compose stack running,
list the books with their ids, then report one of them:

```bash
docker compose exec backend python -m app.extraction_yield_report
```

```bash
docker compose exec backend python -m app.extraction_yield_report <book-id>
```

Without Compose, run `uv run python -m app.extraction_yield_report <book-id>`
from `backend/`. The report lists, per item kind, the received, kept, and
dropped items and the drop reasons, with `evidence_missing` broken down by how
close the evidence came (see the architecture overview); it contains counts
only, no book text. Blocks extracted before the counts existed are reported as
"without counts", and missing evidence counted before the breakdown existed as
"unclassified".
With `EXTRACTION_SECOND_PASS=true` (the default), a `second pass:` section follows with the
items of the second requests and the number of blocks whose second answer
stayed invalid. Its `already_covered` facts were dropped because their paragraph
already had a fact. Blocks that needed no second request count with no items.

## Extraction evaluation

To measure the extraction against target notes (spoiler violations, entity
and fact coverage, errors, tokens), write the synthetic reference book, upload
it in the app, extract it, and evaluate it:

```bash
docker compose exec -T backend python -m app.extraction_evaluation --write-reference-epub - > reference.epub
```

```bash
docker compose exec backend python -m app.extraction_evaluation <book-id>
```

For non-fiction there are synthetic books about an invented programming language,
about saving on invented islands, and about raising children with invented methods.
Add `--reference programming`, `--reference finance`, or `--reference parenting` to
both commands and upload the book as non-fiction with
that subject. Extracting any of these books sends requests that are **paid**
with OpenAI and count toward the plan's usage limit with Claude.

Failed extraction jobs are broken down by cause: `rate_limit`, `invalid_output`
(the model's answer stayed invalid), `cancelled`, and `other`. Skipped blocks
always had an invalid answer. A job that was resumed after an error counts by
its current state only. The `fact evidence` line counts the stored facts whose
excerpt the model shortened with an ellipsis (`abridged`) and, of those, the
ones with a part that is in neither the fact's paragraph nor an earlier one of
its chapter (`with altered parts`): a fact combining paragraphs quotes each of
them and is stored at the last, and one part that locates a paragraph is enough
to store a fact. The `fact language` line counts the stored facts that are not
written in `APP_OUTPUT_LANGUAGE`, judged coarsely by frequent words; only German
and English can be checked. Add
`--input-price` and `--output-price` (per million
tokens, from the provider's current price list) to include the cost. To evaluate your own book,
write a target file in the format of `backend/app/evaluation/reference_targets.json`
and pass it on stdin; keep it in the gitignored `evaluation/private/` folder or
outside the repository, and write no quotes from the book into it:

```bash
docker compose exec -T backend python -m app.extraction_evaluation <book-id> --targets - < evaluation/private/<book>.json
```

Without a book id the command lists the books with their ids.

## Extraction check

To have a model look for wrong facts and wrong name assignments in a book's
stored notes, run the check on a finished extraction:

```bash
docker compose exec -T backend python -m app.extraction_check <book-id>
```

It sends one request per extracted block (**paid** with OpenAI, counted toward the
plan with Claude), with the extraction model of the selected `AI_PROVIDER` or the
model given with `--model`, and changes no data. The report counts the doubtful
facts and names by reason, then lists them; `unknown numbers` counts answers
that named no supplied item. Unlike the other two reports it contains stored
notes, so write it only to the gitignored `evaluation/private/` folder or outside
the repository. When the provider fails midway, the blocks checked so far are still
reported and the command exits with 1. The reports are only hints: in the
measurement in issue 202, `gpt-5.4` was right about the reported names, but a
third of its reported facts were false alarms, and `gpt-5.4-mini` was unusable
for this check. Name a stronger model with `--model`.

## Local checks

See [testing.md](./testing.md) for the configured backend and frontend test,
lint, and build commands.

## Branch and pull request workflow

- Create a new, task-specific feature branch for every task from freshly
  fetched `origin/main` (for example, `feature/MJS/<task-name>`). Create it
  without tracking `origin/main`, then push it with
  `git push --set-upstream origin <branch-name>` so its upstream is its own
  matching `origin/<branch-name>`, not `origin/main`.
- Keep changes on that feature branch; do not merge locally or push directly
  to `main`.
- CI runs backend, frontend, image-build, and Compose-smoke checks for pull
  requests and pushes to `main`. Pull requests are squash-merged after all
  checks pass, either by the repository owner through the GitHub UI or by an
  AI assistant with `gh pr merge --squash` once the owner has approved that
  specific pull request in chat.
- Describe the purpose, behavior, and relevant test results in the pull
  request.
