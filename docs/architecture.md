# Spesa architecture

## Purpose

Spesa is a Python pipeline that turns photographs of Italian grocery receipts
into inspectable, structured data for personal spending analysis.

Banking applications know that a transaction happened at a supermarket and
know its total amount. They do not know which products were bought, in which
quantities, at which unit prices, or for which practical purpose. Spesa builds
that missing line-item dataset from receipts.

The project is a personal tool under active development, not a universal
receipt-scanning product. Its architecture is designed around the layouts and
failure modes found in real receipts while keeping the resulting transformations
explainable and reusable.

## Architectural thesis

The defining decision is:

> The AI reads the receipt; deterministic code decides what it means.

Visual transcription is intrinsically uncertain. Associating a quantity with
an item, allocating a discount, validating a total, or mapping a product to a
category should not be uncertain when an explicit rule can perform the task.

A single model call from photograph to final JSON can return an answer that is
well formed and plausible but false. Spesa therefore separates perception from
domain interpretation:

- a hosted multimodal model transcribes visible lines in order;
- local Python code parses and validates those lines;
- explicit CSV mappings and overrides add human knowledge;
- reports consume versionable tabular output.

This boundary provides:

- reproducibility: the same transcription produces the same parsed result;
- traceability: structured values retain their source lines and images;
- testability: receipt layouts and regressions can be represented as fixtures;
- reprocessing: parser improvements do not require a new paid OCR call;
- visible uncertainty: missing or ambiguous information becomes a warning;
- replaceability: another OCR implementation can target the same raw contract.

The system prefers a visible warning over silently fabricated certainty.

## System overview

```mermaid
flowchart TD
    A[Receipt images] --> B[OCR transcription]
    B --> C[Raw transcription JSON]
    C --> D{Multi-photo receipt?}
    D -->|no| E[Deterministic parser]
    D -->|yes| F[Explicit group manifest]
    F --> G[Recomposed transcription]
    G --> E
    E --> H[Parsed receipt JSON]
    H --> I[Item CSV export]
    I --> J[Mapping and manual corrections]
    J --> K[Enriched item CSV]
    K --> L[Reports and charts]
```

Each arrow crosses an explicit data boundary. Intermediate artifacts are kept
because they are part of the debugging model, not temporary implementation
noise.

## Trust and privacy boundary

OCR is the only stage that sends receipt content to an external service. All
subsequent parsing, grouping, validation, enrichment, export, and analysis are
performed locally.

Real inputs and most derived artifacts are private:

```text
.env
scontrini_originali/
receipt_groups/
trascrizioni/
trascrizioni_ricomposte/
parsed_receipts/
exports/
data/consumption_observations.csv
data/item_quantity_overrides.csv
data/manual_items.csv
```

The public repository contains source code, synthetic or anonymized fixtures,
and deliberately approved documentation assets. Tests must not depend on
private files, network access, or an API key.

## Stage 1: source images

Original photographs live locally in:

```text
scontrini_originali/
```

Supported input extensions include HEIC, HEIF, JPEG, and PNG. Each input is
prepared as a temporary JPEG for the OCR request. The conversion applies the
EXIF orientation to the image pixels before encoding, so a photograph displayed
upright by an image viewer also reaches the OCR in that orientation. The
original file is left unchanged, including its metadata.

An image is not necessarily a receipt. A logical receipt may be represented by
several overlapping photographs. That relationship is handled explicitly at a
later stage.

## Stage 2: OCR transcription

The OCR boundary is implemented by:

```text
scripts/ocr_scontrino.py
```

Its responsibility is deliberately narrow:

- preserve the physical line order;
- preserve numbers, punctuation, symbols, abbreviations, and ambiguity;
- mark an unreadable fragment rather than inventing it;
- avoid joining, splitting, classifying, or semantically correcting lines.

The minimal transcription contract is:

```json
{
  "raw_lines": [
    "2 x 0,99 EUR",
    "BEV SOIA 22% 1,98",
    "TOTALE COMPLESSIVO 1,98"
  ]
}
```

Individual transcriptions are stored in:

```text
trascrizioni/<image-id>.json
```

The raw-line contract is the replaceable OCR boundary. A future OCR backend
does not need to reproduce the current API integration; it needs to produce a
valid ordered `raw_lines` list and preserve any supported source metadata.

## Stage 3: explicit multi-photo grouping

Multi-photo relationships are declared in JSON manifests under:

```text
receipt_groups/
```

They are not inferred solely from nearby timestamps. A minimal manifest is:

