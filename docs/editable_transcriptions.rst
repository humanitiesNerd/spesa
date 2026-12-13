Spesa · Editable transcriptions between OCR and parsing
========================================================

**Operating guide · 13 December 2026.** This appendix expands on
sections 5, 6, 8, 9 and 10 of the architecture document. The examples
are synthetic. Run the commands from the project root and replace the
example names with those generated on your computer.
See `Spesa architecture <architecture.rst>`_.

**The result.** I can photograph a receipt today, review the text on
my computer tomorrow and redo the calculations a month later without
calling OCR again. If I buy directly from a producer who gives me
no receipt, I can record the purchase and find it in the same report.

.. contents:: Contents
   :local:
   :depth: 1

1. The boundary between layers
-------------------------------

An editable document represents **one logical purchase**. Its origin
determines how it is read. A copy derived from a photo keeps its OCR
origin when someone fixes a letter in the text.

.. list-table::
   :header-rows: 1
   :widths: 23 38 39

   * - Stage
     - Purchase with a photographed receipt
     - Purchase without a receipt
   * - Capture
     - Run OCR for each photo. If needed, merge the fragments in the
       order specified by the manifest.
     - Enter the seller, payment and items from the terminal.
   * - Preparation
     - Copy the individual or reassembled transcription only if the
       editable copy is missing.
     - Create the structured document when the user confirms the summary.
   * - Review
     - Correct ``raw_lines``. Keep the captured text, provenance,
       photo references and warnings.
     - Edit the items and their dates for allocating the expense to a
       period. The file can omit OCR lines and tax details.
   * - Interpretation
     - Parse the lines in the copy even if nobody has edited them.
     - Validate the structured items and convert them to the common format.
   * - Result
     - One document in ``parsed_receipts/``, with links to the sources.
     - One document in the same directory, with a manual origin and
       dates per item.

Both paths continue through export, enrichment and analysis. The
quality check distinguishes a missing required photo from a purchase
entered without a receipt.

2. Identity and preservation
-----------------------------

**Decision.** The photo filename identifies the shot. A stable,
sequential ``receipt_id``, such as ``S000042``, identifies the purchase.
A second photo of the same receipt, a correction or a new parser version
leaves this number unchanged. The explicit relationship between fragments
in the manifest determines whether photos belong to the same receipt.

**Example.** The photos ``alto`` and ``basso`` belong to one group. The
two files in ``trascrizioni/`` and the merged result in
``trascrizioni_ricomposte/`` remain available. Downstream there is one
editable copy and one parsed result for the purchase.

.. list-table::
   :header-rows: 1
   :widths: 49 51

   * - Object
     - Meaning
   * - ``trascrizioni_editabili/ocr_S000042.json``
     - The filename prefix and the contents both specify the origin.
   * - ``receipt_id`` set to ``S000042``
     - Key linking the document, inventory, rows and corrections.
   * - ``parsed_receipts/S000042.parsed.json``
     - The result's filename follows the logical identifier.

**Local registry.** ``.spesa/registro.json`` stores the last number issued
and one entry per sequential ID. The entry records ``origin``, ``aliases``,
``shots``, any ``group`` and the supporting document. Identifiers and
aliases serve as keys, so purchases can share a date or total. A manually
entered purchase can have a filename such as ``manual_S000043.json``.
A legacy manual name still works as an alias.

The program reserves the number under an exclusive local lock before
creating the document. An interruption can leave a reserved number with
no copy. The number remains in use. The registry and JSON files are
written through temporary files in the destination directory. Creating
a copy refuses to overwrite a file created concurrently.

To add a photo, list the old and new photos in the manifest in the
correct order. Repeat reassembly and preparation. If only one of them
already has a sequential ID, the registry keeps that ID. If both have
their own IDs, the user must resolve the conflict. Updating the
manifest keeps both histories available. A new source leaves user
corrections intact.

``output_stem_from_input_path()`` strips the copy's prefix when naming
the parsed file. ``read_parsed()`` checks that the name matches the ID.
The registry resolves legacy identifiers before choosing a result
for export. Selections accept sequential IDs or aliases.

3. Independent stages and resuming work
----------------------------------------

**Decision.** Each stage accepts a single input, a selection or all
applicable inputs. It saves the result to disk and can stop. The
selection determines which documents to consider. The requested
operation determines whether to repeat work already done.

* **OCR.** Process one photo at a time. The direct command and the
  coordinated workflow retain the same source references.
* **Preparation.** Work one purchase at a time. A complete group
  produces one copy. Repeating preparation preserves existing copies.
