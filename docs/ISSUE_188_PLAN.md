# Issue 188, part 3: Compare extraction configurations

Status: planned.

## Goal

Decide from measured runs whether a configuration change improves the
extraction, and whether the evidence rule for facts is too lenient or the
protection rules too strict. Parts 1 and 2 of issue 188 added the metrics this
comparison reads (failed jobs by cause, abridged and altered fact evidence).

## Test object

The private reference book: chapters 1–5 of a personally owned novel, with
target notes in the gitignored `evaluation/private/` folder. Results are
recorded as counts only; no book text, names from it, or target contents enter
the repository, issues, or pull requests.

## Decisions

1. **Two runs per configuration.** The three runs of issue 39 varied by about
   ±3 found facts and ±2 split entries with unchanged settings. A difference
   counts only if both runs of a configuration lie outside the range of both
   baseline runs, or if it shows in a deterministic test.
2. **One change per stage.** Each stage changes one setting against the
   baseline, so a difference has one cause.
3. **Only settings first.** Stages 1 to 3 change `.env` values only and need no
   code. A rule change (stage 4) needs a setting of its own in code first and is
   only built if stages 1 to 3 point to it.
4. **Same code for all runs of a stage.** The backend is rebuilt once before
   stage 1; between runs only `.env` changes. A code change in between starts
   the baseline again.
5. **Results per run.** After each run the evaluation and the yield report are
   saved to `evaluation/private/runs/` and the counts are added to a table in
   issue 188.

## Stages

| Stage | Configuration | Change against the baseline | Runs |
|---|---|---|---|
| 1 | A: baseline | current `.env`: extraction model, 40 paragraphs and 20,000 characters per block | 2 |
| 2 | B: smaller blocks | `EXTRACTION_MAX_PARAGRAPHS_PER_BLOCK=20`, `EXTRACTION_MAX_BLOCK_CHARACTERS=10000` | 2 |
| 3 | C: stronger model | `OPENAI_MODEL` set to a stronger model the owner picks | 2 |
| 4 | D: rule change, conditional | stricter fact evidence (every excerpt part in the paragraph) or a merge rule, as a new setting | 2 |

Stage 4 is built only if stage 1 shows altered fact evidence above 5 % of the
stored facts, or if stages 2 and 3 show many facts dropped for missing evidence
(`extraction_yield_report`) that a looser rule would keep.

## Metrics per run

From `python -m app.extraction_evaluation` with the private targets:

- spoiler violations (must stay 0),
- target entities found, split, conflated, entries not in the targets,
- target facts found,
- fact evidence: stored, abridged, with altered parts,
- failed jobs by cause, skipped blocks,
- input and output tokens, and the cost with `--input-price`/`--output-price`.

From `python -m app.extraction_yield_report`: received, kept, and dropped
items per kind and drop reason.

## Cost

One run of the five chapters took about 127,000 input and 60,000–66,000 output
tokens with the baseline model; the summaries use their own model on top.
Smaller blocks send the instructions and the known entries more often, so
stage 2 is expected to need more input tokens. Stage 3 costs as much as the
chosen model's price list says. Stages 1 to 3 are six runs, about 0.8 million
input and 0.4 million output tokens at baseline size.

## Decision

After stage 3 the table in issue 188 states for each configuration whether it
is better, worse, or not distinguishable from the baseline. The default
configuration changes only for a configuration that is better without spoiler
violations and whose extra cost the owner accepts.