```json
{
  "receipt_id": "20260601_121001",
  "fragments": [
    "20260601_121001",
    "20260601_121006"
  ]
}
```

A fragment can also be an object with explicit `id`, `transcription`, and
`image` fields. The manifest order is significant.

The registry and composition logic live in:

```text
scripts/receipt_groups.py
scripts/group_receipt_transcriptions.py
scripts/processa_cartella.py
```

The grouping invariants are:

- every fragment belongs to at most one logical receipt;
- a manifest contains at least two distinct fragments;
- each image may retain its individual OCR transcription;
- existing individual transcriptions are reused;
- a group produces one canonical recomposed transcription;
- a group produces one canonical parsed receipt named by `receipt_id`;
- fragments are not also treated as independent purchases;
- a missing image, missing transcription, or OCR failure must not create a
  partial canonical receipt;
- groups unrelated to the folder currently being processed are ignored;
- historical parsed fragment files are ignored during export, not silently
  deleted.

Recomposition uses structural overlap between ordered fragments. The output is
stored in:

```text
trascrizioni_ricomposte/<receipt-id>.json
```

In addition to `raw_lines`, a recomposed transcription records:

- the canonical `receipt_id`;
- source images and source transcriptions;
- the manifest path;
- fragment metadata;
- merge steps and merge warnings;
- the warning `documento_ricomposto_da_frammenti`.

These details make the merge itself inspectable.

## Stage 4: deterministic parsing

The parser is implemented primarily by:

```text
scripts/parse_scontrino_raw.py
scripts/receipt_grammars/
```

It transforms ordered raw lines into a structured receipt. The parser uses
small recognizers and layout-specific rules rather than a second model call or
one monolithic regular expression.

Responsibilities include:

- identifying the item area and the final total;
- extracting store, date, document, payment, and VAT metadata;
- reconstructing quantity and unit-price pairs;
- associating multiline item descriptions;
- recognizing services and different receipt layouts;
- allocating an item discount when the association is supported;
- keeping receipt-level or ambiguous discounts explicit;
- calculating item and discount totals;
- comparing the calculated total with the printed total;
- preserving unparsed lines and structured warnings.

The parser must tolerate degraded input where useful. Examples include a
cropped or missing header, an unidentified store, a three-decimal unit price,
an OCR error, a separated quantity line, or a generic product description.
Incomplete input is not automatically invalid input.

The item area accepts both price-column headers and the exact header
`DESCRIZIONE IVA EURO`, allowing case and whitespace variations. The final
`TOTALE COMPLESSIVO` label is recognized regardless of letter case. Monetary
amounts accept a comma or a dot as the decimal separator, with two decimal
places for amounts and two or three for unit prices.

In addition to percentage-before-price rows, the parser accepts
`DESCRIPTION 2,40 B` and `DESCRIPTION 2.40 B`: the final letter is preserved as
`vat_code`. Numeric VAT rates are resolved only from an explicit, unambiguous
legend such as `B: IVA 10,00%` or `B: IVA 10.00%`, including legends printed
after the total. Codes without a numeric legend, such as a ventilation code,
keep `vat_rate=null` and the item warning `aliquota_iva_non_determinata`.
Conflicting legends produce `legenda_iva_ambigua:<code>`. Non-integer rates
are not truncated to the integer VAT field: they remain unresolved with
`aliquota_iva_non_supportata:<code>`.

Dates also accept `dd/mm/yy` or `dd/mm/yyyy` followed by `hh:mm`, optionally
with `DOC. number-number` on the same line. Two-digit years follow Python's
`strptime` convention (`00`–`68` are 2000–2068, `69`–`99` are 1969–1999).
Invalid calendar dates or times produce `data_ora_non_valida`; the filename
is not substituted for the printed date.

### Parsed receipt contract

Parsed receipts are stored in:

```text
parsed_receipts/<receipt-id>.parsed.json
```

Their current conceptual structure is:

```mermaid
classDiagram
    class ParsedReceipt {
        receipt_id: string
        source_images: SourceImage[]
        store: Store
        datetime: ReceiptDateTime
        document: Document
        payment: Payment?
        items: Item[]
        discounts: Discount[]
        totals: Totals
        validation: Validation
        warnings: string[]
        unparsed_lines: string[]
    }

    class Item {
        line_index: integer
        description_raw: string
        quantity: number
        unit: string
        unit_price: number?
        gross_amount: number
        discount_amount: number
        net_amount: number
        raw_lines: string[]
        warnings: string[]
    }

    class Discount {
        line_index: integer
        amount: number
        applied_to_line_index: integer?
        scope: string?
        raw_lines: string[]
    }

    ParsedReceipt --> Item
    ParsedReceipt --> Discount
```

