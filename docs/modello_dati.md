# Modello dati del progetto "spesa"

Questa pagina riassume i formati implementati. Per i contratti completi e le
responsabilità dei moduli leggere [architecture.md](architecture.md).

## Obiettivo

Il progetto trasforma fotografie di scontrini in dati strutturati
analizzabili con Python/pandas.

Pipeline generale:

```mermaid
flowchart TD
    A[Foto scontrino<br/>HEIC/JPG] --> B[ocr_scontrino.py]

    B --> C[RawReceiptJson<br/>trascrizioni/*.json]

    C --> M[Eventuale ricomposizione da manifest]
    M --> D[parse_scontrino_raw.py]

    D --> E[ParsedReceiptJson<br/>parsed_receipts/*.parsed.json]

    E --> F[export_items_csv.py]

    F --> G[ItemsCsv<br/>exports/items.csv]

    G --> I[enrich_items.py<br/>mapping e correzioni]
    I --> J[ItemsEnrichedCsv<br/>exports/items_enriched.csv]
    J --> H[analyze_spending.py<br/>report e grafici]
```

---

# Livelli del pipeline

## 1. Immagini originali

Directory:

```text
scontrini_originali/
```

Formato:

```text
HEIC / JPG / PNG
```

Rappresentano le fotografie originali degli scontrini.

Uno stesso scontrino può richiedere più immagini.

---

## 2. RawReceiptJson

Prodotto da:

```text
scripts/ocr_scontrino.py
```

Directory:

```text
trascrizioni/
```

Esempio:

```json
{
  "raw_lines": [
    "Conad Gotham",
    "Gotham II S.R.L.",
    "DOCUMENTO COMMERCIALE",
    "MANGO S&I GR.380 EST 4% 4,78",
    "2 x 2,39 EUR",
    "TOTALE COMPLESSIVO 10,17"
  ]
}
```

Scopo:

- OCR puro
- nessuna interpretazione semantica
- preservare il testo grezzo
- massima osservabilità/debuggabilità

Questo livello NON deve:

- classificare prodotti
- associare sconti
- interpretare categorie
- validare totali

---

## 3. ParsedReceiptJson

Prodotto da:

```text
scripts/parse_scontrino_raw.py
```

Directory:

```text
parsed_receipts/
```

Rappresenta uno scontrino semanticamente parsato.

Schema concettuale:

```mermaid
classDiagram
    class ParsedReceiptJson {
        receipt_id: str
        source_images: list[SourceImage]
        store: Store
        datetime: ReceiptDateTime
        document: Document
        payment: Payment | null
        items: list[Item]
        discounts: list[Discount]
        totals: Totals
        validation: Validation
        warnings: list[str]
        unparsed_lines: list[str]
    }

    class SourceImage {
        filename: str
        timestamp: str | null
    }

    class Store {
        brand: str | null
        name: str | null
        address: str | null
        vat_number: str | null
    }

    class Item {
        line_index: int
        description_raw: str
        description_norm: str | null
        category: str | null
        quantity: float
        unit: str
        unit_price: float | null
        gross_amount: float
        discount_amount: float
        net_amount: float
        vat_rate: int
        raw_lines: list[str]
        warnings: list[str]
    }

    class Discount {
        line_index: int
        description_raw: str
        vat_rate: int
        amount: float
        applied_to_line_index: int | null
        scope: str | null
        raw_lines: list[str]
    }

    class Totals {
        total_amount: float | null
        vat_amount: float | null
        gross_items_total: float
        discounts_total: float
        calculated_total: float
    }

    class Validation {
        match_total: bool
    }

    ParsedReceiptJson --> SourceImage
    ParsedReceiptJson --> Store
    ParsedReceiptJson --> Item
    ParsedReceiptJson --> Discount
    ParsedReceiptJson --> Totals
    ParsedReceiptJson --> Validation
```

---

# Concetti importanti

## source_images

Uno scontrino può essere composto da più immagini.

Per questo:

```text
immagine != scontrino
```

Esempio:

```json
"source_images": [
  {
    "filename": "20260527_194533.heic",
    "timestamp": "2026-05-27T19:45:33"
  },
  {
    "filename": "20260527_194601.heic",
    "timestamp": "2026-05-27T19:46:01"
  }
]
```

I manifest in `receipt_groups/*.json` dichiarano quali fotografie compongono
uno stesso scontrino e il loro ordine. Il raggruppamento non viene dedotto
dalla vicinanza temporale dei file.

