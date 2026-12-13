Spesa · Il documento tra lettura e interpretazione
==================================================

**Guida operativa · 13 dicembre 2026.** Questo allegato approfondisce
le sezioni 5, 6, 8, 9 e 10 dell'`architettura di Spesa <architettura.rst>`_.
Gli esempi sono sintetici. Eseguire i comandi dalla radice del progetto,
sostituendo i nomi di esempio con quelli prodotti sul proprio computer.

**Il risultato.** Posso fotografare uno scontrino oggi, controllare
domani il testo sul computer e rifare i conti anche fra un mese, senza
richiamare l'OCR. Se compro direttamente da un produttore che non mi dà
uno scontrino, posso registrare l'acquisto e ritrovarlo nello stesso report.

.. contents:: Indice
   :local:
   :depth: 1

1. Il nuovo confine fra gli strati
----------------------------------

Un documento editabile rappresenta **un acquisto logico**. La provenienza
stabilisce come leggerlo. Correggere una lettera nella copia di una foto
non trasforma l'acquisto in una registrazione manuale.

.. list-table::
   :header-rows: 1
   :widths: 23 38 39

   * - Fase
     - Acquisto fotografato
     - Acquisto senza scontrino
   * - Acquisizione
     - Un OCR per scatto. Quando necessario, unire i frammenti nell'ordine
       stabilito dal manifesto.
     - La persona inserisce dal terminale venditore, pagamento e articoli.
   * - Preparazione
     - Copiare la trascrizione singola o ricomposta solo se la copia manca.
     - Creare il documento strutturato alla conferma del riepilogo.
   * - Revisione
     - Correggere ``raw_lines``. Conservare il testo acquisito, la provenienza,
       i riferimenti alle foto e gli avvisi.
     - Correggere direttamente le voci e le date di competenza.
       Non occorrono righe OCR simulate o dati fiscali inventati.
   * - Interpretazione
     - Applicare il parser alle righe della copia anche se nessuno le ha modificate.
     - Validare le voci già strutturate e convertirle nel formato comune.
   * - Risultato
     - Un documento in ``parsed_receipts/``, con i riferimenti alle fonti.
     - Un documento nella stessa cartella, con origine manuale e date per voce.

Da qui entrambi i percorsi attraversano esportazione, arricchimento e
analisi. La qualità deve distinguere una foto mancante per errore da
una foto che il tipo di documento non richiede.

2. Identità e conservazione
---------------------------

**Decisione.** Il nome della fotografia identifica lo scatto. Un
``receipt_id`` progressivo e stabile, per esempio ``S000042``, identifica
l'acquisto. Una seconda foto dello stesso scontrino, una correzione o una
nuova versione del parser non gli assegnano un altro numero. Il progressivo
non dimostra che due fotografie appartengano allo stesso scontrino.
Per i gruppi resta determinante la relazione esplicita fra i frammenti.

**Esempio.** Gli scatti ``alto`` e ``basso`` appartengono a un gruppo.
I due file in ``trascrizioni/`` e il risultato dell'unione in
``trascrizioni_ricomposte/`` restano disponibili. A valle ci sono una
sola copia e un solo risultato per l'acquisto.

.. list-table::
   :header-rows: 1
   :widths: 49 51

   * - Oggetto
     - Significato
   * - ``trascrizioni_editabili/ocr_S000042.json``
     - Il prefisso descrive l'origine. Anche il contenuto la dichiara.
   * - ``receipt_id`` uguale a ``S000042``
     - Chiave per unire documento, inventario, righe e correzioni.
   * - ``parsed_receipts/S000042.parsed.json``
     - Il nome del risultato corrisponde all'identificativo logico.

**Registro locale.** ``.spesa/registro.json`` conserva l'ultimo numero
assegnato e una voce per progressivo. La voce indica ``origin``, ``aliases``,
``shots``, eventuale ``group`` e documento di supporto. La data e il totale
non costituiscono chiavi. Per un acquisto manuale il file può chiamarsi
``manual_S000043.json``. Anche un vecchio nome manuale resta un alias.

La prenotazione del numero avviene sotto blocco esclusivo locale prima
della creazione del documento. Un'interruzione può lasciare un numero
prenotato e una copia mancante. Il numero rimane occupato. Il registro e
i JSON sono scritti tramite file temporanei nella directory di destinazione.
La creazione della copia rifiuta di sovrascrivere un file concorrente.