At the receipt level, the important fields are:

| Field                    | Meaning                                                       |
| ------------------------ | ------------------------------------------------------------- |
| `receipt_id`             | Stable identifier for the logical receipt.                    |
| `source_images`          | Images from which the receipt was transcribed.                |
| `store`                  | Brand, business name, address, and VAT number when available. |
| `datetime`               | Separate ISO date and time values.                            |
| `document`               | Printed document identifier when recognized.                  |
| `payment`                | Payment method and amount when recognized.                    |
| `items`                  | Parsed purchase or service lines.                             |
| `discounts`              | Item-level and receipt-level discounts.                       |
| `totals`                 | Printed total and reconstructed aggregates.                   |
| `validation.match_total` | Whether the reconstructed and printed totals agree.           |
| `warnings`               | Receipt-level uncertainty and validation failures.            |
| `unparsed_lines`         | Item-area lines that were not safely interpreted.             |

Every item retains a canonical `line_index` and the `raw_lines` used to build
it. Optional fields such as `vat_code` appear only when the layout supplies the
corresponding information.

### Discounts and totals

An item discount is allocated only when the parser has a supported association,
currently including adjacency and compatible VAT information. The item then
records its gross amount, discount amount, and net amount, while the discount
records `applied_to_line_index`.

For the price-then-code layout, `SCONTO OFFERTA -0,60` (or `-0.60`) without
a VAT field is allocated only to an item immediately preceding it in the
source, or to that item's consecutive discount lines. A gap leaves the
discount explicit and unallocated. `SUBTOTAL` and `SUBTOTALE` do not create
additional items. An explicit `SCONTI/MAGG. - RIEPILOGO IVA` or `RIEPILOGO IVA`
header ends the item area: repeated discounts in the fiscal summary are not
counted again, while a following final total is still recognized.

Receipt-wide discounts remain scoped to the receipt. Discounts that cannot be
safely allocated remain explicit and produce warnings rather than being forced
onto an arbitrary item.

Validation uses:

```text
sum(item gross amounts) + sum(discount amounts) == printed receipt total
```

within the implemented cent tolerance. A matching total catches many missing
or misassociated lines, but it does not prove that every OCR character or item
description is correct.

### Warning semantics

Warnings are part of the data contract. Representative warnings include:

```text
intestazione_negozio_mancante
punto_vendita_non_identificato
totale_mancante
totale_non_validato
sconto_non_allocato
sconti_non_ancora_allocati_agli_articoli
quantita_senza_articolo_successivo
quantita_con_importo_senza_descrizione_successiva
quantita_inferita_da_importo_e_prezzo_unitario
documento_ricomposto_da_frammenti
```

A warning records uncertainty without erasing useful data. An unrecognized line
stays available in `unparsed_lines` so that a later parser version can explain
it.

## Stage 5: item export

`scripts/export_items_csv.py` flattens parsed receipts into:

```text
exports/items.csv
```

One row represents one parsed item. The current columns are:

```text
receipt_id
receipt_date
receipt_time
store_brand
store_name
store_address
source_image_count
primary_source_image
line_index
description_raw
description_norm
category
quantity
unit_price
gross_amount
discount_amount
net_amount
vat_rate
parser_warning
receipt_status
receipt_match_total
receipt_warning
receipt_unparsed_line_count
```

The stable key for an item is the pair:

```text
receipt_id + line_index
```

During export, the receipt-group registry marks non-canonical fragment IDs as
obsolete. Parsed files with those IDs are skipped so they cannot duplicate the
canonical logical receipt.

### Receipt-level quality and coverage

`scripts/receipt_quality.py` inventories the union of available photographs,
individual and recomposed transcriptions, parsed receipts, and declared groups.
It emits one record per logical document, including documents with no parsed
file or no items. Non-canonical grouped fragments do not become separate
receipts. "Complete" refers to these local sources, not to purchases or photos
that have never been added to the project.

The inventory describes the **saved parsed files**. It does not silently run
the latest parser, OCR, or export pipeline. Records preserve source paths,
missing/invalid transcriptions, duplicate or missing images, item count, date,
printed and calculated totals, reconciliation, unparsed-line count, receipt
warnings, and aggregated item warnings.

