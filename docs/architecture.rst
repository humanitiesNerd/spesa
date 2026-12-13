Spesa · From receipts to spending habits
=========================================

**How much do I spend on breakfast?** My bank statement tells me how much
I paid at the supermarket. To answer that question, I also need to know
what I bought, how much I bought and what I use it for. A single carton
of soy drink and two cartons on special offer might both cost €1.98.
They have the same effect on today's budget. The difference matters when
I want to know whether the price has gone up.

Spesa builds that level of detail from photographs of Italian receipts
and information supplied by the shopper. Each aggregate figure can be
traced back to the lines that support it.

**The AI transcribes what it sees. The code interprets the lines. The
shopper adds what they know about the purchase.** Keeping these
contributions separate makes it possible to correct any one of them
while preserving the others.

**Status as of 13 December 2026.** The twelve sections describe the local
workflow with editable copies, implemented on top of
`revision 7b79669b <https://github.com/humanitiesNerd/spesa/tree/7b79669b97aecef88c877e7cc07774e0b5bbe105>`_.
The appendix covers commands, update rules and integration checks.
See `Editable transcriptions <editable_transcriptions.rst>`_.

For an introduction, read the purpose, the `layer map <layers_>`_ and the
`soy drink example <example_>`_. When changing the software, start with
the `symptom <troubleshooting_>`_ and find the corresponding
`check <checks_>`_.

.. contents:: Contents
   :depth: 1
   :local:

1. Purpose and goals
---------------------

Spesa starts with a personal question. “Which eating habit is costing me
more than I realise?” Answering it takes three levels of detail.

* **Purchase.** Where and when did I pay? Does the total reconcile?
* **Item.** How many units did I buy, at what price and with what discounts?
* **Use.** How much do I spend on products I use for the same purpose,
  even when they have different names or come from different shops?

Report readers should be able to see which documents contributed to a
result. Anyone correcting an error should be able to find the first
stage at which it appears. Anyone changing the software, whether a
person or an agent, should be able to reproduce that stage with
a synthetic example.

The priorities are traceable figures, visible gaps and the ability
to reprocess data without paying for another OCR run. Coverage extends
to receipt formats that have been observed and verified.

2. Constraints
---------------

* The system runs from the terminal with Python 3.12 or later. It uses
  ``uv`` to manage the environment and ``pytest`` for testing.
* Printed text can be ambiguous or incomplete. The date of the photo
  and the date of the sale describe different events.
* A photo can show part of a receipt. A purchase can also have supporting
  documents or be entered manually.
* The public tests must run without private photos, credentials, access
  to the OCR service or purchase history.

3. Context and scope
---------------------

.. list-table::
   :header-rows: 1
   :widths: 23 38 39

   * - Participant
     - What they provide to Spesa
     - What they receive
   * - Person recording purchases
     - Photos, fragment order, classifications, adjustments and manual purchases.
     - Text they can inspect, items, warnings and documents to review.
   * - OpenAI OCR service
     - Lines of text in reading order.
     - A JPEG copy of the photo and transcription instructions.
   * - Person analysing spending
     - A date range, a date basis and, optionally, a use to analyse.
     - Totals, charts, CSV details and information about source coverage.

The bank statement motivates the problem. The workflow here runs without
a connection to the bank. The shopper also decides what a product is used
for, such as breakfast. The receipt alone cannot establish that use.

4. Solution strategy
---------------------

Asking the model to both read and interpret the receipt makes it hard
to tell whether it misread a quantity, omitted it or assigned it to the
wrong product. Spesa first saves the lines as they appear on the receipt.
Python rules then associate quantities, prices and discounts. An explicit
mapping translates abbreviations into terms that are useful to the shopper.

The system is a **file-based pipeline**. The layers describe logical
responsibilities. A command can span several layers, and a check can
read more than one result. Each saved result gives you a place to resume
an investigation. Reproducing downstream results requires the same
inputs, rule versions, corrections and filters.

.. _layers:

5. Building block view
-----------------------

Paths are relative to the project root. Module names are relative to
``scripts/``. The first two columns trace a purchase through the pipeline.
The third identifies the code responsible.

