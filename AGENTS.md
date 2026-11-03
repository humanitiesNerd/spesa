# AGENTS.md

## Purpose

Spesa is a Python pipeline that turns photographs of Italian grocery receipts
into inspectable, structured data for personal spending analysis.

The central architectural decision is intentional:

> The AI reads the receipt; deterministic code decides what it means.

Keep the probabilistic boundary at visual transcription. Parsing, grouping,
validation, normalization, corrections, export, and analysis must remain
explicit, reproducible, and testable unless the user explicitly requests an
architectural change.

## Instruction scope

This file applies to the whole repository. There are currently no nested
`AGENTS.md` files because the same pipeline invariants cross `scripts/`,
`tests/`, `fixtures/`, `data/`, and `docs/`.

Before editing, read the files directly involved and inspect the existing
tests. Do not assume that a broad refactor is wanted.

## Sources of truth

Use the following precedence when sources disagree:

1. the user's current request;
2. executable code and tests;
3. `docs/architecture.md` for implemented data contracts and design rationale;
4. `README.md` for the active, unfinished narrative rewrite and usage examples;
5. `CODEX.md` and `docs/Riga di comando.md` for operational guidance.

`README_PREVIOUS.md` preserves the earlier README as historical reference.
The active rewrite is now `README.md`; `README2.md` is no longer its name.
Preserve the rewrite's structure and unfinished sections unless the task
explicitly concerns them. `docs/modello_dati.md` provides a shorter overview
of the implemented formats and points to the architecture reference.

Read `docs/architecture.md` before changing a pipeline boundary, persisted
schema, correction precedence, or privacy assumption. When documentation and
implementation disagree, verify the behavior in code and tests and update the
documentation in the same change.

## Development environment

- Python: 3.12 or newer.
- Dependency and command runner: `uv`.
- Test runner: `pytest`.
- Version control: Jujutsu (`jj`), with a colocated Git backend.
- Run commands from the repository root.

Set up the environment with:

```bash
uv sync --locked --all-extras --dev
```

Run the complete public suite with:

```bash
uv run pytest -v
```

The public tests must not require network access, an OpenAI API key, OCR calls,
original receipt images, or private local data.

## Repository map

```text
scripts/                    pipeline and analysis modules
scripts/receipt_grammars/   store/layout-specific parsing rules
tests/                      public pytest regression suite
fixtures/                   minimal versioned parser fixtures
data/product_mapping.csv    exact product normalization mapping
data/*                      local/manual correction inputs, mostly ignored
receipt_groups/             local manifests for multi-photo receipts
trascrizioni/               OCR output for individual images
trascrizioni_ricomposte/    recomposed OCR for logical receipts
parsed_receipts/            deterministic parsed receipts
exports/                    generated tabular data, reports, and charts
docs/architecture.md        architecture and data-contract reference
docs/images/                public documentation assets
README.md                   active, unfinished narrative README rewrite
README_PREVIOUS.md          earlier README, retained as historical reference
CODEX.md                    operational project guidance
docs/modello_dati.md        concise data-model overview
docs/Riga di comando.md     command-line workflow
```

Several local/generated directories can exist in a working copy even though
they are ignored by Git. Their presence does not make them safe to commit.

## Pipeline and invariants

The conceptual flow is:

```text
receipt images
  -> OCR transcription
  -> optional multi-photo recomposition
  -> deterministic parsing and total validation
  -> item CSV export
  -> exact mapping and explicit quantity overrides
  -> enriched CSV
  -> reports and charts
```

Preserve these boundaries:

- `scripts/ocr_scontrino.py` transcribes visible text. It must not silently
  normalize products or invent domain semantics.
- `scripts/parse_scontrino_raw.py` interprets raw lines with explicit rules and
  preserves traceability to source lines.
- Missing or ambiguous information should normally produce a structured
  warning, not a plausible invented value.
- A successful accounting reconciliation is a useful check, not proof that all
  OCR text is correct.
- Product mapping is exact. Do not add fuzzy matching, `contains` rules, or
  automatic semantic classification without an explicit request and tests.
- Manual corrections belong in explicit mapping or override inputs. Do not
  rewrite the source transcription to make downstream output look cleaner.
- Keep stable names across stages, especially `receipt_id` and `line_index`.
- Analysis consumes enriched exports. Do not duplicate normalization logic in
  reporting code.

### Multi-photo receipts

One image is not necessarily one receipt. Relationships are declared by
manifests in `receipt_groups/`; do not infer a group solely from timestamps.

For a grouped receipt:

- each image may have its own OCR transcription;
- fragments are recomposed in declared order;
- the group produces one canonical recomposed transcription and one canonical
  parsed receipt;
- fragments must not also be exported as independent purchases;
- existing fragment transcriptions should be reused;
- a missing fragment or OCR failure must not produce a partial logical receipt;
- obsolete historical fragment outputs are ignored, not silently deleted.

Relevant modules are `scripts/receipt_groups.py`,
`scripts/group_receipt_transcriptions.py`, and
`scripts/processa_cartella.py`.

## Common commands

Process one image (uses the configured OpenAI API and writes local artifacts):

```bash
uv run python -m scripts.processa_scontrino scontrini_originali/RECEIPT.heic
```

Process a folder, including declared receipt groups:

