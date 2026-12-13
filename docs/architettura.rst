Spesa · Dallo scontrino alle abitudini di acquisto
==================================================

**Quanto spendo per la colazione?** L'estratto conto dice quanto ho pagato
al supermercato. Per rispondere mi serve sapere anche che cosa ho comprato,
in quale quantità e per quale uso. Una confezione di bevanda di soia e due
confezioni in offerta possono costare entrambe 1,98 €. Per il bilancio di
oggi sono equivalenti. Per capire se il prezzo è aumentato cambia tutto.

Spesa costruisce questo dettaglio a partire da fotografie di scontrini
italiani e da informazioni fornite da chi ha fatto la spesa. Permette di
tornare dal dato aggregato alle righe che lo giustificano.

**L'IA trascrive ciò che vede. Il codice interpreta le righe. La persona
aggiunge ciò che sa dell'acquisto.** Tenere separati questi tre contributi
permette di correggerne uno senza perdere gli altri.

**Stato al 13 dicembre 2026.** Le dodici sezioni descrivono il flusso
locale con copie editabili, introdotto a partire dalla
`revisione 7b79669b <https://github.com/humanitiesNerd/spesa/tree/7b79669b97aecef88c877e7cc07774e0b5bbe105>`_.
L'allegato sulle `trascrizioni editabili <trascrizioni_editabili.rst>`_
contiene i comandi, le regole di aggiornamento e le verifiche di integrazione.

Per una prima lettura bastano lo scopo, la `mappa degli strati <strati_>`_
e l'`esempio della bevanda di soia <esempio_>`_. Per intervenire sul
software, partire dal `sintomo <diagnosi_>`_ e cercare la corrispondente
`verifica <verifiche_>`_.

.. contents:: Indice
   :depth: 1
   :local:

1. Scopo e obiettivi
--------------------

Spesa nasce da una domanda personale. «Quale abitudine alimentare mi fa
spendere troppo senza accorgermene?» La risposta richiede tre livelli di
dettaglio.

* **Acquisto.** Dove e quando ho pagato? Il totale si riconcilia?
* **Articolo.** Quante unità ho comprato, a quale prezzo e con quali sconti?
* **Uso.** Quanto pesano sulla spesa i prodotti destinati alla stessa
  funzione, anche se hanno nomi diversi o provengono da negozi diversi?

Chi legge un report deve poter vedere quali documenti hanno contribuito al
risultato. Chi corregge un errore deve poter individuare il primo passaggio
in cui compare. Chi modifica il software, persona o agente, deve poter
riprodurre quel passaggio usando un esempio sintetico.

Le priorità sono la tracciabilità delle cifre, la visibilità delle lacune e
la possibilità di rielaborare i dati senza ripetere una lettura a pagamento.
La copertura riguarda i formati di scontrino osservati e verificati.

2. Vincoli
----------

* Il sistema gira da terminale con Python 3.12 o successivo. Usa ``uv``
  per l'ambiente e ``pytest`` per le verifiche.
* Il testo stampato può essere ambiguo o incompleto. La data dello scatto
  e la data di vendita hanno significati distinti.
* Una foto può mostrare una parte di uno scontrino. Un acquisto può avere
  anche documenti di supporto o essere registrato a mano.
* Le prove pubbliche devono poter girare senza foto private, credenziali,
  connessione al servizio OCR o cronologia degli acquisti.

3. Contesto e confini
---------------------

.. list-table::
   :header-rows: 1
   :widths: 23 38 39

   * - Interlocutore
     - Dati che fornisce a Spesa
     - Dati che riceve
   * - Persona che registra la spesa
     - Foto, ordine dei frammenti, classificazioni, rettifiche e acquisti manuali.
     - Testo ispezionabile, articoli, avvisi e documenti da rivedere.
   * - Servizio OCR di OpenAI
     - Righe di testo nell'ordine di lettura.
     - Una copia JPEG della foto e le istruzioni di trascrizione.
   * - Persona che analizza la spesa
     - Intervallo, criterio temporale ed eventuale funzione di interesse.
     - Totali, grafici, dettaglio CSV e copertura delle fonti.

L'estratto conto motiva il problema. Il flusso descritto qui non si collega
alla banca. Anche la funzione di un prodotto, per esempio «colazione», è
una scelta personale. Nessuna scritta sullo scontrino può stabilirla da sola.

4. Strategia della soluzione
----------------------------