Per aggiungere una fotografia, dichiarare nel manifesto il vecchio scatto
e quello nuovo, nell'ordine corretto. Ripetere ricomposizione e preparazione.
Se uno solo ha già un progressivo, il registro lo conserva. Se i due ne
hanno già uno ciascuno, il conflitto richiede una decisione umana.
La modifica del manifesto lascia disponibili entrambe le storie.
Una nuova fonte non sostituisce le correzioni dell'utente.

``output_stem_from_input_path()`` elimina il prefisso della copia per il
nome del parsed. ``read_parsed()`` controlla la corrispondenza con l'ID.
Il registro risolve gli identificativi storici prima di scegliere un
risultato per l'export. Una selezione può usare i progressivi o gli alias.

3. Fasi indipendenti e ripresa del lavoro
-----------------------------------------

**Decisione.** Ogni fase deve accettare un solo ingresso, una selezione
o tutti gli ingressi pertinenti. Salva il risultato su disco e può fermarsi.
La selezione descrive quali documenti considerare. La decisione di rifare
un'elaborazione già svolta dipende dall'operazione richiesta.

* **OCR.** Lavorare per fotografia. Conservare gli stessi riferimenti
  all'origine tanto nel comando diretto quanto nel flusso coordinato.
* **Preparazione.** Lavorare per acquisto. Un gruppo completo produce
  una sola copia. Ripetere la preparazione lascia intatte le copie esistenti.
* **Parsing esplicito.** Lavorare sui documenti selezionati senza foto o
  servizio esterno. Consentire la rigenerazione a testo invariato quando
  cambia una regola Python. Preservare l'interfaccia storica per il singolo JSON.
* **Elaborazione automatica.** Alla successiva esecuzione di
  ``processa_cartella``, verificare gli ingressi sia fotografici sia
  manuali. Applicare la regola di aggiornamento della sezione 4.

3.1 Dal primo scatto alla correzione
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Per una sola fotografia, su un archivio già inizializzato o nuovo, eseguire
le due fasi e leggere il percorso stampato dal secondo comando.

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino scontrini_originali/foto.heic
   uv run python -m scripts.prepara_editabili trascrizioni/foto.json

Se il documento ha più fotografie, dichiarare prima il gruppo, per esempio
in ``receipt_groups/gruppo.json``.

.. code-block:: json

   {"receipt_id": "gruppo", "fragments": ["alto", "basso"]}

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino scontrini_originali/alto.jpg scontrini_originali/basso.jpg
   uv run python -m scripts.group_receipt_transcriptions receipt_groups/gruppo.json
   uv run python -m scripts.prepara_editabili trascrizioni_ricomposte/gruppo.json

Aprire la copia stampata dalla preparazione in un editor. Correggere le
stringhe in ``raw_lines`` conservando le virgolette e le virgole tra le
righe. Salvare. Con gli identificativi di esempio si può scegliere un
solo acquisto oppure due, anche senza le foto e senza chiave API.

.. code-block:: bash

   uv run python -m scripts.parsa trascrizioni_editabili/ocr_S000042.json
   uv run python -m scripts.parsa trascrizioni_editabili/ocr_S000042.json trascrizioni_editabili/ocr_S000057.json

Per un vecchio JSON rimane disponibile
``uv run python -m scripts.parse_scontrino_raw percorso.json``. Questo
comando storico accetta un solo ingresso. Se la trascrizione originale
è già associata a un progressivo, il comando indica e legge la copia
editabile. Per un gruppo usare il documento ricomposto o la copia.

3.2 Tutto l'archivio oppure una selezione
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Con un archivio storico che richiede una migrazione seguire prima la
sezione 6. Per inizializzare le copie da trascrizioni già disponibili
sono sufficienti gli ultimi due comandi, se i gruppi sono già ricomposti.

.. code-block:: bash

   uv run python -m scripts.ocr_scontrino --tutti
   uv run python -m scripts.group_receipt_transcriptions --tutti
   uv run python -m scripts.prepara_editabili --tutti
   uv run python -m scripts.parsa --tutti

Ogni fase accetta più percorsi oppure ``--tutti``. Senza selezione queste
quattro fasi si fermano. L'OCR può comportare un costo per ogni nuova
foto. Riusa le trascrizioni presenti. Con ``--ripeti-ocr`` si richiede una nuova lettura a pagamento e la
versione precedente viene conservata in ``.spesa/ocr/``. La copia editabile
rimane invariata. Ricomporre richiede i frammenti,
preparare conserva le copie già esistenti, riparsare ricalcola anche se
l'impronta è invariata.

In alternativa, per coordinare i passaggi in una sola esecuzione si può
scegliere uno dei seguenti comandi.

