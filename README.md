# opentrovastrutture

CLI per i dati di [Trova Strutture](https://trovastrutture.agenas.it/), il Portale della Trasparenza di AGENAS.

Risponde alla domanda **dove mi opero**: per una procedura ospedaliera, quali strutture del SSN la eseguono, dove sono, quanti interventi fanno all'anno, con quali esiti rispetto alla media nazionale, e come si contattano (telefono prenotazioni, CUP regionale, PEC, link ai monitoraggi dei tempi di attesa).

I dati vengono dall'API pubblica `agenas/v1` del portale, che non è documentata. La documentazione ricostruita è in [`docs/api-agenas.md`](docs/api-agenas.md).

## Avvertenza importante

Non tutti gli indicatori misurano la stessa cosa:

- gli indicatori a **unità ospedaliera** dicono quanti interventi fa una struttura e con quali esiti — servono a scegliere dove andare;
- gli indicatori a **unità ASL** misurano l'ospedalizzazione dei *residenti* di quella ASL — non dicono dove si viene operati.

La distinzione non è dichiarata dal portale e non è deducibile dal tipo di indicatore. Questo strumento la calcola e la espone nel campo `unita_analisi`, e per default esclude dalle ricerche gli indicatori a unità ASL.

I dati sono **PNE edizione 2025, anno di riferimento 2024**, e coprono **procedure ospedaliere**, non la specialistica ambulatoriale. Non contengono la disponibilità reale di prenotazione: per quella serve il CUP regionale.

## Installazione

```bash
uv tool install git+https://github.com/aborruso/opentrovastrutture
```

Non serve altro: al primo comando i dati vengono scaricati da soli, una volta, in una decina di secondi.

Quei dati non arrivano dall'API di AGENAS ma dalle [release](https://github.com/aborruso/opentrovastrutture/releases) di questo repository, dove è pubblicato il risultato di un'estrazione già fatta: in Parquet l'intero dataset sta in poco più di due megabyte. L'estrazione completa richiede circa mezz'ora e un migliaio di richieste al server di AGENAS, e non ha senso moltiplicare quel carico per ogni installazione.

`opentrovastrutture sync` riscarica i dati pubblicati quando ne esce una versione nuova.

Per rifare l'estrazione dalla fonte — serve solo per aggiornare i dati pubblicati:

```bash
opentrovastrutture sync --da-api       # ~76 MB, circa mezz'ora
```

Il database viene cercato in `./data/out/trovastrutture.duckdb`, poi in `~/.local/share/opentrovastrutture/`. Si può indicare un percorso esplicito con la variabile d'ambiente `OPENTROVASTRUTTURE_DB`.

## Uso

Il flusso tipico è in tre passi: trovare l'indicatore, trovare le strutture, prendere i contatti.

```bash
# 1. quali indicatori esistono per questa prestazione
opentrovastrutture cerca "protesi anca"
#   124  Protesi di anca                     volume  ospedale  693
#    67  Protesi di anca - revisione < 2 anni tasso   ospedale  680

# 2. strutture entro 40 km da Bagheria, ordinate per distanza
opentrovastrutture vicino Bagheria -i 124 --entro 40
#   DIPARTIMENTO RIZZOLI-SICILIA  BAGHERIA  1.4 km  416 interventi  091 901294

# 3. scheda completa della struttura
opentrovastrutture struttura 1729
```

Altri comandi: `strutture` (tutte quelle che erogano una prestazione, per volume), `distretti`, `territoriale` (RSA, hospice, consultori, SerD), `esporta`, `agent-context`.

### Tempi di attesa

```bash
opentrovastrutture attese --regione lombardia --prestazione ecografica
opentrovastrutture vicino Partinico -i 124 --entro 40 --attese
```

`attese` è l'unico comando che non usa il database locale: interroga in tempo reale il cruscotto della [Piattaforma Nazionale Liste di Attesa](https://www.portaletrasparenzaservizisanitari.it/pnla/), perché AGENAS non pubblica quei dati in alcun formato scaricabile. Il funzionamento del cruscotto e i suoi limiti sono documentati in [`docs/pnla.md`](docs/pnla.md).

**Le colonne delle attese resteranno vuote quasi sempre, ed è corretto così.** La PNLA censisce le strutture che erogano visite ed esami — ambulatori, poliambulatori — mentre qui ci sono gli ospedali che eseguono procedure: sono insiemi in larga parte diversi. Misurato su tre regioni, le strutture in comune sono 5 su 89 in Emilia-Romagna, 2 su 132 in Sicilia, 0 su 63 in Puglia. Si aggiunge che nel cruscotto le strutture non hanno denominazione e il codice non ha un formato unico — convivono codici ministeriali e progressivi locali, questi ultimi non univoci fra regioni.

Il comando riguarda la **specialistica ambulatoriale** (visite ed esami), non le procedure ospedaliere del resto dello strumento, e restituisce la **distribuzione delle prenotazioni per classe di giorni**, non la prima data disponibile: per quella serve il CUP.

`--limit` non è un filtro ma il numero di righe che il cruscotto restituisce: un limite basso su una regione grande fa sembrare assenti strutture che ci sono. Per una struttura specifica usare sempre `--struttura <codice>`, che è mirato e completo.

È anche il comando più fragile, perché appoggia su un cruscotto che AGENAS può ripubblicare in qualsiasi momento. Nulla è cablato, ma se il cruscotto cambia struttura il comando lo dichiara ed esce, invece di restituire dati sbagliati.

Ogni comando accetta `-o table|json|csv`. I dati vanno su stdout, gli avvisi su stderr: la CLI è pensata per essere composta in pipeline o guidata da un agente.

```bash
opentrovastrutture -o json vicino Palermo -i 107 --entro 30 | jq '.[] | {nome, km, valore}'
```

Se un nome di comune è ambiguo, la CLI elenca i candidati con il loro codice ISTAT, che si può passare al posto del nome:

```bash
opentrovastrutture vicino 082006 -i 124
```

## Dati

I dati estratti sono pubblicati nelle [release](https://github.com/aborruso/opentrovastrutture/releases) di questo repository, in Parquet, con un `MANIFESTO.json` che riporta conteggi e impronte del contenuto. Non sono versionati nel repository: cambiano di rado e per intero, e la storia di git non è il posto giusto per tenerli.

Sono gli stessi file che la CLI scarica al primo uso, quindi si possono anche adoperare da soli, senza installare nulla:

```bash
duckdb -c "load httpfs;
  select nome, valore from read_parquet('https://github.com/aborruso/opentrovastrutture/releases/latest/download/misure.parquet') m
  join read_parquet('https://github.com/aborruso/opentrovastrutture/releases/latest/download/strutture.parquet') s using (cod_agenas)
  where m.cod_indicatore = 124 order by valore desc limit 5"
```

Un [workflow mensile](.github/workflows/aggiorna-dati.yml) controlla con una decina di richieste se la fonte è cambiata, e solo in quel caso riestrae e pubblica una release nuova.

Per generarli in proprio servono due passaggi, il primo dei quali interroga AGENAS per circa mezz'ora:

```bash
opentrovastrutture sync --da-api
opentrovastrutture esporta
```

Oltre al Parquet, `esporta` produce anche CSV e — per strutture, distretti e assistenza territoriale — GeoJSON.

## Licenza

Codice: MIT. Dati: di AGENAS, pubblicati senza licenza esplicita e quindi riusabili ai sensi dell'art. 52 c. 2 del CAD e del d.lgs. 36/2006.