The added item columns are additive: `parser_warning` retains its original
item-level meaning; `receipt_warning` carries receipt-level warnings and
derived problems such as a missing date or failed total. `receipt_status`
and `receipt_match_total` expose the receipt's state on every exported item.
`receipt_unparsed_line_count` also makes uninterpreted lines visible without
assuming every administrative or scale line is an invalid purchase.

Every item export writes adjacent `items.receipts.csv` (the readable inventory)
and `items.quality.json` (schema version 1). The JSON binds the inventory to the
exact CSV bytes with SHA-256 and carries source-coverage availability and filter
history. Enrichment propagates these files using its own output stem, including
period-specific stems. A mismatching sidecar stops the operation and requests
regeneration; an older CSV without a sidecar remains readable but is explicitly
marked as having unverified source coverage. The source coverage cannot be
reconstructed from item rows alone because empty receipts have already vanished.

Generated quality files are outputs, not manual correction inputs. The standalone
command `uv run python -m scripts.receipt_quality` refreshes only the independent
`exports/receipt_status.csv` inventory. It does not replace an export's sidecar.
Folder processing includes the inventory under `results["qualita"]`, prints its
summary, and its CLI saves the same independent inventory, covering existing
parsed files even when processing skips them.

## Stage 6: enrichment and human correction

Enrichment is implemented by:

```text
scripts/enrich_items.py
```

It combines automatic item rows with three explicit forms of human knowledge.

### Exact product mapping

`data/product_mapping.csv` maps the exact `description_raw` printed by a store
to semantic and normalization fields:

```text
pattern
description_norm
category
function
reference_quantity
reference_unit
normalized_automatically
```

Matching is deliberately exact. There is no fuzzy matching or generic
`contains` rule. This prevents a superficially similar receipt description
from being silently assigned the wrong product identity.

When enrichment encounters an unknown or semantically incomplete product, it
appends an incomplete mapping row for later review. Quantity and unit can be
pre-filled when the parser supplied them, but semantic completion remains a
deliberate human action.

### Per-item quantity overrides

`data/item_quantity_overrides.csv` corrects a particular purchase when the
general product mapping cannot express its quantity. Valid overrides are keyed
by `receipt_id` and `line_index`, require `status=ok`, and take precedence over
the general mapping's reference quantity and unit.

Typical uses include a multipack not visible in the receipt description or a
quantity learned from an external label. The correction changes the derived
interpretation, not the OCR source.

### Manual item reconstructions

`data/manual_items.csv` represents purchases whose detail cannot be recovered
from an ordinary receipt parse but is supported by another document or explicit
manual reconstruction.

Accepted rows require `status=ok`. The file distinguishes:

- `payment_date`: when money changed hands;
- `competence_date`: the period to which the purchase belongs;
- `source_type`: the provenance of the row;
- `supporting_document`: the evidence used;
- `replaces_receipt_id`: an automatic receipt to replace, when applicable;
- `expected_transaction_total`: the amount against which reconstructed rows
  must reconcile.

Manual transactions are validated for duplicate keys and, when an expected
total is supplied, for accounting reconciliation. If a reconstruction replaces
an automatic receipt, the original automatic rows are excluded before the two
sources are combined.

The quality inventory uses the same validated, approved manual inputs.
`gestito_manualmente` requires a replacement with an expected total that
reconciles. The original parser problems remain available in the record rather
than being erased. Referenced supporting documents are labeled
`documento_supporto` and their automatic rows are excluded from enrichment so
they cannot become additional purchases. A manual adjustment without replacement
does not resolve an automatic parsing failure. Changed or withdrawn approvals
are re-evaluated during enrichment. Independent approved manual transactions
have their own role and do not require invented photographs or OCR artifacts.

### Enriched output

The default output is:

```text
exports/items_enriched.csv
```

This is the direct input for downstream analysis. Reporting code should not
repeat the mapping merge or invent a parallel normalization layer.

Enrichment can use inclusive `--from-date` and `--to-date` bounds and can select
either `payment` or `competence` as the date basis. A filtered execution writes
to a filename that includes its basis and interval; it does not overwrite the
complete default export.

## Stage 7: analysis

`scripts/analyze_spending.py` reads an enriched CSV and writes period-specific
results beneath:

```text
exports/analyses/
```

It supports inclusive date bounds and the same two date bases used during
enrichment. Its standard outputs include:

- daily spending CSV and line chart;
- spending by function CSV and bar chart;
- spending by category CSV and bar chart;
- spending by source type CSV;
- a textual period summary with total, daily average, and 30-day projection;
- optional composition CSV and pie chart for a selected function.
- `receipt_status.csv`, with every inventoried document, its quality state,
  available/selected item rows, and inclusion or exclusion from the analysis;
- `data_quality.txt`, also appended to `summary.txt`, describing source coverage,
  unresolved and manually handled cases, and date-filter exclusions.

Quality outputs are written even if no item survives the date filter. Inventory
counts describe all source documents; inclusion counts describe the actual input
and selected rows. Filter history preserves missing-date and out-of-period
exclusions made during enrichment, before analysis received the CSV. Missing
dates cannot be assigned to a requested period. A failed receipt total is
reported but does not automatically exclude its items or alter spending totals.

Reports are derived from the enriched dataset. Production totals and categories
must not be duplicated as literals in analysis code.

Additional scripts provide narrower views, including basic item analysis,
normalized price checks, and comparisons across stores.

## Failure model and observability

Spesa distinguishes three kinds of failure:

1. **Invalid contract** - malformed JSON, missing required columns, duplicate
   identifiers, or an invalid manifest should stop the affected operation.
2. **Incomplete evidence** - a missing store field, ambiguous quantity, or
   unallocated discount should preserve usable data and add a warning.
3. **Accounting mismatch** - the receipt can still be parsed, but
   `match_total=false` and a warning make the discrepancy visible.

The pipeline does not repair anomalies by deleting them. Investigation starts
from the source image, transcription, raw lines, mapping, and overrides, then
changes the narrowest responsible stage.

This makes debugging a localization problem:

```text
wrong visible text          -> OCR/transcription boundary
right text, wrong structure -> parser or store grammar
right item, wrong identity  -> product mapping
right identity, wrong size  -> item override
right enriched data         -> analysis/reporting
```

## Evolution rules

### Supporting a new receipt case

1. Preserve the minimal awkward input that reproduces the case.
2. Use a synthetic or anonymized fixture.
3. Add a regression test before or with the rule.
4. Extend the narrowest recognizer or store grammar.
5. Assert parsed values, warnings, and totals where available.
6. Run the complete public suite.

Do not solve a deterministic parsing case by making the OCR model infer more
domain semantics.

### Changing a data contract

Fields such as `receipt_id`, `line_index`, column names, and directory roles are
shared across stages. A change requires:

- impact analysis across parser, export, enrichment, analysis, and tests;
- a compatibility or migration decision for existing local artifacts;
- updated fixtures and documentation;
- protection against silently mixing old and new representations.

### Adding automation

Automated classification or inference is acceptable only when its uncertainty
is explicit and the source remains available. Do not replace exact mappings or
manual corrections with hidden heuristics merely to reduce visible incomplete
data.

## Repository structure

```text
scripts/                    pipeline and analysis modules
scripts/receipt_grammars/   store/layout-specific parsing rules
tests/                      public regression suite
fixtures/                   minimal public receipt fixtures
data/product_mapping.csv    exact semantic mapping
data/manual_items_template.csv
                            schema example for manual reconstructions
docs/architecture.md        architectural and data-contract reference
docs/images/                approved public documentation assets
README.md                   active, unfinished narrative README rewrite
README_PREVIOUS.md          earlier README, retained as historical reference
docs/modello_dati.md        concise data-model overview
docs/Riga di comando.md     command-line workflow
CODEX.md                    operational project guidance
AGENTS.md                   operational instructions for coding agents
```

Private and generated directories may exist in a working copy despite being
absent from this public structure.

## Reading the documentation

`README.md` is the active narrative rewrite. Its examples describe the current
workflow, while its prose and structure remain unfinished. The earlier README
is retained in `README_PREVIOUS.md`; its roadmap is historical and may list
features that have since been implemented.

Use this architecture document with the executable code and tests when checking
data contracts. `docs/modello_dati.md` is a shorter overview, and
`docs/Riga di comando.md` collects the command sequence.

## Deliberate limitations

- The parser supports layouts represented by the author's receipts and tests;
  it does not claim arbitrary-receipt compatibility.
- OCR currently has one configured hosted backend, although the raw contract is
  designed to permit replacement.
- Multi-photo grouping is explicit rather than automatically inferred.
- Product semantics rely on exact mapping and reviewed corrections.
- Accounting validation exposes many errors but cannot establish complete OCR
  correctness.

These constraints are not accidental gaps. They keep uncertainty visible and
the system understandable while its supported domain grows through observed
cases.