.. code-block:: bash

   uv run python -m scripts.processa_scontrino scontrini_originali/foto.heic
   uv run python -m scripts.processa_cartella scontrini_originali/
   uv run python -m scripts.processa_cartella --tutti
   uv run python -m scripts.processa_cartella scontrini_originali/foto.heic --manuali trascrizioni_editabili/manual_S000043.json

La cartella completa include anche i manuali. Una selezione di sole foto
include i loro gruppi e lascia intatti i manuali. ``--manuali`` consente di
indicarli anche da soli. Per un archivio storico privo di registro il
coordinatore mantiene il salto dei parsed presenti fino alla preparazione.

3.3 Dalla registrazione ai report
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: bash

   uv run python -m scripts.registra_acquisto
   uv run python -m scripts.parsa trascrizioni_editabili/manual_S000043.json
   uv run python -m scripts.receipt_quality
   uv run python -m scripts.export_items_csv
   uv run python -m scripts.enrich_items --preserva-mapping
   uv run python -m scripts.analyze_spending --date-basis payment
   uv run python -m scripts.analyze_spending --date-basis competence

I quattro comandi a valle mantengono il comportamento storico senza
argomenti e accettano anche ``--tutti``. Per restringere il lavoro usare
``--id`` con uno o più nomi. Ogni fase legge per impostazione predefinita
il proprio ingresso completo. Per usare un CSV parziale appena prodotto,
passare il percorso stampato dal comando precedente con ``--input``.
Il nome della sottocartella di selezione deriva dagli identificativi.

.. code-block:: bash

   uv run python -m scripts.receipt_quality --id S000042
   uv run python -m scripts.export_items_csv --id S000042 S000043
   uv run python -m scripts.enrich_items --id S000042 S000043
   uv run python -m scripts.analyze_spending --id S000043 --date-basis competence --from-date 2026-03-01 --to-date 2026-03-31

Le selezioni per ID scrivono sotto ``selezioni/`` e indicano copertura
parziale. I file ``.quality.json`` e ``.receipts.csv`` seguono ciascun CSV
di articoli. Un arricchimento per periodo aggiunge criterio e intervallo
al nome. Gli estremi sono inclusi. L'opzione ``--preserva-mapping``
evita di aggiungere al catalogo prodotti ancora sconosciuti.

4. Quando il risultato è aggiornato
-----------------------------------

Il programma legge e valida il documento editabile, lo rappresenta in
forma canonica in memoria e calcola un'impronta SHA-256. Conserva nel
risultato la provenienza e l'impronta dell'ingresso effettivamente letto.
L'indentazione esterna alle stringhe non conta. Il testo e l'ordine
delle righe contano.

.. list-table:: Comportamento concordato per l'esecuzione automatica
   :header-rows: 1
   :widths: 35 65

   * - Condizione
     - Comportamento atteso
   * - Copia invalida
     - Segnalare l'errore e conservare la copia. Un risultato precedente
       resta riconoscibile come superato o non verificabile.
   * - Copia valida e risultato assente
     - Elaborare e salvare il risultato con l'impronta.
   * - Risultato storico privo di impronta
     - Rielaborare una volta per stabilire da quale ingresso deriva.
   * - Impronta diversa
     - Rielaborare senza OCR. Aggiornare l'impronta solo al successo.
   * - Impronta uguale
     - Riutilizzare il risultato nell'esecuzione automatica.

``receipt_quality`` deve poter indicare la copia letta e rilevare una
modifica o una copia invalida **prima** di rielaborare. Se oggi correggo
due documenti e domani ne rielaboro uno solo, l'altro deve ancora risultare
da aggiornare.

La serializzazione usa UTF-8, chiavi ordinate, separatori compatti,
caratteri Unicode diretti e rifiuto dei valori non finiti. L'ordine delle
liste e gli spazi interni alle stringhe contano. ``source_sha256`` confronta
la fonte con quella di partenza. ``editable_sha256`` nel parsed identifica
la copia letta e ``editable_path`` indica dove trovarla.

L'impronta del parsed riguarda il contenuto del JSON editabile. Quella
già presente in ``items.quality.json`` riguarda i byte del CSV esportato.
Nessuna delle due rileva da sola una nuova versione del parser o accerta
che l'OCR abbia letto bene la fotografia.

5. Tre decisioni che incidono sui conti
---------------------------------------

5.1 Integrare una descrizione generica
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Una ricevuta riporta «VARIE 6,50». Una distinta documenta due voci da
2,00 € e 4,50 €. La correzione riguarda la copia del testo. Conservare
il collegamento alla distinta, la sua data e l'origine delle descrizioni.
Il totale dell'acquisto resta 6,50 €. Contare anche la distinta lo
raddoppierebbe.