* **Explicit parsing.** Process selected documents without photos or
  an external service. A Python rule change can warrant regenerating
  results from identical text. Retain the legacy single-JSON interface.
* **Automatic processing.** On the next run of ``processa_cartella``,
  check inputs from photos as well as manual inputs. Apply the update
  rule in section 4.

3.1 From the first photo to a correction
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For a single photo in a new or previously initialised archive, run both
stages and read the path printed by the second command.

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino scontrini_originali/foto.heic
   uv run python -m scripts.prepara_editabili trascrizioni/foto.json

If the document has multiple photos, declare the group first.
The following example uses ``receipt_groups/gruppo.json``.

.. code-block:: json

   {"receipt_id": "gruppo", "fragments": ["alto", "basso"]}

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino scontrini_originali/alto.jpg scontrini_originali/basso.jpg
   uv run python -m scripts.group_receipt_transcriptions receipt_groups/gruppo.json
   uv run python -m scripts.prepara_editabili trascrizioni_ricomposte/gruppo.json

Open the copy at the path printed by the preparation command. Correct
the strings in ``raw_lines`` and retain the quotation marks and commas
between lines. Save the file. The examples select one or two purchases
and work without the photos or an API key.

.. code-block:: bash

   uv run python -m scripts.parsa trascrizioni_editabili/ocr_S000042.json
   uv run python -m scripts.parsa trascrizioni_editabili/ocr_S000042.json trascrizioni_editabili/ocr_S000057.json

For an older JSON file, the legacy command
``uv run python -m scripts.parse_scontrino_raw percorso.json``
still accepts a single input. If the original transcription is
already associated with a sequential ID, the command prints the path
to the editable copy and reads that copy. For a group, use either
the reassembled document or the editable copy.

3.2 The entire archive or a selection
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For a legacy archive that needs migration, follow section 6 first. To
initialise editable copies from existing transcriptions, the last two
commands are enough if the groups have already been reassembled.

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino --tutti
   uv run python -m scripts.group_receipt_transcriptions --tutti
   uv run python -m scripts.prepara_editabili --tutti
   uv run python -m scripts.parsa --tutti

Each stage accepts multiple paths or ``--tutti``. These four commands
stop when started without a selection. An OCR request can incur a
charge for each new photo. The command reuses existing transcriptions.
With ``--ripeti-ocr``, it requests a new paid reading and saves the
previous version under ``.spesa/ocr/``. The editable copy stays intact.
Reassembly requires the fragments. Preparation preserves existing copies.
Explicit parsing recalculates the result even when the hash is unchanged.

The following commands coordinate the stages in one run.

.. code-block:: bash

   uv run python -m scripts.processa_scontrino scontrini_originali/foto.heic
   uv run python -m scripts.processa_cartella scontrini_originali/
   uv run python -m scripts.processa_cartella --tutti
   uv run python -m scripts.processa_cartella scontrini_originali/foto.heic --manuali trascrizioni_editabili/manual_S000043.json

A full directory run includes manual purchases. A photo-only selection
includes the relevant groups and leaves manual purchases alone.
``--manuali`` can select manual purchases on their own. In a legacy
archive without a registry, the coordinator continues to skip existing
parsed results until preparation has been run.

3.3 From manual entry to reports
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: bash

   uv run python -m scripts.registra_acquisto
   uv run python -m scripts.parsa trascrizioni_editabili/manual_S000043.json
   uv run python -m scripts.receipt_quality
   uv run python -m scripts.export_items_csv
   uv run python -m scripts.enrich_items --preserva-mapping
   uv run python -m scripts.analyze_spending --date-basis payment
   uv run python -m scripts.analyze_spending --date-basis competence

The four downstream commands retain their existing behaviour when called
without arguments and also accept ``--tutti``. Use ``--id`` with one or more
identifiers to limit the scope. By default, each stage reads its full
input. To use a partial CSV you just generated, pass the path printed
by the previous command with ``--input``. The selection subdirectory
name is derived from the identifiers.

.. code-block:: bash

   uv run python -m scripts.receipt_quality --id S000042
   uv run python -m scripts.export_items_csv --id S000042 S000043
   uv run python -m scripts.enrich_items --id S000042 S000043
   uv run python -m scripts.analyze_spending --id S000043 --date-basis competence --from-date 2026-03-01 --to-date 2026-03-31

Selections by ID write under ``selezioni/`` and indicate partial
coverage. Each item CSV has companion ``.quality.json`` and
``.receipts.csv`` files. Enrichment for a specific period adds the date
basis and date range to the filename. Both endpoints are inclusive.
``--preserva-mapping`` keeps unknown products from being added to
the catalogue.

