# LOG

## 2027-01-01

- **Aggiornamento dati fallito: la fonte è passata al PNE edizione 2026 (dati 2025).** Gli indicatori 138-141 (appendicectomie e tonsillectomie pediatriche) ora sono su ospedali e non su ASL; 56 e 137 sono senza dati. Il calcolo di `unita_analisi` era giusto, il test fissava il 138 su ASL: esempio sostituito con il 160, trapianto di fegato, su ASL in entrambe le edizioni.
- Anno ed edizione in `agent-context` e nel README esportato si leggono dai dati, non sono più scritti nel codice.
- L'impronta della fonte passa dalla cache di Actions a un asset dell'ultima release: nella cache non si ritrovava mai, e ogni mese partiva l'estrazione completa. Si salva solo a estrazione riuscita.
- L'estrazione si ferma se non trova parole chiave. Il 2026-12-01 era proseguita a vuoto; perché le pagine fossero senza link non è noto.

## 2026-08-11

- **Vocabolario delle regioni, e comando `regioni`.** `attese --regione "emilia-romagna"` restituiva zero righe: la PNLA scrive `EMILIA ROMAGNA` senza trattino, il database `EMILIA-ROMAGNA`, ed entrambi i percorsi filtrano per sottostringa — un elenco vuoto con uscita 0 si leggeva come «nessun dato per quella regione». Nuovo modulo `regioni.py` con le 21 canoniche e la grafia PNLA accertata interrogando il cruscotto, non dedotta: `VALLE DAOSTA` perde l'apostrofo e le province autonome sono `PROV. AUTON.`, quindi una regola «trattino diventa spazio» avrebbe sbagliato tre casi su cinque. Risoluzione a scala: esatto, prefisso, sottostringa, somiglianza ≥ 0,9. Il fuzzy da solo sarebbe stato una regressione — `emilia` contro `EMILIA-ROMAGNA` vale 0,60 — quindi copre i refusi, non le abbreviazioni. Ambiguità (`provincia autonoma`) → uscita 1 con i candidati. `versione_schema` a 5.
- **`copertura` ordinava in modo non deterministico.** A parità di conteggio due province si scambiavano di posto fra esecuzioni: emerso da un test che confrontava due invocazioni. Aggiunto `territorio` come secondo criterio.

- **Nuovo comando `copertura`.** Misura la quota di strutture con telefono di prenotazione, CUP, link alle liste di attesa, coordinate e PEC, per regione o (con `--regione`) per provincia. Emerso dai commenti del post LinkedIn di Tironi: l'advocacy data-driven sulla disparità regionale. `agent-context` aggiornato, README e skill documentati, 3 test nuovi (5 in totale nella giornata, con `versione_schema` a 4).
- **Traduzione in codice di altri due spunti dai commenti.** Il telefono come primo contatto azionabile (Lucchi: il 70% prenota al telefono): in `vicino` e `dove` `telefono_prenotazioni` ora precede `valore`/`esiti`. L'avviso "trovare non basta, il calendario può essere bloccato" (Saccavini): `vicino`, `dove` e `struttura` chiudono con un avviso su stderr, senza inquinare stdout JSON. Test nuovo.
- **`link_prenotazioni` esposto in `vicino` e `dove`.** Il link di prenotazione diretto della struttura era selezionato solo in scheda, non nelle query di ricerca: su 692 strutture è diverso dal `link_cup` regionale, e per "dove prenoto qui?" va preferito. Aggiunto alla SELECT di `strutture_vicine`, documentato in skill e agent-context (`versione_schema` 4). Test nuovo.
- Verificato il join per l'arricchimento con dati dimensionali ISTAT via opensituas: `cod_regione` nelle strutture è a 3 cifre (region code × 10), con le province autonome sdoppiate (`041` Bolzano, `042` Trento → entrambi `04`); il join su `lpad(cod_regione/10, 2, '0')` mappa a opensituas. Per la popolazione delle province autonome serve il dato provincia di opensituas, non quello regione.
- **Esiti strutturati.** In `-o json` il campo `esiti` di `dove` è una lista di `{descrizione, valore, riferimento}` invece di una frase: era l'unico campo che un agente doveva riparsare a mano. `string_agg` tolto dalla query, raggruppamento in Python; tabella e CSV mostrano la stringa di prima.
- **`cerca` esce con 1 quando la prestazione esiste solo a unità ASL.** Un `[]` con uscita 0 si legge come «nessun ospedale la eroga». Stdout resta JSON valido: `-o json ... | jq` non si rompe.
- **I codici di uscita sono dichiarati in `agent-context`**: 0 nessuna corrispondenza, 1 non posso rispondere come chiesto, 2 guasto. Scrivendo quella riga si è visto che `vicino -i <codice inesistente>` usciva con 0 e lista vuota, mentre `strutture` usciva con 1: allineato al secondo.
- **`agent-context` descrive i campi** (semantica di ogni colonna e sei regole di lettura, `versione_schema` 2). Dichiarate le due colonne omonime: `tipo` è il tipo di indicatore in `cerca` ma il tipo di struttura in `strutture`; `struttura` è un codice PNLA in `attese` e un nome in `territoriale`.
- Trovato provandolo: una lista di esiti vuota affiorava in tabella e in CSV come `[]`. Corretto, con test.
- `esiti` può contenere due voci con la stessa descrizione: 25 coppie `cod_agenas`/`cod_indicatore` hanno più stabilimenti. Difetto preesistente della base dati, non della modifica; in JSON però sembra un dato distinto, quindi `agent-context` avvisa di non mediarle.
- **Deciso di non ottimizzare `dove`**, che costruisce gli esiti per tutte le strutture della prestazione e non solo per quelle stampate. Il caso peggiore misurato è «tumore mammella» con 3.031 righe di quattro campi corti: filtrare sui `cod_agenas` già selezionati costerebbe più codice del risparmio. Se un giorno servisse, è una clausola in `query.esiti_per_struttura`. Discusso in <https://github.com/aborruso/opentrovastrutture/pull/1>.

