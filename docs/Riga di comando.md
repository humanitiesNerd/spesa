# Riga di comando


uv sync

  Per l’OCR serve OPENAI_API_KEY nel file .env.

  Elaborare gli scontrini e aggiornare i dati, in quest’ordine:

  uv run python -m scripts.processa_cartella scontrini_originali/
  uv run python -m scripts.export_items_csv


  La pipeline di cartella salta gli scontrini già elaborati e gestisce quelli suddivisi in più foto tramite i manifest in receipt_groups/. Gli ultimi due comandi producono exports/items.csv e exports/
  items_enriched.csv. L’arricchimento aggiunge anche i prodotti sconosciuti a data/product_mapping.csv, da completare manualmente.

  Per un solo scontrino:

  uv run python -m scripts.processa_scontrino scontrini_originali/NOME_FILE.heic

  Report e grafici della spesa sull’intero archivio:

  uv run python -m scripts.analyze_spending

  Oppure su un periodo, con estremi inclusivi:

  uv run python -m scripts.analyze_spending \
    --from-date 2026-06-15 \
    --to-date 2026-07-14 \
    --date-basis payment

  payment usa la data del pagamento; senza questa opzione viene usata la competenza economica (competence). Report CSV, grafici PNG e riepilogo finiscono in exports/analyses/.

  Per aggiungere una torta dedicata a una funzione del tuo mapping:

  uv run python -m scripts.analyze_spending \
    --from-date 2026-06-15 \
    --to-date 2026-07-14 \
    --function proteine_pronte
Altri comandi utili:

  # Confronto dei prezzi normalizzati tra supermercati
  uv run python -m scripts.find_price_comparisons

  # Analisi di base per prodotto e supermercato
  uv run python -m scripts.analyze_items

  # Rifare il parsing di una trascrizione, senza ripetere l’OCR
  uv run python -m scripts.parse_scontrino_raw trascrizioni/NOME_FILE.json

  # Opzioni del report
  uv run python -m scripts.analyze_spending --help

  # Test
  uv run pytest -v

  Ho verificato i comandi leggendo il codice; non ho eseguito elaborazioni né modificato i tuoi dati.