Ogni gruppo produce una trascrizione in `trascrizioni_ricomposte/` e un solo
JSON canonico in `parsed_receipts/`, identificato da `receipt_id`. Per canonico
si intende l'output dello scontrino completo, al quale fanno riferimento i
frammenti. Gli eventuali parsed storici degli altri frammenti sono esclusi
dall'export per evitare doppioni.

---

## items

Rappresentano articoli acquistati.

Gli importi di ciascun articolo sono:

```text
gross_amount       importo prima dello sconto
discount_amount    sconto allocato all'articolo, con segno negativo
net_amount         gross_amount + discount_amount
```

`line_index` conserva il riferimento alle righe della trascrizione. La coppia
`receipt_id` e `line_index` identifica una riga anche nei CSV e negli override.

---

## discounts

Gli sconti compatibili vengono allocati all'ultimo articolo secondo le regole
del parser, inclusa la compatibilità IVA. Il collegamento è registrato in
`applied_to_line_index`; l'importo modifica `discount_amount` e `net_amount`.

Gli sconti complessivi restano riferiti allo scontrino (`scope=receipt`). Gli
sconti che il parser non può associare con sicurezza restano espliciti e
producono un avviso.

La validazione confronta:

```text
sum(gross_amount) + sum(discount.amount) == totals.total_amount
```

secondo la tolleranza implementata dal parser. `validation.match_total=false`
può indicare un totale mancante o una mancata riconciliazione; gli avvisi
specificano il caso. Un totale verificato non dimostra che ogni descrizione
OCR sia corretta.

---

## Intestazioni e totale

Il parser riconosce anche `DESCRIZIONE IVA EURO`, con variazioni di maiuscole
e spazi. La dicitura `TOTALE COMPLESSIVO` accetta maiuscole e minuscole; il
formato degli importi resta quello con virgola decimale.

## warnings

I warning sono fondamentali.

Il parser deve preferire:

```text
warning strutturato
```

piuttosto che:

```text
fallimento totale
```

Esempi:

```text
punto_vendita_non_identificato
totale_non_validato
totale_mancante
sconti_non_ancora_allocati_agli_articoli
```

---

# 4. ItemsCsv

Prodotto da:

```text
scripts/export_items_csv.py
```

Directory:

```text
exports/
```

Formato:

```text
una riga = un articolo acquistato
```

Schema previsto:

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
```

---

# 5. CSV arricchito e correzioni

`scripts/enrich_items.py` legge `exports/items.csv` e applica:

- `data/product_mapping.csv`, con corrispondenza esatta su `description_raw`;
- `data/item_quantity_overrides.csv`, per correzioni specifiche approvate;
- `data/manual_items.csv`, per righe manuali approvate e sostituzioni.

L'output completo è `exports/items_enriched.csv`. Conserva gli identificativi e
aggiunge classificazione, quantità/unità di riferimento e provenienza.
Gli override specifici hanno precedenza sulle quantità del mapping generale.

Le righe manuali distinguono `payment_date` e `competence_date`, documentano la
fonte e possono sostituire uno scontrino automatico tramite
`replaces_receipt_id`. Le righe approvate richiedono `status=ok`; il codice
controlla le chiavi duplicate e l'eventuale `expected_transaction_total`.

L'arricchimento accetta limiti inclusivi `--from-date` e `--to-date` e
`--date-basis payment|competence`. Un output filtrato ha un nome distinto dal
CSV completo. Senza opzioni la base predefinita è `competence`.

---

# 6. Analisi dati

`scripts/analyze_spending.py` legge il CSV arricchito e genera report CSV,
grafici PNG e un riepilogo testuale in `exports/analyses/<periodo>/`.
Sono implementati andamento giornaliero, aggregazioni per categoria e funzione,
totale, media giornaliera e composizione di una funzione. I filtri temporali
sono inclusivi e distinguono pagamento e competenza.

`scripts/find_price_comparisons.py` usa le quantità di riferimento del CSV
arricchito per confrontare prezzi tra negozi.

## Limiti della rappresentazione per articolo

Uno scontrino senza articoli non genera righe in `exports/items.csv`.
La colonna `parser_warning` contiene gli avvisi degli articoli, ma non gli
avvisi generali dello scontrino né il suo `validation.match_total`.
Questi stati devono essere controllati nei JSON prima di assumere che un
report descriva tutti gli acquisti.

---

# Filosofia architetturale

Il progetto privilegia:

- pipeline esplicite
- osservabilità
- debug semplice
- separazione OCR/parsing
- trasformazioni deterministiche
- dati ispezionabili
- warning strutturati
- recuperabilità dopo errori

Il parser deve essere:

```text
esplicito > magico
osservabile > opaco
robusto > elegante
```