.. list-table::
   :header-rows: 1
   :widths: 25 41 34

   * - Responsibility
     - Input and saved result
     - Modules
   * - 1 · Read the photo
     - From ``scontrini_originali/`` to one JSON per photo in
       ``trascrizioni/``. The ``raw_lines`` field preserves the order.
     - ``ocr_scontrino`` and ``processa_scontrino``
   * - 2 · Reassemble the document
     - For a group, the manifest in ``receipt_groups/`` orders the
       fragments. A single JSON goes to ``trascrizioni_ricomposte/``.
       A receipt with one photo skips this stage.
     - ``receipt_groups`` and ``group_receipt_transcriptions``
   * - 3 · Prepare and review
     - One file per purchase in ``trascrizioni_editabili/``. The registry
       preserves its identity even when the text changes.
     - ``identita``, ``editabili``, ``prepara_editabili`` and
       ``registra_acquisto``
   * - 4 · Interpret and validate
     - From the copy to ``parsed_receipts/<id>.parsed.json``, with items,
       discounts, totals, unresolved lines, warnings and the copy's hash.
     - ``parsa``, ``editabili``, ``parse_scontrino_raw`` and
       ``receipt_grammars/``
   * - 5 · Export items
     - In ``exports/items.csv``, one row per item and one per confirmed
       receipt-wide discount. The inventory includes documents with no items.
     - ``export_items_csv`` and ``receipt_quality``
   * - 6 · Enrich
     - From the item CSV and tables in ``data/`` to
       ``exports/items_enriched.csv``, with classifications, reference
       quantities, provenance and dates.
     - ``enrich_items``
   * - 7 · Analyse
     - From the enriched CSV to period reports in ``exports/analyses/``.
       Price comparisons also use the reference quantities.
     - ``analyze_spending`` and ``find_price_comparisons``

**Coordination.** ``processa_scontrino`` connects OCR and parsing for a
single photo. ``processa_cartella`` distinguishes groups from individual
photos, coordinates the stages through parsing and builds the inventory.
Export, enrichment and analysis have separate commands.
``analyze_items`` can also inspect the raw CSV before corrections.

**Quality.** ``receipt_quality`` checks photos, transcriptions, manifests,
saved results and approved manual rows. This lets it flag a receipt that
is missing entirely from the item table. The check spans the pipeline
and runs even when the coordinator skips a document.

**Resuming work.** You can pause after preparation to review the text.
You can close the terminal and correct a copy days later. The ``parsa``
command reads only the selected copies. Automatic processing reuses
current results. For legacy archives, ``parse_scontrino_raw`` can still
interpret a JSON file directly.

6. Runtime view
----------------

.. _example:

6.1 Two cartons or one?
~~~~~~~~~~~~~~~~~~~~~~~~

This synthetic transcription shows why checking the total alone can
miss an error. The JSON is valid input for ``parse_transcription()``.

.. code-block:: json

   {
     "receipt_id": "ESEMPIO",
     "raw_lines": [
       "NEGOZIO ESEMPIO",
       "DESCRIZIONE IVA EURO",
       "2 x 0,99 EUR",
       "BEV SOIA 22% 1,98",
       "PANE 4% 1,45",
       "TOTALE COMPLESSIVO 3,43",
       "03/04/2026 10:15"
     ]
   }

The parser associates the quantity line with the drink. The first
item retains both lines in ``raw_lines`` and has zero-based index 2.
The bread has index 4. The document has two line items and three units.

.. list-table:: Parser results for two versions of the same text
   :header-rows: 1
   :widths: 35 15 20 15 15

   * - Available text
     - Drink quantity
     - Unit price
     - Calculated total
     - Reconciled
   * - All lines
     - 2
     - €0.99
     - €3.43
     - Yes
   * - Missing ``2 x 0,99 EUR``
     - 1
     - Unknown
     - €3.43
     - Yes

In both cases the parser reports ``punto_vendita_non_identificato``.
In the second case the text contains no evidence of the second carton.
A quantity warning alone cannot recover the missing text.

If the catalogue entry for ``BEV SOIA`` specifies a 1,000 ml carton,
price comparison divides €1.98 by two litres in the first case and one
litre in the second. **Daily spending stays the same and the price per
litre doubles.** Compare the photo with the text to resolve the discrepancy.

6.2 Two photos of the same receipt
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