Affidare al modello sia la lettura sia l'interpretazione rende difficile
stabilire se una quantità sia stata letta male, persa o associata al prodotto
sbagliato. Spesa salva prima le righe fisiche. Regole Python associano poi
quantità, prezzi e sconti. Una mappatura esplicita traduce le abbreviazioni
in concetti utili alla persona.

Il sistema è una **pipeline a file**. Gli strati descrivono responsabilità
logiche. Un comando può attraversarne diversi e un controllo può leggere
più risultati. Ogni risultato salvato offre un punto da cui riprendere
l'indagine. La riproducibilità a valle presuppone gli stessi input, la
stessa versione delle regole, le stesse correzioni e gli stessi filtri.

.. _strati:

5. Vista dei componenti e degli strati
--------------------------------------

I percorsi partono dalla radice del progetto. I nomi di modulo sono relativi
a ``scripts/``. Le prime due colonne servono a seguire un acquisto, la terza
a trovare il codice responsabile.

.. list-table::
   :header-rows: 1
   :widths: 25 41 34

   * - Responsabilità
     - Ingresso e risultato salvato
     - Moduli
   * - 1 · Leggere lo scatto
     - Da ``scontrini_originali/`` a un JSON per foto in ``trascrizioni/``.
       Il campo ``raw_lines`` conserva l'ordine.
     - ``ocr_scontrino`` e ``processa_scontrino``
   * - 2 · Ricomporre il documento
     - Per un gruppo, il manifesto in ``receipt_groups/`` ordina i frammenti.
       Un solo JSON in ``trascrizioni_ricomposte/``. Il singolo salta questa fase.
     - ``receipt_groups`` e ``group_receipt_transcriptions``
   * - 3 · Preparare e rivedere
     - Un file per acquisto in ``trascrizioni_editabili/``. Il registro
       conserva l'identità anche se cambia il testo.
     - ``identita``, ``editabili``, ``prepara_editabili`` e ``registra_acquisto``
   * - 4 · Interpretare e validare
     - Dalla copia a ``parsed_receipts/<id>.parsed.json`` con articoli,
       sconti, totali, righe irrisolte, avvisi e impronta della copia.
     - ``parsa``, ``editabili``, ``parse_scontrino_raw`` e ``receipt_grammars/``
   * - 5 · Esportare gli articoli
     - In ``exports/items.csv`` una riga per articolo e una per ciascuno
       sconto globale certo. L'inventario include i documenti senza articoli.
     - ``export_items_csv`` e ``receipt_quality``
   * - 6 · Arricchire
     - Dal CSV degli articoli e dalle tabelle in ``data/`` a
       ``exports/items_enriched.csv`` con classificazioni, quantità di
       riferimento, provenienza e date.
     - ``enrich_items``
   * - 7 · Analizzare
     - Dal CSV arricchito ai report per periodo in ``exports/analyses/``.
       Il confronto dei prezzi usa anche le quantità di riferimento.
     - ``analyze_spending`` e ``find_price_comparisons``

**Coordinamento.** ``processa_scontrino`` collega OCR e parsing per una
foto. ``processa_cartella`` distingue gruppi e singoli, coordina i passaggi
fino al risultato interpretato e costruisce l'inventario. Esportazione,
arricchimento e analisi hanno comandi separati. ``analyze_items`` consente
anche un'ispezione del CSV grezzo, prima delle correzioni.

**Qualità.** ``receipt_quality`` osserva foto, trascrizioni, manifesti,
risultati salvati e righe manuali approvate. Può quindi segnalare uno
scontrino che manca del tutto nella tabella degli articoli. È un controllo
trasversale, attivo anche quando il coordinatore salta un documento.

**Punto di ripresa.** Chi vuole controllare il testo si ferma dopo la
preparazione. Può chiudere il terminale e correggere una copia anche giorni
dopo. Il comando ``parsa`` rilegge solo le copie indicate. Il percorso
automatico riusa i risultati aggiornati. Per i vecchi archivi rimane
disponibile l'interpretazione diretta del JSON con ``parse_scontrino_raw``.

6. Vista di esecuzione
----------------------

.. _esempio:

6.1 Due confezioni o una?
~~~~~~~~~~~~~~~~~~~~~~~~~

Questa trascrizione sintetica riproduce un caso in cui il totale da solo
non basta. Il JSON è un ingresso valido per ``parse_transcription()``.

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