5.2 Esportare uno sconto globale
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Il parser riconosce due articoli da 4,00 € e 6,00 € e uno sconto
sull'intero scontrino da 1,00 €. L'export conserva i due importi e
aggiunge una riga di −1,00 € con ``row_type=receipt_discount``. I netti esportati e quelli
arricchiti devono sommare entrambi 9,00 €. Una vecchia rettifica manuale
per lo stesso sconto va esclusa quando entra in funzione la nuova regola.

La regola vale per gli sconti di documento identificati come tali. Uno
sconto già incluso nel netto di un articolo non genera un'altra riga.
Uno sconto per cui manca un'associazione sicura rimane un caso da verificare.

5.3 Registrare un pagamento su più mesi
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Il dialogo chiede data del pagamento, venditore e totale. Per ogni voce
chiede descrizione, importo e competenza. Propone oggi come pagamento
e la data del pagamento come competenza. Accetta date ``gg/mm/aaaa`` e
importi con virgola decimale. Quantità, unità e note sono facoltative.

Prima del salvataggio mostra il riepilogo, la somma delle voci e la
differenza rispetto al pagato. Deve permettere di correggere, confermare
o annullare senza lasciare un documento incompleto.

Un esempio sintetico è il pagamento di 15,00 € il 3 aprile per due consegne,
una da 6,00 € il 30 marzo e una da 9,00 € il 3 aprile.

.. list-table::
   :header-rows: 1
   :widths: 40 20 20 20

   * - Criterio di analisi
     - Marzo
     - Aprile
     - Totale
   * - Pagamento (``payment``)
     - 0,00 €
     - 15,00 €
     - 15,00 €
   * - Competenza (``competence``)
     - 6,00 €
     - 9,00 €
     - 15,00 €

Per confermare digitare ``s``. Se il totale non torna, digitare il numero
della voce da correggere, ``+`` per aggiungere una voce o ``t`` per correggere
il totale. Con ``p`` si correggono pagamento e venditore senza spostare
le competenze già inserite. ``n`` al riepilogo o ``:annulla`` durante l'inserimento annullano
l'operazione. Solo una registrazione riconciliata può essere confermata.

Dopo il salvataggio, il JSON manuale conserva ``vendor``, ``payment_date``,
``total_amount`` e una lista ``items``. Ogni voce contiene ``line_index``,
``description_raw``, ``net_amount`` e ``competence_date``. I campi facoltativi
sono ``quantity``, ``unit`` e ``note``. Nel file le date sono in formato ISO.
``flatten_receipt()`` e ``normalize_automatic_items()`` preservano le due date
fino al dettaglio dell'analisi.

6. Compatibilità e passaggio ai nuovi dati
------------------------------------------

La migrazione dei casi approvati in ``data/manual_items.csv`` avviene
insieme all’introduzione delle copie. I tre casi della sezione 5 spiegano
perché trasferire indiscriminatamente ogni riga nello stesso tipo di
documento darebbe risultati sbagliati.

* Conservare una copia recuperabile degli ingressi e il CSV storico.
  Prima di popolare ``trascrizioni_editabili/``, escluderla dal versionamento.
* Conservare chiavi, provenienza, note, documenti di supporto, stati,
  quantità, unità, classificazioni, date e importi. Le correzioni deliberate
  vanno distinte dalle perdite di informazione.
* Verificare che ogni acquisto e ogni sconto contribuiscano una sola volta
  sia nell'export sia nell'arricchimento. Dopo il confronto, escludere
  le righe migrate da tutti i lettori del CSV storico, compresi
  ``processa_cartella``, ``receipt_quality``, ``export_items_csv`` ed
  ``enrich_items``.
* Conservare la mappatura esatta di ``data/product_mapping.csv`` e le
  osservazioni di ``data/consumption_observations.csv``. Controllare i
  riferimenti in ``data/item_quantity_overrides.csv`` dopo ogni cambio di
  identificativo o spostamento di riga.
* Se il prodotto ora presente all'indice di una rettifica è diverso da
  quello previsto, segnalare la discordanza prima di applicare la quantità.
  Anche con ``receipt_id`` stabile, ``line_index`` può cambiare.

6.1 Migrazione da un archivio storico
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``migra_editabili`` riceve un piano JSON privato. La prima esecuzione
costruisce un archivio temporaneo e ne controlla gli esiti. Solo
``--applica`` installa i file dopo aver verificato il backup. Eseguire
senza altre elaborazioni contemporanee.