## 2026-08-10

- Analizzato <https://trovastrutture.agenas.it/> (AGENAS, Portale della Trasparenza). Trovato il namespace REST **`agenas/v1`**: 7 endpoint GET pubblici, senza autenticazione, cookie, token o CSRF. Parametri non dichiarati nello schema, ricavati da `wp-content/themes/trovastrutture/js/funzioni_mappa.js`.
- Censiti **58 macroaree** (44 in italiano), **214 parole chiave**, **412 indicatori** distinti. Fonti: PNE ed. 2025 (202 indicatori), tavoli tecnici Agenas, registri GIMEMA e GITMO, reti EURACAN/EUROBLOOD/PAEDCAN.
- `api-data-territoriale` restituisce **19 MB** senza alcun parametro; `api-data-distretti` 258 KB; `autocomplete?q=` vuoto restituisce il catalogo geografico completo (8.472 voci).
- **`api-data-struttura` ha 83 campi**, molti più di quanti il portale ne mostri: telefono prenotazioni, link al CUP regionale, liste di attesa, PEC, URP, intramoenia, posti letto.
- Verificato che **l'unità di analisi cambia per indicatore e non è deducibile dal tipo dichiarato**: gli indicatori su ASL misurano l'ospedalizzazione dei residenti, non dove si viene operati. L'appendicectomia pediatrica è di questo tipo, la protesi d'anca no. Campo da produrre in fase di normalizzazione.
- Trovati due difetti del portale, entrambi provati: il **centralino non compare mai** (typo `telefno_centralino` in `funzioni_mappa.js:1525`; sull'intero dataset riguarda 696 strutture su 1.197) e i **link ai monitoraggi regionali dei tempi di attesa sono nel dato ma commentati** nel codice (673 strutture, ma solo 213 URL distinti: il link è per ASL o per Regione, non per struttura, e punta a una pagina, non a un dato). In più, `api-data-indicatore` senza parametri espone in chiaro l'errore PostgreSQL con `SQLSTATE`.
- Sul campione iniziale di 952 anagrafiche: **320 private accreditate**, CUP e sito web sul 100% degli 833 ospedali.
- Confrontata la base dati con la [skill di Andrea Tironi](https://github.com/AndreaTironi1/Ricerca-di-prestazioni-sanitarie-in-Italia): metodo solido ma nessuna fonte dati strutturata. Questi dati coprono il buco per le procedure ospedaliere PNE 2024; restano fuori specialistica ambulatoriale e prima disponibilità.
- Avviata l'estrazione completa (idempotente). Piano e decisioni in `tasks/todo.md`.

- Estratto l'intero contenuto dell'API (76 MB) e normalizzato in DuckDB: **1.197 strutture, 87.546 misure, 412 indicatori, 568 distretti, 11.738 strutture territoriali, 7.896 centroidi comunali ISTAT**. Zero misure orfane, zero duplicati.
- Scoperto che `cod_agenas` non è la chiave della struttura: lo è `cod_istituto` (codice ministeriale), che negli indicatori porta due cifre in più per lo stabilimento.
- Costruita la CLI `opentrovastrutture` (typer + DuckDB, installabile con `uv tool`): `cerca`, `strutture`, `vicino`, `struttura`, `distretti`, `territoriale`, `esporta`, `sync`, `agent-context`. Per default esclude gli indicatori a unità ASL e spiega il motivo su stderr.
- Centroidi comunali dai limiti amministrativi ISTAT 2025, per le ricerche "entro N km".
- Documentata l'API ricostruita in `docs/api-agenas.md`.
- Verificato che la **Piattaforma Nazionale Liste di Attesa** di AGENAS esiste ma è pubblicata solo come cruscotto Power BI incorporato: nessun file scaricabile, nessun endpoint.
