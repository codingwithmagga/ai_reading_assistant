# Testing and Quality Checks

Use the frameworks and commands already configured in this repository. Add or
update tests alongside behavior changes, and prefer tests of observable
behavior over tests coupled to implementation details.

Keep tests focused, deterministic, and independent of execution order. Avoid
excessive mocking: mock external systems and expensive dependencies, not
internal implementation details.

For bug fixes, first reproduce the problem with a failing regression test,
then fix the bug and verify the regression test and relevant neighboring tests.

## Test-driven development

For behavior changes, follow Red–Green–Refactor whenever practical:

1. Write or update a test that specifies the expected behavior.
2. Run it and confirm it fails for the intended reason.
3. Implement the smallest change that makes it pass.
4. Refactor with the relevant tests still passing.

For work where this cycle is not useful, such as documentation-only changes,
use an appropriate validation method instead.

## Backend

The backend uses pytest and Ruff. From `backend/`:

```bash
uv sync --locked --extra dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Verify lockfile consistency with `uv lock --check` after dependency changes.
The Docker build and CI use the same `uv.lock` resolution.

Tests live in `backend/tests/`. Prefer plain `assert`, small focused fixtures,
and parametrized tests for equivalent cases. Cover edge cases, expected
failures, and API error responses. For query/API changes, verify the spoiler
boundary at positions before, at, and after the relevant facts or aliases.

### Integration tests

Add integration tests when they verify important behavior across component
boundaries that isolated unit tests cannot establish on their own. Keep them
focused on a user- or API-visible workflow, use the migrated temporary SQLite
database for persistence, and replace external or expensive services with
fakes.

Useful integration-test coverage in this project includes:

- EPUB upload through the API and persisted books, chapters, paragraphs, and
  parsing jobs (`test_books_api.py`).
- Extraction job processing, persistence, and resume behavior using a fake
  extractor; test the API-to-database flow where these boundaries need to be
  verified together (`test_extraction_jobs.py` and
  `test_workflow_integration.py`). Tolerant extraction (dropped items, skipped
  blocks, retry of skipped blocks, backup of skipped checkpoints) is covered in
  `test_tolerant_extraction.py`; which names locate a relationship, and where it
  starts, in `test_relationship_evidence.py`; the per-reason item counts of each
  checkpoint, the breakdown of missing evidence, their report, and their
  backup in `test_extraction_yield.py`; the evaluation against target notes
  (the reference books and their targets, recorded or hand-written model answers
  in `tests/fixtures/reference_answers.json`, `programming_answers.json`,
  `finance_answers.json`, and `parenting_answers.json`, spoiler, coverage, and error counts, report and
  command) in `test_extraction_evaluation.py`, which never calls OpenAI; the report-only check of facts and names (no later text in a
  request, unknown numbers, invalid answers, unchanged data) in
  `test_extraction_check.py`, with fake answers;
  rolling summaries (order, spoiler boundary,
  skipped and retried summaries, rebuilding after re-extraction, backup) in
  `test_rolling_summaries.py`, the key takeaways of non-fiction chapters
  (storage, backup, migration) in `test_chapter_key_points.py`, and the summary
  prompt per book kind, with frozen copies for novels, in `test_summarizer.py`,
  using the fake summarizer in
  `tests/summary_fakes.py`; the whole-book switch of non-fiction books and its
  refusal for novels in `test_whole_book_lookup.py`. Every direct `process_extraction_job` call in tests
  passes a fake summarizer, and an autouse fixture blanks the credentials and the
  Claude Code program, so no test reaches a model even with real ones in `.env`.
- Automatic backups in `test_automatic_backup.py`: snapshot, lost database, and
  restore with identical content, active extractions, schedule, rotation, and
  reported errors.
- The Claude provider in `test_claude_client.py`, against a stand-in program that
  prints recorded or derived events; the repeated request after an empty answer in
  `test_empty_extraction_answer.py`; waiting for a usage limit and continuing in
  `test_usage_limit_wait.py`.
- Entity, alias, fact, relationship, lookup, recap, and notes-export endpoints
  with real database data and spoiler-boundary positions
  (`test_lookup_api.py`).
- Frontend user workflows across components; the existing App tests are
  UI-level integration tests and mock the API client.

Keep unit tests for isolated logic and specialized edge cases. A unit test may
be removed only when integration tests fully preserve its behavior and all
relevant edge-case coverage; integration coverage is not a reason by itself to
delete tests or reduce meaningful coverage.

E2E tests are intentionally deferred. Do not add an E2E framework or tests
unless the project explicitly takes up that work.

## calibre plugin

The plugin in `calibre-plugin/` is tested with the backend's environment. From
`backend/`:

```bash
uv run pytest ../calibre-plugin/tests
uv run ruff check ../calibre-plugin
uv run ruff format --check ../calibre-plugin
```

The tests cover the API client and the matching, which import neither calibre nor Qt, and
compare the plugin's subjects with `BookSubject`. Check the calibre-facing modules by hand
with a separate calibre configuration; see the [plugin README](../calibre-plugin/README.md).

## Frontend

The frontend uses Vitest, React Testing Library, ESLint, and TypeScript. Node
22 or later is required. From `frontend/`:

```bash
npm test
npm run lint
npm run build
```

Tests live alongside the application in `frontend/src/`. Exercise user-visible
behavior with accessible roles, labels, and text; avoid inspecting component
state or private implementation details.

The test timeout in `vite.config.ts` is 30 seconds, because some whole-app
tests exceed Vitest's default on slower machines. `findBy` and `waitFor` wait up
to 5 seconds (`src/test-setup.ts`).

## API and cross-stack changes

When changing an API contract, update backend tests, backend implementation
and schemas, frontend types/client, and affected frontend tests. Run both
backend and frontend checks for cross-stack changes.
Frontend API-client tests should cover malformed successful responses so
runtime response validation cannot regress.

## CI

GitHub Actions runs backend, calibre plugin, and frontend checks for pull requests and pushes
to `main`. It also builds both container images and starts an isolated Compose
stack on an ephemeral host port, checks `/api/health`, and removes the stack.
The smoke test does not set provider credentials and does not upload private books or
start extraction. The workflow is defined in `.github/workflows/ci.yml`.
