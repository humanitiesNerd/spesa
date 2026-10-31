# Spesa

[![Tests](https://github.com/humanitiesNerd/spesa/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/humanitiesNerd/spesa/actions/workflows/tests.yml)

> This README is an unfinished narrative rewrite. The earlier version is
> kept in [README_PREVIOUS.md](README_PREVIOUS.md). Implemented data contracts
> and design decisions are documented in [docs/architecture.md](docs/architecture.md).

## What's the point

The images here are screenshot from my bank app, Revolut

It's quite used in some parts of the world

These 2 images refer to the period between June 15th and July 14th

In the second one the "Spesa" slice is selected, "Spesa" is "groceries" in Italian


<img src="docs/images/bank_1.jpg" width="300" alt="Bank 1">

<img src="docs/images/bank_2.jpg" width="300" alt="Bank 2">


These 2 are the same but they refer to a period of a week.

Again in the second one, the "Spesa" slice is selected


<img src="docs/images/bank_3.jpg" width="300" alt="Bank 3">

<img src="docs/images/bank_4.jpg" width="300" alt="Bank 4">


The thing is I don't know how those Spesa slices are composed

How much did I spend for mozzarella cheese ?

How much did I spend for Greek yogurt ?

How much did I spend for soy milk ?

How much did I spend for ham ?

How much did I spend for lettuce ?

How much did I spend for fresh tomatoes ?

More generally:

* How much do particular dietary choices cost?
* Can I adjust my dietary habits in order to spend a bit less ?
* Which products consume the largest share of my grocery budget?
* Could I buy the same item more cheaply at another shop?
* How often do I buy a product, and how does its price change?


Ideally the Spesa slices should be broken down in a different pie chart

That could give me some hints about the above questions

Revolut knows the total amount of the transactions in supermarkets and smaller shops

But it doesn't know the breakdown

The information about the breakdown is contained in the receipts

<img src="docs/images/20260607_154438_prep.jpeg" width="600" alt="receipt">


So the aim of this project is to extract the information contained in the printed receipts and store it in a structured form

Then, such base of structured information could be used for analisys


## How to use it (roughly)

You take pictures of your receipts with your phone

You move them in a folder

You synchronize such folder with a pc

You periodically run the project on such folder so that the database grows gradually

At the same time you can run some analisys

## Ugh ! Show me something already !

### Setup

* Python 3.12+
* [uv](https://docs.astral.sh/uv/)
* an OpenAI API key for OCR transcription
* Ubuntu or WSL recommended

Install the dependencies:

```bash
uv sync
```

Create a `.env` file:

```text
OPENAI_API_KEY=...
```

### first step

Process one receipt:

```bash
uv run python -m scripts.processa_scontrino scontrini_originali/RECEIPT.heic
```

The command produces:

```text
trascrizioni/RECEIPT.json
parsed_receipts/RECEIPT.parsed.json
```

Run the public test suite:

```bash
uv run pytest -v
```

The tests do not require an API key, real receipt images or an OCR request.

> Some directory names are still in Italian because the project began as a personal tool.

### second step

Now turn the parsed receipt into something you can inspect.

First export one CSV row for each purchased item:

```bash
uv run python -m scripts.export_items_csv
```

This creates:

```text
exports/items.csv
```

Then enrich those rows with product names, categories and practical functions:

```bash
uv run python -m scripts.enrich_items
```

The enriched dataset is written to:

```text
exports/items_enriched.csv
```

But `enrich_items` does not only write a file. It also prints a first useful
view of the data directly in the terminal, including:

* the number of transactions and item rows;
* the total amount represented by those rows;
* spending by normalized product;
* spending by category;
* spending by practical function.

This is already a meaningful result. It lets you inspect what you bought and
check whether the classification makes sense before producing any chart.

`analyze_spending` is the next, separate layer. It does not classify the
products again: it reads `exports/items_enriched.csv` and turns that dataset
into persistent, period-aware reports and charts.

Run it with:

```bash
uv run python -m scripts.analyze_spending
```

You will find the results under:

```text
exports/analyses/competence_all/
```

The directory contains CSV reports, a daily spending chart, bar charts by
category and function, and a short textual summary with the total, daily
average and 30-day projection.

With only one receipt, the summaries printed by `enrich_items` can already be
interesting, while a daily trend will naturally be rather limited. The two
commands answer related but different questions:

* `enrich_items`: what is in the dataset, and has it been classified correctly?
* `analyze_spending`: how is that enriched dataset distributed over time, and
  how can it be saved as reusable reports and charts?

### third step

The first summaries printed by `enrich_items` will probably look untidy. Any
charts generated from them will reflect the same disorder. Receipt descriptions
are abbreviated and inconsistent, and Spesa does not silently guess what every
product means.

The classification is controlled by:

```text
data/product_mapping.csv
```

When `enrich_items` encounters a description it does not know, it adds an
incomplete row to this file. Open the CSV and complete the fields you know.

The most important columns are:

| Column               | Meaning                                                                      |
| -------------------- | ---------------------------------------------------------------------------- |
| `pattern`            | The exact description found on the receipt. Leave it unchanged.              |
| `description_norm`   | A stable, readable name for the product.                                     |
| `category`           | A broader product category, such as dairy, vegetables or meat.               |
| `function`           | The role the product has for you, such as breakfast or ready-to-eat protein. |
| `reference_quantity` | The amount represented by the product, when known.                           |
| `reference_unit`     | The unit used by that quantity, for example `g`, `kg`, `ml` or `l`.          |

Matching is exact and deliberate: Spesa will not classify a different product
merely because its receipt description looks similar.

After editing `data/product_mapping.csv`, run enrichment again:

```bash
uv run python -m scripts.enrich_items
```

You do not need to repeat OCR, parsing or CSV export when only the mapping has
changed. The new terminal summary lets you check the corrected classification
immediately. To refresh the saved reports and charts as well, run:

```bash
uv run python -m scripts.analyze_spending
```

Classification is therefore human in the loop, but not hidden manual work: the
original receipt description remains in the dataset beside the normalized
values.

### fourth step

Processing one named image is useful for a first test or for debugging a
particular receipt. In normal use, however, you will periodically add several
new photographs to `scontrini_originali/`.

Process the whole folder with:

```bash
uv run python -m scripts.processa_cartella scontrini_originali/
```

Unlike `processa_scontrino`, the folder command acts as a small batch
orchestrator. It:

* scans the folder for supported image formats;
* skips receipts that already have a parsed output;
* processes the new receipts one by one;
* reuses existing fragment transcriptions;
* handles receipts split across several photographs when their relationship is
  declared in `receipt_groups/`;
* records failures and prints a summary instead of losing the result of every
  other receipt.

The command creates the same kinds of transcription and parsed JSON produced by
the single-receipt command. It does not automatically rebuild the consolidated
CSV files.

After processing a folder, refresh the dataset in this order:

```bash
uv run python -m scripts.export_items_csv
uv run python -m scripts.enrich_items
```

The first command rebuilds `exports/items.csv` from all parsed receipts. The
second rebuilds the enriched dataset and may add newly encountered product
descriptions to `data/product_mapping.csv` for you to classify.

To regenerate the reports and charts from the updated dataset, run:

```bash
uv run python -m scripts.analyze_spending
```


## How it works

```text
receipt photo

    ↓  --> OCR transcription

ordered raw text lines

    ↓  --> deterministic Python parser

structured data (products, quantities, prices and discounts)

    ↓  --> check against the printed receipt total

normalization and analysis
```

OpenAI is currently used only for visual transcription. The model returns ordered text lines; it does not decide which lines represent products, quantities or discounts.

Everything after transcription is handled by local deterministic code. The parser reconstructs the receipt and checks whether item amounts and discounts reconcile with the final printed total.

There is no alternative OCR backend yet. The raw-line JSON format provides a clear boundary where another OCR implementation could be added later.

The complete flow of commands and files is:

```text
scontrini_originali/RECEIPT.heic
or scontrini_originali/ + receipt_groups/*.json


    |
    |
    |  -----------> uv run python -m scripts.processa_scontrino <image>
    |            or uv run python -m scripts.processa_cartella <directory>
    |
    ↓


trascrizioni/*.json
trascrizioni_ricomposte/*.json       (only for multi-photo receipts)
parsed_receipts/*.parsed.json




    ↓  --> uv run python -m scripts.export_items_csv
       also reads receipt_groups/*.json to exclude grouped fragments




exports/items.csv




    ↓  --> uv run python -m scripts.enrich_items
       also reads data/product_mapping.csv
                  data/manual_items.csv              (optional)
                  data/item_quantity_overrides.csv   (optional)
       may add unknown products to data/product_mapping.csv




exports/items_enriched.csv
terminal summaries by product, category and function




    ↓  --> uv run python -m scripts.analyze_spending




exports/analyses/<period>/
CSV reports, PNG charts and summary.txt
```



Transcriptions remain inspectable OCR artifacts. 

This separation is intentional. An earlier version asked the model to both read and interpret each receipt. Its output was often plausible, but harder to reproduce, test and debug. Keeping OCR and parsing separate preserves inspectable intermediate files and makes parser behavior testable with fixtures.