Il parser associa la riga di quantità alla bevanda. Il primo articolo
conserva entrambe le righe in ``raw_lines`` e l'indice 2, contando da zero.
Il pane ha indice 4. Il documento ha due articoli, per tre pezzi.

.. list-table:: Risultati del parser con due versioni dello stesso testo
   :header-rows: 1
   :widths: 35 15 20 15 15

   * - Testo disponibile
     - Quantità bevanda
     - Prezzo unitario
     - Totale calcolato
     - Quadratura
   * - Tutte le righe
     - 2
     - 0,99 €
     - 3,43 €
     - Sì
   * - Manca ``2 x 0,99 EUR``
     - 1
     - Sconosciuto
     - 3,43 €
     - Sì

In entrambi i casi il parser segnala ``punto_vendita_non_identificato``.
Nel secondo caso manca ogni indizio della seconda confezione. Nessun
avviso sulla quantità può ricostruire da solo il testo assente.

Se nel catalogo ``BEV SOIA`` indica una confezione da 1 000 ml, il confronto
dei prezzi divide 1,98 € per due litri nel primo caso e per un litro nel
secondo. **La spesa giornaliera resta identica, il prezzo al litro raddoppia.**
Per risolvere la discrepanza si confrontano la foto e il testo.

6.2 Due foto dello stesso scontrino
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

1. La persona dichiara nel manifesto i frammenti e il loro ordine.
   Il registro rifiuta l'assegnazione dello stesso frammento a due gruppi.
2. Il coordinatore riusa le trascrizioni dei frammenti disponibili e
   richiede l'OCR per quelle mancanti. Una foto mancante in un gruppo
   avviato o un errore OCR impediscono di produrre un nuovo risultato parziale.
3. Il ricompositore cerca la sovrapposizione strutturale, salva una sola
   sequenza di righe e registra fonti e passaggi in ``grouping``. Se
   l'unione è incerta può rifiutarla.
4. La preparazione associa al gruppo un unico progressivo e crea la copia
   solo se manca. Una nuova ricomposizione può divergere dal testo rivisto.
   Il controllo qualità segnala la divergenza e conserva entrambi.
5. Il parser produce un documento. L'export ignora eventuali risultati
   storici dei frammenti non canonici, lasciando intatti i file.

6.3 Un acquisto registrato a mano
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Il comando ``registra_acquisto`` raccoglie i valori. Il pagamento è unico,
la competenza appartiene alla singola voce. Alla conferma, il programma
salva un documento ``manual_`` che si può correggere in un editor.
La validazione verifica la quadratura anche dopo modifiche dirette.

Per compatibilità, ``data/manual_items.csv`` può aggiungere un acquisto, rettificare un
importo o sostituire le righe di uno scontrino. Solo le righe con
``status=ok`` ancora attive partecipano. Il registro conserva la chiave
e l’impronta delle righe già trasferite. L'arricchimento verifica le chiavi e, quando
presente, il totale atteso. Per una sostituzione toglie le righe
automatiche indicate da ``replaces_receipt_id`` e inserisce il dettaglio
manuale. Una sostituzione riconciliata permette di classificare la prova
ausiliaria come ``documento_supporto`` e di escluderla dalla spesa.

Una rettifica aggiuntiva non risolve da sola un errore del parser.
L'inventario conserva il problema originario anche quando la ricostruzione
è verificata. Revocare l'approvazione rende nuovamente visibile il caso
da trattare.

6.4 Quanto è costata la colazione?
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Riprendiamo l'esempio della sezione 6.1. Immaginiamo che nel catalogo
la persona assegni a ``BEV SOIA`` la funzione «colazione» e a ``PANE`` la
funzione «cena». L'arricchimento aggiunge ``function`` alle due righe.
Il report ``spesa_per_funzione.csv`` attribuisce 1,98 € alla colazione e
1,45 € alla cena. Il totale del giorno, se non ci sono altri acquisti,
è sempre 3,43 €.

Se si decide di classificare anche il pane come «colazione», si modifica
il catalogo, si rigenera il CSV arricchito e si ripete l'analisi. Testo,
articoli e prezzi restano validi. La risposta di 3,43 € dipende ora da una
scelta esplicita sul significato della spesa. Descrive acquisti attribuiti
alla colazione, senza misurare quanto sia stato effettivamente consumato.

7. Vista di distribuzione
-------------------------