1. The user lists the fragments and their order in the manifest.
   The registry rejects any fragment assigned to two groups.
2. The coordinator reuses available fragment transcriptions and requests
   OCR for missing ones. A missing photo in a group being processed or
   an OCR failure prevents creation of a new partial result.
3. The reassembly step looks for structural overlap, saves a single
   sequence of lines and records the sources and steps in ``grouping``.
   It can reject a merge when the match is uncertain.
4. Preparation associates one sequential ID with the group and creates
   the copy only if it is missing. A new reassembly can differ from the
   reviewed text. The quality check flags the difference and preserves both.
5. The parser produces one document. The export skips any legacy
   results for non-canonical fragments and leaves those files intact.

6.3 A purchase entered manually
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``registra_acquisto`` command collects the details. There is one
payment, and each item has its own date for allocating the expense to a
period. On confirmation, the program saves a ``manual_`` document that
can be edited directly. Validation checks that the amounts reconcile,
including after direct edits.

For compatibility, ``data/manual_items.csv`` can add a purchase, adjust an
amount or replace the lines of a receipt. Only active rows with
``status=ok`` contribute. The registry stores the key and hash of each row
already transferred. Enrichment checks the keys and the expected total
when supplied. For a replacement, it removes the automatically generated
rows identified by ``replaces_receipt_id`` and inserts the manual details.
Once the replacement reconciles, the supporting evidence can be classified
as ``documento_supporto`` and excluded from spending.

Adding an adjustment alone leaves a parser error unresolved. The
inventory retains the original problem even when the reconstruction has
been verified. Revoking approval brings the case back up for review.

6.4 How much did breakfast cost?
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Return to the example in section 6.1. Suppose the shopper assigns
``BEV SOIA`` to breakfast (“colazione”) and ``PANE`` to dinner (“cena”)
in the catalogue. Enrichment adds ``function`` to both rows.
``spesa_per_funzione.csv`` allocates €1.98 to breakfast and €1.45 to
dinner. With no other purchases, the total for the day is still €3.43.

To classify the bread as breakfast too, change the catalogue, regenerate
the enriched CSV and repeat the analysis. The text, items and prices
remain valid. The €3.43 answer now reflects an explicit decision about
what the spending was for. It describes purchases allocated to breakfast.
Actual consumption is outside that measure.

7. Deployment view
-------------------

**Local computer.** The Python modules share the filesystem. JSON and
CSV files persist between runs. The system runs without an application
server or database. Pillow and pillow-heif prepare the images. pandas
processes the tables and Matplotlib draws the charts.

**External service.** The OCR stage applies the EXIF orientation, creates
a temporary JPEG copy and sends it to the configured service. The original
photo stays on the computer. An existing transcription is enough to run
the parser again without contacting the service.

**Local archive.** The registry and supporting sources live under
``.spesa/``. Restoration uses the copy in ``.spesa_migrazioni/``. Keep
these directories together with the editable copies. The photos alone
are insufficient to reconstruct the registry and editable copies faithfully.

**Publication boundary.** Photos, real receipt text, manifests, results,
credentials, observations and local adjustments stay private. The
``data/product_mapping.csv`` catalogue is versioned, and enrichment can
modify it. Review its diff before sharing changes. Use synthetic or
anonymised examples in documentation and tests.

8. Cross-cutting concepts and contracts
---------------------------------------

Identity and provenance
~~~~~~~~~~~~~~~~~~~~~~~~

* The photo is identified by its filename stem. The manifest identifies
  the group and specifies the sources. ``.spesa/registro.json`` associates
  these references and legacy identifiers with a sequential
  ``receipt_id``, such as ``S000042``. The prefixes ``ocr_`` and ``manual_``
  appear only on editable files. The inventory lists aliases and the role
  of the document.
* ``line_index`` identifies a position in the text. Together with
  ``receipt_id``, it links an item to its corrections. Inserting a line
  can shift subsequent indices. The pair identifies an item in the
  processed version. Its identity at that position can change after an edit.
* The direct OCR command and the coordinator both use
  ``trascrivi_scontrino()``. They retain the identifier and
  ``source_images``. Merge details stay in the reassembled JSON
  and the initial copy.
* In the parsed result, ``editable_path`` and ``editable_sha256`` link the
  result to the copy that was read. The quality check can detect a change
  without running the parser or accessing the OCR service.

