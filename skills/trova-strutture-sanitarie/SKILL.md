---
name: trova-strutture-sanitarie
description: Trova dove farsi operare in Italia per una procedura ospedaliera, con volumi, esiti a confronto con la media nazionale, distanza, telefono per prenotare e CUP regionale. Usa questa skill quando qualcuno chiede dove operarsi o dove ricoverarsi, quale ospedale sceglie per un intervento, quanti interventi fa una struttura, se un reparto ha buoni esiti, dove si fa una protesi d'anca o di ginocchio, un intervento per tumore, un parto cesareo, un bypass; e quando chiede i tempi di attesa di una struttura per una visita o un esame. Copre anche RSA, hospice, consultori, SerD e distretti sanitari. Non copre la prenotazione né la disponibilità di posti.
license: MIT
compatibility: Richiede la CLI opentrovastrutture (uv tool install git+https://github.com/aborruso/opentrovastrutture) e accesso a internet al primo uso
metadata:
  fonte: AGENAS — Trova Strutture (Programma Nazionale Esiti) e Piattaforma Nazionale Liste di Attesa
  progetto: https://github.com/aborruso/opentrovastrutture
---

# Trovare dove farsi operare

Questa skill guida l'uso della CLI `opentrovastrutture`, che interroga i dati del Programma Nazionale Esiti pubblicati da AGENAS: per ogni procedura ospedaliera, quali strutture la eseguono, quante ne fanno all'anno, con quali esiti rispetto alla media nazionale, dove sono e come si contattano.

## Prima di tutto: la CLI c'è?

1. Lancia `opentrovastrutture --version`. Se risponde con 0.2.0 o successiva, usala così com'è: non reinstallarla.
2. Se l'opzione non esiste, la versione è precedente: proponi `uv tool upgrade opentrovastrutture` e aspetta conferma.
3. Se il comando manca, chiedi conferma e installa con `uv tool install git+https://github.com/aborruso/opentrovastrutture`, poi ripeti il controllo. I dati si scaricano da soli al primo comando, in una decina di secondi.
4. Leggi `opentrovastrutture --help`; per un comando solo, `opentrovastrutture agent-context <comando>`.

Se non puoi installare o eseguire comandi, fermati: spiega cosa manca e dai i comandi da lanciare a mano. Non sostituire i risultati con dati a memoria.

## La regola che non si può violare

**Non tutti gli indicatori dicono dove si viene operati.** Il campo `unita_analisi` distingue due cose profondamente diverse:

- `ospedale` — la misura è riferita alla struttura che esegue la prestazione. Serve a scegliere dove andare.
- `asl` — la misura è riferita all'azienda sanitaria **di residenza dei pazienti**, e descrive quanto si ricoverano i residenti di quel territorio. **Non dice nulla su dove ci si opera.**

Un indicatore `asl` non va mai usato per consigliare una struttura. Il trapianto di fegato, per esempio, in questi dati è misurato per ASL: suggerire l'ATS di Milano come luogo dove farsi trapiantare sarebbe un errore grave. L'unità può cambiare da un'edizione all'altra: fa fede il campo, non la memoria.

La CLI protegge da questo errore — esclude per default gli indicatori `asl` e avvisa su stderr — ma se un comando restituisce righe con `unita_analisi = asl`, vanno presentate per quello che sono: dati di ospedalizzazione territoriale, non una lista di ospedali.

## Il flusso

### 1. Individuare l'indicatore

```bash
opentrovastrutture -o json cerca "protesi anca"
```

Restituisce gli indicatori disponibili con `cod_indicatore`, `tipo` (`volume`, `tasso`, `tempo_medio`, `info_agg`), `unita_analisi` e numero di strutture.

Per una stessa prestazione ci sono di solito un indicatore di **volume** (quanti interventi) e uno o più di **esito** (riammissioni, revisioni, mortalità). Usali insieme: il volume da solo dice quanto una struttura è esperta, non quanto va bene.

Se la ricerca non restituisce nulla, prova sinonimi (`"tumore polmone"`, `"frattura femore"`, `"parto cesareo"`) o una sola parola. La ricerca richiede che **tutte** le parole siano presenti, in qualsiasi ordine.

### 2. Trovare le strutture

```bash
opentrovastrutture -o json vicino "Bagheria" -i 124 --entro 40
```

Ordina per distanza dal comune indicato. Il raggio va scelto con criterio: partire da 30 km e allargare se i risultati sono pochi, dichiarando l'ampliamento.

Se il nome del comune è ambiguo, la CLI elenca i candidati con il **codice ISTAT**, che si può passare al posto del nome (`vicino 082006 -i 124`).

Senza vincolo geografico, per la classifica nazionale:

```bash
opentrovastrutture -o json strutture 124 --regione sicilia --limit 20
```

Opzione `--solo-pubbliche` per escludere le private accreditate. Attenzione: le private accreditate presenti in questi dati **erogano in regime SSN**, quindi escluderle riduce le opzioni del paziente senza motivo, a meno che non sia lui a chiederlo.

### 3. Contatti e scheda

```bash
opentrovastrutture -o json struttura 1729
opentrovastrutture -o json struttura 1729 --prestazioni
```

La scheda contiene `telefono_prenotazioni`, `link_cup` (il CUP della regione), `pec`, `link_liste_attesa` (la pagina regionale di monitoraggio dei tempi), `carta_servizi`. Sono i dati con cui una persona può agire davvero: vanno sempre riportati.

In `vicino`, `dove` e `struttura` c'è anche `link_prenotazioni`: il link di **prenotazione diretto della struttura**, quando esiste. È diverso da `link_cup` — il portale regionale — e in quasi seicento casi punta altrove: va preferito quando si chiede «dove prenoto qui?», mentre il CUP serve per il canale regionale unico.

### 4. Tempi di attesa (facoltativo)

```bash
opentrovastrutture vicino "Partinico" -i 124 --entro 40 --attese
opentrovastrutture -o json attese --struttura 190332
```

Interroga in tempo reale la Piattaforma Nazionale Liste di Attesa, che riguarda la **specialistica ambulatoriale** (visite ed esami), non l'intervento cercato.

**Nella maggior parte dei casi le colonne resteranno vuote, e la ragione va spiegata a chi chiede**: non è un dato mancante, sono due insiemi di strutture diversi. La PNLA censisce ambulatori e poliambulatori che erogano visite ed esami, non gli ospedali che operano. Le strutture in comune sono pochissime: 5 su 89 in Emilia-Romagna, 2 su 132 in Sicilia, 0 su 63 in Puglia.

Restituisce la distribuzione delle prenotazioni per classe di giorni, non la prima data disponibile. Non presentare mai questi numeri come «il tempo di attesa per l'intervento».

Non sommare le classi fino a una soglia unica presentandola come «quota garantita»: il Piano nazionale fissa tempi diversi per classe di priorità (10 giorni per le brevi, 30 per le differibili, 120 per le programmate), e un taglio unico conta come fuori tempo prestazioni che sono nei tempi.

`--regione` accetta forme abbreviate e refusi (`emilia`, `aosta`, `sicila`): viene risolto sul vocabolario delle 21 regioni. Se è ambiguo — `provincia autonoma` sono due — la CLI esce con 1 elencando i candidati invece di sceglierne uno. `opentrovastrutture regioni` dà l'elenco, con la grafia che la PNLA usa per ciascuna: lì l'Emilia-Romagna non ha il trattino, la Valle d'Aosta non ha l'apostrofo e le province autonome sono abbreviate in `PROV. AUTON.`.

Il parametro `--limit` non è un filtro ma la dimensione della finestra di righe restituite: su una regione grande un limite basso fa sembrare assenti strutture che ci sono. Per una struttura specifica usa sempre `--struttura <cod_istituto>`.

## Come leggere i valori

`valore` è la misura della struttura; `valore_italia` il riferimento nazionale, quando esiste.

Il campo `direzione_desiderata` dovrebbe dire se è meglio stare sotto o sopra il riferimento, ma **è inaffidabile e va sempre verificato con il senso dell'indicatore**. Esempio accertato: l'indicatore 640, «Frattura del collo del femore - intervento chirurgico < 48hh», è la percentuale di pazienti operati entro 48 ore (media nazionale 59,9%, riferimento 60,49) e più è alta meglio è — lo standard ministeriale chiede almeno il 60% — ma il campo dichiara `sotto`. Prendendolo alla lettera, un ospedale che opera l'85% dei pazienti entro 48 ore risulterebbe peggiore della media mentre è tra i migliori.

Regola pratica: mortalità, riammissioni, revisioni, complicanze → più basso è meglio. Percentuali di interventi tempestivi, appropriati o conservativi, e volumi → più alto è meglio. Nel dubbio, spiega il significato dell'indicatore invece di dichiarare chi è «migliore».

Un esempio reale: il Dipartimento Rizzoli-Sicilia fa 416 protesi d'anca l'anno; riammissioni a 30 giorni 2,9 contro una media nazionale di 3,21 (meglio della media), revisioni entro 2 anni 2,53 contro 2,12 (peggio della media). Vanno detti entrambi.

Volumi alti sono associati a esiti migliori, ma il volume non è una garanzia: se gli esiti di una struttura ad alto volume sono peggiori della media, dillo.

## Cosa questi dati non dicono

Vanno dichiarati esplicitamente, ogni volta che sono pertinenti:

- **la disponibilità di posti e la prima data utile**: si sanno solo dal CUP o dalla struttura;
- **la specialistica ambulatoriale** (risonanze, visite, ecografie): qui ci sono procedure ospedaliere, non esami. Per quelle serve il CUP regionale;
- **l'anno**: edizione del PNE e anno di riferimento sono in `anno_riferimento` di `agent-context`. Non c'è serie storica: una sola misura per struttura;
- **le strutture non censite**: chi non compare non è detto che non esegua la procedura, può non essere nel monitoraggio.

## Come rispondere

Apri dicendo quale indicatore hai usato, con l'anno e la fonte. Poi una tabella con: struttura, comune, distanza, telefono per prenotare, volume annuo, esiti a confronto con la media nazionale.

Chiudi con un'indicazione pratica — chi chiamare per primo e perché — e con quello che resta da verificare presso la struttura: disponibilità, tempi, eventuali requisiti di accesso. La CLI lo ricorda da sola a ogni risposta (`vicino`, `dove`, `struttura`): i dati mostrano dove la prestazione viene eseguita, non se oggi c'è posto.

Non trasformare mai questi dati in un consiglio clinico. Dicono dove una procedura viene eseguita più spesso e con quali esiti medi: la scelta della procedura, dell'urgenza e del percorso resta al medico.

Se un dato manca (telefono assente, esiti non disponibili, struttura priva di anagrafica), scrivilo. Meglio una casella vuota dichiarata che un'informazione inventata.

## Note operative

Ogni comando accetta `-o table|json|csv`. In modalità `table` la CLI mostra solo le colonne principali e avvisa quante ne ha nascoste: per l'elaborazione usa sempre `-o json` o `-o csv`, che restituiscono tutti i campi.

I dati vanno su stdout, gli avvisi su stderr: `-o json ... 2>/dev/null | jq` funziona sempre.

Per orientarsi senza leggere questa skill:

```bash
opentrovastrutture agent-context
```

Restituisce conteggi, semantica dei campi, avvertenza sull'unità di analisi e flusso tipico, in JSON.

Altri comandi: `distretti` (i distretti sanitari, porta d'accesso al territorio), `territoriale` (RSA, hospice, consultori, SerD — con `--tipi` per l'elenco delle tipologie), `copertura` (quota di strutture con telefono, CUP, liste di attesa, coordinate e PEC, per regione o provincia), `regioni` (i nomi di regione riconosciuti), `esporta`, `sync`.

`copertura` non naviga i dati ma li misura: mostra quanto varia la pubblicazione dei dati di contatto sul territorio. È un dato di advocacy — per esempio che in Campania meno della metà delle strutture ha un telefono di prenotazione censito — e va usato per chiedere alle Regioni di aprire i dati, non per scegliere una struttura.