**Computer locale.** I moduli Python condividono il filesystem. JSON e CSV
persistono fra esecuzioni. Non serve un server applicativo o un database.
Pillow e pillow-heif preparano le immagini. pandas elabora le tabelle e
Matplotlib disegna i grafici.

**Servizio esterno.** L'OCR applica l'orientamento EXIF, crea una copia
JPEG temporanea e la invia al servizio configurato. La foto di origine
rimane sul computer. Una trascrizione disponibile basta per ripetere il
parsing senza contattare il servizio.

**Archivio locale.** Il registro e le fonti di supporto sono sotto
``.spesa/``. Il ripristino usa la copia in ``.spesa_migrazioni/``.
Conservare queste cartelle insieme alle copie editabili. Né il registro
né le copie si possono ricostruire fedelmente dalle sole fotografie.

**Confine di pubblicazione.** Foto, testi reali, manifesti, risultati,
credenziali, osservazioni e rettifiche locali restano privati. Il catalogo
``data/product_mapping.csv`` è versionato e può essere modificato
dall'arricchimento. Controllarne le differenze prima di condividere
modifiche. Usare esempi sintetici o anonimizzati per documenti e test.

8. Concetti trasversali e contratti
-----------------------------------

Identità e provenienza
~~~~~~~~~~~~~~~~~~~~~~

* Lo scatto conserva il nome senza estensione. Il manifesto identifica
  il gruppo e specifica le fonti. ``.spesa/registro.json`` associa questi
  riferimenti e gli identificativi storici al progressivo ``receipt_id``.
  Un esempio è ``S000042``. I prefissi ``ocr_`` e ``manual_`` compaiono solo
  sui file editabili. L'inventario indica gli alias e il ruolo del documento.
* ``line_index`` indica una posizione nel testo. Insieme a ``receipt_id``
  collega l'articolo alle correzioni. Inserire una riga può spostare gli
  indici successivi. La coppia identifica un articolo nella versione
  elaborata, senza garantirne la stabilità dopo un intervento sul testo.
* Il comando OCR diretto e il coordinatore usano ``trascrivi_scontrino()``.
  Conservano l'identificativo e ``source_images``. I dettagli dell'unione
  restano nel JSON ricomposto e nella copia iniziale.
* ``editable_path`` e ``editable_sha256`` nel parsed collegano il risultato
  alla copia letta. Il controllo qualità può rilevare una modifica senza
  eseguire il parser né accedere al servizio OCR.

Denaro, quantità e tempo
~~~~~~~~~~~~~~~~~~~~~~~~

Il parser calcola la somma dei lordi degli articoli più gli sconti con il
loro segno. Confronta il risultato arrotondato con ``totals.total_amount``.
``validation.match_total`` registra l'esito. Uno sconto attribuito a un
articolo è già incluso nel suo ``net_amount``. Sommarlo di nuovo lo
sottrarrebbe due volte. Uno sconto globale resta invece in ``discounts``
con ``scope=receipt``. Se negativo e non allocato a un articolo, genera
una riga ``row_type=receipt_discount`` con il proprio indice e importo.
Una mancata allocazione priva di questo ambito resta da verificare.

``quantity`` conta i pezzi o esprime la quantità letta. La quantità di
riferimento del catalogo specifica, ad esempio, i millilitri per confezione.
Il confronto dei prezzi usa entrambe. Una correzione approvata per un
articolo prevale sulla quantità e sull'unità di riferimento del catalogo.

``payment_date`` risponde a «quando ho pagato?». ``competence_date``
risponde a «a quale periodo attribuisco questa voce?». Per le normali
righe automatiche entrambe partono dalla data dello scontrino. L'analisi
usa la competenza come criterio predefinito e somma ``net_amount``. Include
gli estremi del periodo ed esclude le righe prive della data scelta.
Un arricchimento filtrato scrive un CSV distinto. Un'analisi successiva
non può recuperare da quel CSV le righe già escluse.

Qualità e copertura
~~~~~~~~~~~~~~~~~~~

Un avviso su un articolo, lo stato dell'intero documento e l'inclusione
nel report rispondono a domande diverse. Uno scontrino con un totale
incoerente può avere stato ``da_rivedere`` e contribuire alla spesa.

