# Riga di comando

Eseguire i comandi dalla radice del repository. Per i contratti dei dati leggere
[architecture.md](architecture.md); `README.md` contiene la riscrittura narrativa
del percorso d'uso.

## Preparazione

```bash
uv sync
```

L'OCR richiede `OPENAI_API_KEY` nel file locale `.env`. Il parsing di una
trascrizione già disponibile non effettua una nuova chiamata OCR.

## Aggiornare il dataset

Eseguire in quest'ordine:

```bash
uv run python -m scripts.processa_cartella scontrini_originali/
uv run python -m scripts.export_items_csv
uv run python -m scripts.enrich_items
```

La cartella elabora le nuove immagini e i gruppi dichiarati in `receipt_groups/`.
Salta i parsed già presenti, anche se incompleti o con totale non riconciliato.
Il riepilogo di qualità controlla anche questi documenti già presenti e il
comando salva l'inventario in `exports/receipt_status.csv`.
I comandi successivi producono `exports/items.csv` e
`exports/items_enriched.csv`. L'arricchimento aggiunge i prodotti sconosciuti
a `data/product_mapping.csv`, da completare manualmente.

Accanto a ogni CSV vengono salvati un inventario `*.receipts.csv` e un resoconto
`*.quality.json`. Comprendono anche gli scontrini senza articoli. Il JSON lega
l'inventario a quel preciso CSV e conserva le esclusioni applicate per data.
Sono file generati: le correzioni vanno fatte negli input manuali del progetto.

Per una sola fotografia:

```bash
uv run python -m scripts.processa_scontrino scontrini_originali/NOME_FILE.heic
```

Per rieseguire il parser su una trascrizione:

```bash
uv run python -m scripts.parse_scontrino_raw trascrizioni/NOME_FILE.json
```

Questo comando salva il relativo parsed: prima di riesaminare un caso reale,
conservare l'output precedente o lavorare su una copia separata.

Per controllare le fonti e i parsed salvati senza OCR o rigenerazione dei dati:

```bash
uv run python -m scripts.receipt_quality
```

Scrive soltanto `exports/receipt_status.csv`. Con `--output PERCORSO.csv` si può
scegliere un'altra destinazione. Il controllo descrive i parsed già salvati,
anche quando il parser è stato aggiornato successivamente. Le ricostruzioni
manuali approvate e riconciliate e i loro documenti di supporto sono distinti
dai casi ancora da rivedere.

## Report e grafici

Su tutto il CSV arricchito:

```bash
uv run python -m scripts.analyze_spending
```

Su un periodo, con estremi inclusivi:

```bash
uv run python -m scripts.analyze_spending \
  --from-date 2026-06-15 \
  --to-date 2026-07-14 \
  --date-basis payment
```

`payment` usa la data del pagamento; `competence`, predefinita, usa la competenza
economica. Report CSV, grafici PNG e riepilogo finiscono in
`exports/analyses/<base>_<periodo>/`.

La cartella contiene anche `receipt_status.csv` e `data_quality.txt`; il
riepilogo di qualità compare in `summary.txt`. Sono indicati i documenti senza
righe nel CSV, i totali non riconciliati, le gestioni manuali e le righe escluse
per data mancante o fuori periodo. Questi risultati vengono scritti anche
quando non ci sono righe analizzabili. Un totale non riconciliato viene segnalato
e non comporta l'esclusione automatica della spesa.

Un vecchio CSV privo del JSON di qualità resta utilizzabile, ma la copertura
delle fonti risulta non verificabile. Se il JSON esiste ma non corrisponde più
al CSV, il comando si ferma: rigenerare l'esportazione e l'arricchimento, anziché
riutilizzare un resoconto riferito ad altri dati.

Per la composizione di una funzione del mapping:

```bash
uv run python -m scripts.analyze_spending \
  --from-date 2026-06-15 \
  --to-date 2026-07-14 \
  --function proteine_pronte
```

Anche `enrich_items` accetta `--from-date`, `--to-date` e `--date-basis`.
Con limiti temporali salva un CSV separato; per analizzarlo indicarne il
percorso a `analyze_spending --input`.

## Altri comandi

```bash
# Confronto dei prezzi normalizzati tra supermercati
uv run python -m scripts.find_price_comparisons

# Analisi di base per prodotto e supermercato
uv run python -m scripts.analyze_items

# Opzioni del report
uv run python -m scripts.analyze_spending --help

# Test pubblici, senza OCR reale
uv run pytest -v
```