.. code-block:: bash

   uv run python -m scripts.migra_editabili --piano .spesa_migrazioni/piano.json
   uv run python -m scripts.migra_editabili --piano .spesa_migrazioni/piano.json --applica
   uv run python -m scripts.migra_editabili --ripristina .spesa_migrazioni/backup-ESEMPIO

Il piano è specifico dell'archivio e non è distribuito con il codice.
``rows`` associa ciascuna chiave storica ``receipt_id:line_index``
all'impronta del dizionario di stringhe letto dal CSV. ``cases`` associa
all'identificativo il tipo di intervento e il totale atteso. Per una
fonte fotografica indica anche l'impronta delle righe, le date, eventuali
righe sostitutive, quantità confermate e documento di supporto.
La procedura verifica questi riferimenti prima dell'installazione.
Il registro conserva le impronte delle singole righe trasferite.
Una riga nuova resta attiva. Una riga migrata poi modificata richiede
una verifica per evitare un doppio conteggio.

Il comando stampa la directory privata del backup. Contiene il piano,
il manifesto delle impronte, i file precedenti in ``prima/`` e gli eventuali
supporti. I vecchi parsed passano in ``.spesa/storico/``. Ripetere lo stesso
piano lascia invariati i risultati. Il ripristino confronta le impronte
prima di intervenire e si ferma se trova modifiche successive. I nuovi
file ritirati rimangono nel backup. I report ulteriori prodotti dopo
l'installazione vanno rigenerati per l'archivio ripristinato.

7. Come verificare il nuovo comportamento
-----------------------------------------

Le prove seguenti sono state eseguite in directory temporanee con dati
sintetici e OCR simulato. Sono verifiche di integrazione separate dalla
suite pubblica, che è rimasta invariata.

.. list-table::
   :header-rows: 1
   :widths: 43 57

   * - Operazione
     - Evidenza richiesta
   * - Preparare tre copie, correggerne due e ripetere la preparazione.
     - Le correzioni e i tre progressivi restano intatti. Le fonti sono invariate.
   * - Rielaborare solo le due copie corrette senza avere accesso alle foto.
     - Due risultati aggiornati, terzo invariato, zero richieste OCR.
   * - Cambiare solo l'indentazione, poi cambiare una cifra.
     - Solo la seconda modifica invalida l'impronta. L'inventario lo rileva
       prima di eseguire il parser.
   * - Eseguire due volte il flusso su un risultato storico senza impronta.
     - La prima esecuzione lo aggiorna, la seconda lo riusa.
   * - Aggiungere una foto dello stesso acquisto e ripetere la preparazione.
     - Una sola identità, una sola copia, nessuna perdita di modifiche
       e nessun frammento contato a parte.
   * - Rendere invalida una copia già elaborata.
     - Errore visibile, copia preservata, vecchio risultato non presentato
       come aggiornato.
   * - Annullare una registrazione manuale, poi confermarne una valida.
     - Nessun file parziale. Un solo acquisto, senza segnalazioni di foto
       mancante, con la ripartizione temporale della sezione 5.3.
   * - Inserire una riga prima di un articolo con rettifica.
     - La rettifica non viene applicata silenziosamente a un prodotto diverso.
   * - Confrontare i tre casi economici prima e dopo la migrazione.
     - Totali attesi di 6,50 €, 9,00 € e 15,00 € negli esempi.
       Una sola registrazione per importo e corretta attribuzione mensile.

8. Esito delle decisioni e limiti
---------------------------------

* **Identità e selezione.** I progressivi persistono al riavvio. Le prove
  hanno incluso una seconda foto, un frammento mancante, due identità in
  conflitto e la verifica che un export parziale lasci intatto quello completo.
* **Rettifiche.** L'arricchimento risolve gli alias e controlla la
  descrizione esatta e, se presente, il netto. Una corrispondenza ambigua
  o spostata interrompe l'operazione. Le integrazioni migrate nelle copie
  fotografiche sono legate all'impronta della riga interpretata.
* **Rischi residui.** Una copia mancante dopo un'elaborazione verificata
  richiede il recupero del testo rivisto. Il registro non può ricostruirlo.
  Una divergenza della fonte richiede un confronto umano. La conferma
  dell'associazione tra fotografie resta affidata alla persona.
* **Verifiche.** Sono stati confrontati i totali per prodotto e periodo
  prima e dopo la migrazione, il secondo avvio e il ripristino dei file
  su una copia isolata. La prova non ha chiamato il servizio OCR reale.
  Il confronto monetario al centesimo del parser storico, gli UUID e
  il riconoscimento automatico dei duplicati rimangono fuori dall'intervento.