```bash
uv run python -m scripts.processa_cartella scontrini_originali/
```

Reparse an existing transcription without repeating OCR:

```bash
uv run python -m scripts.parse_scontrino_raw trascrizioni/RECEIPT.json
```

Build downstream data in order:

```bash
uv run python -m scripts.export_items_csv
uv run python -m scripts.enrich_items
uv run python -m scripts.analyze_spending
```

Other useful entry points:

```bash
uv run python -m scripts.find_price_comparisons
uv run python -m scripts.analyze_items
uv run python -m scripts.analyze_spending --help
```

Do not run OCR or full data-processing commands merely as a validation step.
They may use a paid external service or modify the user's local dataset. Prefer
tests and synthetic temporary inputs unless the user has asked to process real
data.

## Change workflow

1. Inspect `jj status` and `jj diff` before editing.
2. Treat all pre-existing modifications and untracked files as user work.
3. Identify the smallest affected pipeline stage and its inputs and outputs.
4. Read the relevant tests before changing behavior.
5. Add or update a minimal regression fixture when fixing a parsing case.
6. Make a focused change; avoid unrelated cleanup and renaming.
7. Run targeted tests, then the full suite.
8. Review the diff for generated data, secrets, private receipts, and accidental
   output rewrites.
9. Report what changed, what was tested, and any remaining uncertainty.

Use `jj` for version-control operations, including status, diffs, creating and
describing commits, splitting changes, bookmarks, history, and pushing. The Git
backend does not make Git the project workflow. Do not use Git commands as a
fallback if `jj` fails; report the error and resolve it using `jj`. Use Git
directly only when the user explicitly requests it.

Do not commit, move bookmarks, rewrite history, or push unless the user asks.
Never perform destructive version-control operations without explicit approval.

## Coding conventions

- Prefer small, named functions and straightforward control flow.
- Keep transformations explicit and intermediate data inspectable.
- Prefer several narrow regular expressions to one opaque expression.
- Separate header metadata parsing from receipt-body parsing.
- Preserve raw lines, source-image metadata, warnings, and identifiers.
- Use the existing monetary conversion patterns; avoid introducing additional
  floating-point rounding into parsing and reconciliation.
- Make errors diagnostic. Avoid silent fallbacks and catch-all exception
  handling that discards context.
- Use `pathlib.Path` and injectable paths where the surrounding module already
  does so.
- Avoid new frameworks, dependencies, abstract layers, or elaborate typing
  unless they solve a demonstrated project need.
- Keep user-facing terminology consistent with existing CSV columns and JSON
  fields. Schema changes require migration consideration and regression tests.

## Testing guidance

For parser, grammar, or receipt-layout changes:

- create a minimal synthetic or anonymized fixture in `fixtures/`;
- cover both the parsed values and relevant warnings;
- test accounting totals when the case supplies a total;
- retain the original awkward line layout needed to reproduce the bug.

For filesystem workflows:

- use `tmp_path` and `monkeypatch`;
- redirect output paths away from real project data;
- assert that failure does not leave partial canonical artifacts.

For export, enrichment, and analysis:

- test column names and identifiers, not only row counts;
- cover empty and incomplete values where relevant;
- ensure date bounds remain inclusive;
- ensure filtered runs cannot overwrite the complete export accidentally;
- derive reports from data rather than embedding expected production totals.

Always run at least the affected tests. Before handing off a code change, run:

```bash
uv run pytest -v
```

## Privacy and data safety

Assume that real receipts and derived purchase histories are private.

Never commit or expose:

- `.env` or API keys;
- original receipt images;
- raw or recomposed real transcriptions;
- parsed real receipts;
- real exports, reports, warnings, or manual correction files;
- card details, addresses, fiscal identifiers, or full purchase histories.

Before recording or publishing a change, check `.gitignore`, `jj status`, and
`jj diff`. Public tests and documentation must use synthetic, minimal, or
deliberately anonymized data.
The public history has already required privacy cleanup once; prevention is a
hard requirement.

Do not overwrite or bulk-regenerate the user's real data to test a change.
Generated artifacts may be expensive to reproduce and may contain deliberate
manual corrections.

## Documentation rules

- Update documentation when behavior, commands, schemas, or boundaries change.
- Keep `docs/architecture.md` durable: document implemented contracts and
  design constraints, not temporary priorities or session-specific tasks.
- Keep `README.md` accurate while preserving its unfinished narrative rewrite.
- Keep `README_PREVIOUS.md` clearly labeled as historical reference.
- Format Markdown tables with spaces so every `|` aligns in a monospaced
  editor, including the header and separator rows; verify before delivery.
- Preserve the DataBeers thesis: plausible output is not the same as verifiable
  output, and visible warnings are preferable to silently fabricated certainty.
- Use real/anonymized images only when they are already approved public assets.
- Do not hand-edit generated HTML unless the task specifically targets it;
  update the Markdown source and regenerate through the documented toolchain.

## Definition of done

A change is complete when:

- the requested behavior is implemented at the correct pipeline layer;
- relevant regression coverage exists;
- the full public test suite passes, or any failure is clearly explained;
- no real user data or secret was added to version control;
- source-to-output traceability and structured warnings are preserved;
- existing user changes are intact;
- documentation reflects any changed public behavior.