.. list-table::
   :header-rows: 1
   :widths: 37 63

   * - File sotto ``exports/``
     - Domanda a cui risponde
   * - ``receipt_status.csv`` nella radice di ``exports/``
     - Quali documenti trovo ora nelle fonti locali? Il comando
       ``receipt_quality`` aggiorna questo inventario senza rieseguire il parser.
   * - ``items.receipts.csv``
     - Quali documenti risultavano al momento dell'export, compresi quelli senza articoli?
   * - ``items.quality.json``
     - A quale CSV si riferisce l'inventario? Contiene l'impronta SHA-256
       dei byte del CSV, i documenti, la copertura e la storia dei filtri.
   * - ``items_enriched.receipts.csv`` e ``items_enriched.quality.json``
     - Come sono cambiate copertura e selezione dopo l'arricchimento?
       Anche i CSV di periodo hanno i propri file associati.
   * - ``receipt_status.csv`` e ``data_quality.txt`` nella cartella dell'analisi
     - Quali documenti hanno contribuito al report e quali righe sono state
       escluse, anche quando il periodo selezionato è vuoto?

Se il CSV e la sua impronta divergono, il lettore interrompe l'operazione.
Una selezione per identificativo produce risultati in una sottocartella
di ``selezioni/`` e marca la copertura parziale. Il filtro temporale
conserva la traccia delle esclusioni. Il report ``dettaglio.csv`` riporta
anche date, note e provenienza per riga. ``spesa_per_prodotto.csv`` aggrega
per descrizione normalizzata.
Un vecchio CSV privo del JSON associato resta leggibile con copertura
non verificata. «Completa» riguarda le fonti locali censite al momento
dell'export. Non dice se siano stati registrati tutti gli acquisti reali.

9. Decisioni architetturali
---------------------------

**D1 · Limitare l'IA alla lettura.** Una risposta plausibile può contenere
un'associazione errata fra prezzo e prodotto. Salvare il testo e applicare
regole esplicite rende la scelta riproducibile. Il costo è la manutenzione
delle grammatiche quando compare un nuovo formato.

**D2 · Dichiarare i gruppi.** Due scatti consecutivi possono rappresentare
due acquisti distinti. Un manifesto esplicito identifica i frammenti e ne
fissa l'ordine. La persona deve compilarlo, ma può verificare l'unione e
risalire alle foto originali.

**D3 · Separare interpretazione e classificazione.** Il parser ricava
``description_raw`` e quantità dal documento. L'arricchimento confronta
``description_raw`` con ``pattern`` per uguaglianza esatta. Prodotti
simili restano distinti finché una persona decide come classificarli.
Le nuove descrizioni possono generare voci incomplete nel catalogo.
Un'etichetta copiata dalla descrizione in mancanza di mappatura non
dimostra che il prodotto sia stato classificato.

**D4 · Conservare un inventario indipendente dagli articoli.** Una
tabella con una riga per prodotto perde gli scontrini con zero prodotti.
L'inventario e i controlli di coerenza aggiungono file da mantenere,
ma permettono di spiegare anche le assenze.

**D5 · Dare alle correzioni un ambito preciso.** La regola di catalogo
si applica a tutte le righe con la stessa descrizione. Se un formato
speciale vale per una sola confezione si usa una rettifica puntuale
approvata. Il costo è mantenere corretto il collegamento alla riga
dopo ogni nuova interpretazione.

**D6 · Conservare separatamente il testo acquisito e quello rivisto.**
L'impronta individua variazioni del documento. Il progressivo mantiene
il collegamento all'acquisto. La persona decide se integrare le differenze
quando cambia la fonte. Il costo è la conservazione di un registro locale
e di una seconda copia del testo.

.. _verifiche:

10. Requisiti di qualità e prove
--------------------------------

La tabella indica dove cercare una prova del comportamento attuale.
I nomi dei file sono relativi a ``tests/``.

.. list-table::
   :header-rows: 1
   :widths: 26 40 34

   * - Evento
     - Risultato osservabile
     - Prove di riferimento
   * - Si rielabora un JSON esistente.
     - Si possono ricostruire gli articoli e conservare i metadati senza OCR.
     - ``test_processa_scontrino.py`` e ``test_parse_scontrino_raw.py``
   * - Manca una foto del gruppo o l'OCR fallisce.
     - Il gruppo fallisce senza creare un nuovo documento parziale.
     - ``test_processa_cartella.py``
   * - Resta il vecchio risultato di un frammento.
     - L'export non aggiunge una seconda spesa.
     - ``test_export_items_csv.py``
   * - Una lettera IVA non ha una legenda affidabile.
     - Il codice rimane leggibile, l'aliquota resta indeterminata e compare un avviso.
     - ``test_parse_scontrino_raw_vat_codes.py``
   * - Un CSV viene modificato dopo l'export.
     - Il lettore rifiuta il resoconto di qualità ormai incoerente.
     - ``test_receipt_quality.py``
   * - Un documento è vuoto o manca la data.
     - L'inventario ne conserva traccia e il report spiega l'assenza.
     - ``test_receipt_quality.py``