4. When a result is current
----------------------------

The program reads and validates the editable document, creates a
canonical representation in memory and calculates a SHA-256 hash.
The result stores the provenance and hash of the input it actually
read. Indentation outside strings is ignored. The text and the
order of the lines matter.

.. list-table:: Behaviour during automatic processing
   :header-rows: 1
   :widths: 35 65

   * - Condition
     - Expected behaviour
   * - Invalid copy
     - Report the error and keep the copy. A previous result remains
       identifiable as outdated or unverifiable.
   * - Valid copy with no result
     - Process it and save the result with the hash.
   * - Legacy result without a hash
     - Reprocess it once to establish which input it came from.
   * - Hash differs
     - Reprocess without OCR. Update the hash only after success.
   * - Hash matches
     - Reuse the result during automatic processing.

``receipt_quality`` must identify the copy that was read and detect
a change or an invalid copy **before** reprocessing. If I correct two
documents today and reprocess just one tomorrow, the other still
needs to be flagged for an update.

Serialisation uses UTF-8, sorted keys, compact separators and literal
Unicode characters. It rejects non-finite values. List order and spaces
inside strings are significant. ``source_sha256`` detects changes to
the source since the copy was created. In the parsed result,
``editable_sha256`` identifies the copy that was read and
``editable_path`` tells you where to find it.

The hash in the parsed result covers the contents of the editable JSON.
The hash already present in ``items.quality.json`` covers the bytes of
the exported CSV. Both checks are limited to data integrity. They cannot
identify a parser version change or verify that the OCR read the photo
correctly.

5. Three decisions that affect the totals
------------------------------------------

5.1 Expanding a generic description
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A receipt says “VARIE 6,50” (miscellaneous). An itemised statement
documents two lines worth €2.00 and €4.50. Apply the correction to the
editable copy. Keep the link to the statement, its date and the
source of the descriptions. The purchase still totals €6.50.
Counting the statement as another purchase would double that amount.

5.2 Exporting a receipt-wide discount
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The parser recognises two items costing €4.00 and €6.00 and a €1.00
discount on the whole receipt. The export keeps the two amounts and
adds a row of −€1.00 with ``row_type=receipt_discount``. The net
amounts must add up to €9.00 in both the raw and enriched exports.
Exclude any old manual adjustment for the same discount when the
new rule takes effect.

The rule applies to confirmed receipt-wide discounts. A discount
already included in an item's net amount stays on that item alone.
Review discounts whose scope or associated item is uncertain.

5.3 Recording one payment across multiple months
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The interactive prompt asks for the payment date, seller and total.
For each item it asks for the description, amount and date for allocating
the expense to a period. It suggests today's date for payment and the
payment date for allocation. It accepts dates in ``gg/mm/aaaa``
(day/month/year) and amounts with a decimal comma. Quantity, unit
and notes are optional.

Before saving, it displays a summary, the sum of the items and the
difference from the amount paid. The user must be able to correct,
confirm or cancel the entry without leaving an incomplete document.

In the synthetic example, a payment of €15.00 on 3 April covers two
deliveries, one for €6.00 on 30 March and one for €9.00 on 3 April.

.. list-table::
   :header-rows: 1
   :widths: 40 20 20 20

   * - Date basis
     - March
     - April
     - Total
   * - Payment date (``payment``)
     - €0.00
     - €15.00
     - €15.00
   * - Expense allocation date (``competence``)
     - €6.00
     - €9.00
     - €15.00

Type ``s`` to confirm. If the total fails to reconcile, enter the item
number to correct that item, ``+`` to add an item or ``t`` to correct
the total. Use ``p`` to correct the payment date and seller while
keeping the item dates already entered. Type ``n`` at the summary
or ``:annulla`` during entry to cancel. Confirmation requires the
entry to reconcile.

Once saved, a manual JSON stores ``vendor``, ``payment_date``,
``total_amount`` and an ``items`` list. Each item contains ``line_index``,
``description_raw``, ``net_amount`` and ``competence_date``. Optional
fields are ``quantity``, ``unit`` and ``note``. Dates are stored in
ISO format. ``flatten_receipt()`` and ``normalize_automatic_items()``
preserve both dates through to the analysis detail.

6. Compatibility and migration
-------------------------------

Approved cases in ``data/manual_items.csv`` are migrated when editable
copies are introduced. The three cases in section 5 explain why the
document type must be chosen for each row.

* Keep a recoverable copy of the inputs and the legacy CSV. Exclude
  ``trascrizioni_editabili/`` from version control before populating it.