Money, quantities and dates
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The parser adds the gross item amounts and the signed discounts. It
compares the rounded result with ``totals.total_amount``.
``validation.match_total`` records the outcome. A discount allocated
to an item is already included in its ``net_amount``. Adding it again
would deduct it twice. A receipt-wide discount stays in ``discounts``
with ``scope=receipt``. If it is negative and unallocated to an item,
it generates a ``row_type=receipt_discount`` row with its own index and
amount. Unallocated discounts without that scope remain subject to review.

``quantity`` counts units or expresses the transcribed quantity. A
catalogue reference quantity can specify the millilitres per carton,
for example. Price comparisons use both quantities. An approved item
override takes precedence over the catalogue's reference quantity and unit.

``payment_date`` answers “When did I pay?” ``competence_date`` answers
“Which period should this item count towards?” For ordinary automatically
generated rows, both come from the receipt date. The analysis uses the
expense allocation date by default and sums ``net_amount``. It includes both
ends of the date range and excludes rows without a value for the selected date.
A filtered enrichment run writes a separate CSV. Later analysis can
only use the rows retained in that CSV.

Quality and coverage
~~~~~~~~~~~~~~~~~~~~~

An item warning, the status of the whole document and its inclusion in a
report answer different questions. A receipt whose total fails to
reconcile can have status ``da_rivedere`` and still contribute to spending.

.. list-table::
   :header-rows: 1
   :widths: 37 63

   * - File under ``exports/``
     - Question it answers
   * - ``receipt_status.csv`` at the root of ``exports/``
     - Which documents are present in local sources now?
       ``receipt_quality`` refreshes this inventory without rerunning the parser.
   * - ``items.receipts.csv``
     - Which documents were present at export time, including those
       with no items?
   * - ``items.quality.json``
     - Which CSV does the inventory describe? It contains a SHA-256 hash
       of the CSV bytes, the documents, coverage and filter history.
   * - ``items_enriched.receipts.csv`` and ``items_enriched.quality.json``
     - How did coverage and selection change during enrichment? CSVs
       for specific periods also have their own associated files.
   * - ``receipt_status.csv`` and ``data_quality.txt`` in the analysis directory
     - Which documents contributed to the report, and which rows did it
       exclude, even when the selected period is empty?

If the CSV and its hash differ, the reader stops. Selecting by identifier
writes results to a subdirectory of ``selezioni/`` and marks coverage
as partial. The date filter records exclusions. The ``dettaglio.csv`` report
also includes dates, notes and provenance per row. ``spesa_per_prodotto.csv``
aggregates by normalised description.

A legacy CSV without the companion JSON remains readable with unverified
coverage. “Complete” refers to the local sources inventoried at export
time. It leaves open whether every real purchase was recorded.

9. Architecture decisions
---------------------------

**D1 · Limit AI to reading the receipt.** A plausible response can
associate a price with the wrong product. Saving the text and applying
explicit rules makes the decision reproducible. The cost is maintaining
the grammars when a new format appears.

**D2 · Declare groups explicitly.** Two consecutive photos can represent
two separate purchases. An explicit manifest identifies the fragments
and fixes their order. The user must fill it in and can then verify the
merge and trace it back to the original photos.

**D3 · Separate interpretation and classification.** The parser
derives ``description_raw`` and quantity from the document. Enrichment
matches ``description_raw`` to ``pattern`` by exact equality. Similar
products stay separate until someone decides how to classify them. New
descriptions can generate incomplete catalogue entries. A label copied
from the description when a mapping is missing still needs classification.

**D4 · Keep an inventory independent of items.** A table with one row per
product loses receipts with zero products. The inventory and consistency
checks add files to maintain and make it possible to explain missing rows.

**D5 · Give corrections a precise scope.** A catalogue rule applies
to all rows with the same description. If a special pack size applies
to just one item, use an approved item override. The cost is checking
that the link to the row stays correct each time it is parsed.

**D6 · Keep captured and reviewed text separate.** The hash identifies
changes to the document. The sequential ID preserves the link to the
purchase. When a source changes, the user decides whether to incorporate
the differences. This requires keeping a local registry and a second
copy of the text.

.. _checks:

10. Quality requirements and tests
-----------------------------------

The table shows where to find tests for the current behaviour. File
names are relative to ``tests/``.

.. list-table::
   :header-rows: 1
   :widths: 26 40 34

   * - Event
     - Observable result
     - Reference tests
   * - An existing JSON is reprocessed.
     - Items can be reconstructed and metadata preserved without OCR.
     - ``test_processa_scontrino.py`` and ``test_parse_scontrino_raw.py``
   * - A group photo is missing or OCR fails.
     - The group fails without producing a new partial document.
     - ``test_processa_cartella.py``
   * - A legacy result for a fragment is still present.
     - The export avoids counting the same spending twice.
     - ``test_export_items_csv.py``
   * - A VAT code has no reliable legend.
     - The code remains visible, the rate remains undetermined and a
       warning appears.
     - ``test_parse_scontrino_raw_vat_codes.py``
   * - A CSV is modified after export.
     - The reader rejects the quality report that no longer matches it.
     - ``test_receipt_quality.py``
   * - A document is empty or missing a date.
     - The inventory keeps a record and the report explains the omission.
     - ``test_receipt_quality.py``

The existing public suite is unchanged. The separate checks in section 7
of the appendix cover selection, resuming work, conflicts, manual entry
and migration with simulated OCR. These checks require an isolated archive.
See `Editable transcriptions <editable_transcriptions.rst>`_.

.. _troubleshooting:

11. Risks, technical debt and troubleshooting
----------------------------------------------

**Outdated results.** Check the current inventory, then the export date.
If a copy is invalid or has changed, the previous result remains
available and is flagged for review. A matching hash cannot detect
code changes. After updating a grammar, run ``parsa`` explicitly and
refresh the downstream stages.

**Adjustments.** Moving a line can invalidate an approved quantity
override. Check the description and amount before updating the reference.
If an old adjustment for the same receipt-wide discount is still active,
review it before adding up the rows.

**Cents.** The parser compares the absolute difference with ``0.01``
using floating-point numbers. A one-cent difference can evaluate to just
below the threshold. Exact comparison to the cent is a separate task
from introducing editable copies.

.. list-table:: Where to look for the first incorrect value
   :header-rows: 1
   :widths: 33 67

   * - Symptom
     - What to check
   * - The product appears twice.
     - Check the manifest, overlap, excluded fragments and possible
       manual replacements before changing the report.
   * - The quantity is wrong.
     - Compare the photo, the individual transcription, any reassembly
       and ``items[].raw_lines``. If the text is correct, inspect the grammar.
   * - The price per litre is wrong.
     - Check the number of units, net amount, catalogue pack size and
       ``data/item_quantity_overrides.csv`` for the document and line pair.
   * - The product ends up in the wrong category.
     - Check the exact match in ``data/product_mapping.csv`` and the
       resulting value in the enriched CSV.
   * - Spending for a month looks too low.
     - Check ``data_quality.txt``, the inventory and the date basis
       used for both enrichment and analysis. Then trace the issue
       back to the document.

12. Glossary
-------------

Photo
   A source photograph. It may show just part of the document.
Logical receipt
   The unit that represents a purchase across one or more sources.
Transcription
   An ordered sequence of transcribed lines from one photo or
   reassembled from several.
Parsed result
   JSON produced by parsing, with items, totals and diagnostics.
Reconciliation
   Checking the calculated amount against the declared amount.
Use
   The shopper's intended use of a product. For example, breakfast can
   include products from different categories.
Coverage
   The relationship between the documents in the inventory, the available
   items and the rows actually included in a particular analysis.

----

**Maintenance.** When a boundary changes, update the map, the scenario
and its corresponding test together. Keep the operating guide aligned
with verified behaviour. If the code and text diverge, identify the
revision you observed and reproduce the case using synthetic data.
See `Editable transcriptions <editable_transcriptions.rst>`_.

**Method.** The twelve-section structure was adapted into Italian from
arc42 by Gernot Starke and Peter Hruschka. The template is distributed
under CC BY-SA 4.0. The technical content and examples apply to Spesa.
See `arc42 <https://arc42.org/overview/>`_ and
`CC BY-SA 4.0 <https://creativecommons.org/licenses/by-sa/4.0/>`_.