La suite pubblica esistente resta invariata. Le prove separate della
sezione 7 dell'`allegato <trascrizioni_editabili.rst>`_ coprono selezione,
ripresa, conflitti, registrazione e migrazione con OCR simulato.
L'esecuzione di queste prove richiede un archivio isolato.

.. _diagnosi:

11. Rischi, debito tecnico e diagnosi
-------------------------------------

**Risultati superati.** Controllare prima l'inventario corrente, poi la
data dell'esportazione. Una copia invalida o diversa lascia disponibile
il risultato precedente, segnalato come da rivedere. Un'impronta identica
non rileva modifiche del codice. Dopo un cambio di grammatica usare
``parsa`` esplicitamente e aggiornare le fasi a valle.

**Rettifiche.** Una riga spostata può invalidare una quantità approvata.
Controllare la descrizione e l'importo prima di correggere il riferimento.
Una vecchia rettifica ancora attiva sullo stesso sconto globale deve essere
verificata prima di sommare le righe.

**Centesimi.** Il parser confronta la differenza assoluta con ``0.01``
usando numeri in virgola mobile. Una differenza di un centesimo può
risultare appena inferiore alla soglia. Il confronto esatto al centesimo
rimane un intervento distinto dall'introduzione delle copie editabili.

.. list-table:: Dove cercare il primo dato sbagliato
   :header-rows: 1
   :widths: 33 67

   * - Sintomo
     - Confronto da fare
   * - Il prodotto compare due volte.
     - Controllare manifesto, sovrapposizione, frammenti esclusi e possibili
       sostituzioni manuali prima di intervenire sul report.
   * - La quantità è sbagliata.
     - Confrontare foto, testo singolo, eventuale ricomposizione e
       ``items[].raw_lines``. Se il testo è corretto, esaminare la grammatica.
   * - Il prezzo al litro è sbagliato.
     - Controllare pezzi, importo netto, formato nel catalogo e
       ``data/item_quantity_overrides.csv`` per la coppia documento e riga.
   * - Il prodotto finisce nella categoria sbagliata.
     - Verificare la corrispondenza esatta in ``data/product_mapping.csv``
       e il valore risultante nel CSV arricchito.
   * - Un mese sembra troppo economico.
     - Consultare ``data_quality.txt``, l'inventario e la base temporale
       sia dell'arricchimento sia dell'analisi. Risalire poi al documento.

12. Glossario
-------------

Scatto
   Una fotografia sorgente. Può coprire solo una parte del documento.
Scontrino logico
   L'unità che rappresenta un acquisto attraverso una o più fonti.
Trascrizione
   Sequenza ordinata delle righe lette, singola o ricomposta.
Parsed
   JSON prodotto dall'interpretazione, con articoli, totali e diagnostica.
Riconciliazione
   Confronto tra l'importo ricostruito e quello dichiarato.
Funzione
   Uso personale attribuito al prodotto. Per esempio «colazione» può
   riunire prodotti di categorie diverse.
Copertura
   Relazione tra i documenti censiti, gli articoli disponibili e le righe
   effettivamente incluse in una specifica analisi.

----

**Manutenzione.** Quando cambia un confine, aggiornare insieme la mappa,
lo scenario e la prova corrispondente. Mantenere coerente l'`allegato operativo <trascrizioni_editabili.rst>`_
con i comportamenti verificati. Se codice e testo divergono,
indicare la revisione osservata e riprodurre il caso su dati sintetici.

**Metodo.** Struttura in dodici sezioni adattata in italiano da
`arc42 <https://arc42.org/overview/>`_ di Gernot Starke e Peter Hruschka.
Il modello è distribuito con licenza
`CC BY-SA 4.0 <https://creativecommons.org/licenses/by-sa/4.0/>`_.
Il contenuto tecnico e gli esempi riguardano Spesa.