* Keep keys, provenance, notes, supporting documents, statuses,
  quantities, units, classifications, dates and amounts. Track deliberate
  corrections so any loss of information can be identified.
* Check that each purchase and discount is counted once in both
  export and enrichment. After comparing results, exclude migrated
  rows from every reader of the legacy CSV, including
  ``processa_cartella``, ``receipt_quality``, ``export_items_csv`` and
  ``enrich_items``.
* Preserve the exact mapping in ``data/product_mapping.csv`` and the
  observations in ``data/consumption_observations.csv``. Check the
  references in ``data/item_quantity_overrides.csv`` whenever an
  identifier changes or a line moves.
* If the product at an override's index differs from the expected one,
  flag the discrepancy before applying the quantity. ``line_index`` can
  change even when ``receipt_id`` stays the same.

6.1 Migrating a legacy archive
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``migra_editabili`` takes a private JSON plan. The initial run builds
a temporary archive and checks its results. Only ``--applica`` installs
the files, after verifying the backup. Run it while other processing
is stopped.

.. code-block:: bash

   uv run python -m scripts.migra_editabili --piano .spesa_migrazioni/piano.json
   uv run python -m scripts.migra_editabili --piano .spesa_migrazioni/piano.json --applica
   uv run python -m scripts.migra_editabili --ripristina .spesa_migrazioni/backup-ESEMPIO

Each archive has its own private plan, stored separately from the
distributed code. ``rows`` associates each legacy ``receipt_id:line_index``
key with a hash of the dictionary of strings read from the CSV.
``cases`` associates each identifier with the migration operation and
expected total. For a photo source it also specifies the hash of the
lines, the dates, any replacement lines, confirmed quantities and
the supporting document. The procedure checks these references
before installation. The registry keeps the hashes of the individual
rows that were transferred. A new row stays active. Review any
migrated row that has since been altered to avoid double counting.

The command prints the private backup directory. It contains the plan,
the hash manifest, previous files in ``prima/`` and any supporting
documents. Old parsed results move to ``.spesa/storico/``. Reapplying
the same plan leaves the results intact. Restoration compares the
hashes before changing any files and stops if it finds later changes.
New files removed during restoration stay in the backup. Regenerate
any additional reports produced since installation for the restored
archive.

7. Verifying the behaviour
---------------------------

The following checks ran in temporary directories using synthetic data
and simulated OCR. These integration checks ran outside the public
test suite, which stayed unchanged.

.. list-table::
   :header-rows: 1
   :widths: 43 57

   * - Operation
     - Required evidence
   * - Prepare three copies, correct two and repeat preparation.
     - The corrections, all three sequential IDs and the sources remain intact.
   * - Reprocess only the two corrected copies without access to the photos.
     - Two updated results, the third unchanged and zero OCR requests.
   * - Change only the indentation, then change a digit.
     - Only the second change invalidates the hash. The inventory
       detects it before the parser runs.
   * - Run the workflow twice on a legacy result without a hash.
     - The first run updates the result and the second reuses it.
   * - Add a photo of the same purchase and repeat preparation.
     - One ID, one copy, all edits preserved and every fragment counted
       only as part of its group.
   * - Make an already processed copy invalid.
     - A visible error, the copy preserved and the old result flagged
       as no longer current.
   * - Cancel a manual entry, then confirm a valid one.
     - One complete purchase, no partial files or missing photo warnings,
       with dates split as in section 5.3.
   * - Insert a line before an item with an override.
     - The mismatch is flagged before the override can affect a
       different product.
   * - Compare the three accounting cases before and after migration.
     - Expected totals of €6.50, €9.00 and €15.00 in the examples. Each
       amount is recorded once and allocated to the correct month.

8. Decision outcomes and limits
--------------------------------

* **Identity and selection.** Sequential IDs persist across restarts.
  The checks covered a second photo, a missing fragment, two conflicting
  identities and a partial export that preserved the full export.
* **Overrides.** Enrichment resolves aliases and checks the exact
  description and, when available, the net amount. An ambiguous or
  shifted match stops the operation. Manual details migrated to
  photo-derived copies are tied to the hash of the parsed row.
* **Remaining risks.** A copy that goes missing after verified processing
  requires recovery of the reviewed text. The registry alone is
  insufficient. A change to the source requires human review. The user
  remains responsible for confirming which photos belong together.
* **Verification.** The checks compared totals by product and period
  before and after migration, then verified a second run and file
  recovery on an isolated copy. The checks used simulated OCR. Exact
  comparison to the cent in the legacy parser, UUIDs and automatic
  duplicate detection remain outside the scope of this change.
