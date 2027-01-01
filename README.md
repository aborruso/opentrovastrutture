# opentrovastrutture

CLI per i dati di [Trova Strutture](https://trovastrutture.agenas.it/), il Portale della Trasparenza di AGENAS.

Risponde alla domanda **dove mi opero**: per una procedura ospedaliera, quali strutture del SSN la eseguono, dove sono, quanti interventi fanno all'anno, con quali esiti rispetto alla media nazionale, e come si contattano (telefono prenotazioni, CUP regionale, PEC, link ai monitoraggi dei tempi di attesa).

I dati vengono dall'API pubblica `agenas/v1` del portale, che non è documentata. La documentazione ricostruita è in [`docs/api-agenas.md`](docs/api-agenas.md).

## Agent quickstart

Per iniziare con un agente AI, senza installare nulla prima, copia questo testo e incollalo nel tuo agente.

```text
Aiutami a usare opentrovastrutture (https://github.com/aborruso/opentrovastrutture), una CLI Python sui dati pubblici AGENAS: per una procedura ospedaliera dice quali strutture la eseguono, con quali volumi ed esiti, e come si contattano. Non prenota e non dice se c'è posto.

Procedi così:
1. Controlla se `opentrovastrutture --version` funziona. Se manca, chiedimi conferma e installalo con `uv tool install git+https://github.com/aborruso/opentrovastrutture`. Al primo uso scarica circa 2 MB di dati. Se c'è ma non riconosce `--version`, è una versione vecchia: proponimi `uv tool upgrade opentrovastrutture`.
2. Leggi `opentrovastrutture --help` e `opentrovastrutture dove --help`.
3. Fai una sola prova e mostrami il risultato reale: `opentrovastrutture dove "protesi anca" --da Bologna --limit 3`
4. Chiedimi quale procedura mi interessa e da quale comune parto.

Regole:
- Gli indicatori con unità `asl` riguardano i residenti, non dicono dove ci si opera: non usarli per indicarmi una struttura.
- Riporta insieme volumi ed esiti, con l'anno dei dati. Non dirmi qual è l'ospedale «migliore» e non darmi consigli clinici.
- I tempi di attesa riguardano visite ed esami, non l'intervento.

Mostrami i comandi usati, la fonte e i limiti. Se non puoi installare o eseguire, dimmi cosa è bloccato e dammi i comandi da lanciare a mano. Non inventare risultati e non dire di aver eseguito ciò che non hai eseguito. Rispondimi nella mia lingua.
```

La CLI si descrive anche da sola: `opentrovastrutture --help` per chi legge, `opentrovastrutture agent-context` in JSON per i programmi.

## Avvertenza importante

Non tutti gli indicatori misurano la stessa cosa:

- gli indicatori a **unità ospedaliera** dicono quanti interventi fa una struttura e con quali esiti — servono a scegliere dove andare;
- gli indicatori a **unità ASL** misurano l'ospedalizzazione dei *residenti* di quella ASL — non dicono dove si viene operati.

La distinzione non è dichiarata dal portale e non è deducibile dal tipo di indicatore. Questo strumento la calcola e la espone nel campo `unita_analisi`, e per default esclude dalle ricerche gli indicatori a unità ASL.

I dati sono **PNE edizione 2026, anno di riferimento 2025**, e coprono **procedure ospedaliere**, non la specialistica ambulatoriale. Non contengono la disponibilità reale di prenotazione: per quella serve il CUP regionale.

## Come stanno le cose

AGENAS pubblica i dati sanitari su **due portali diversi**, con due filosofie opposte. Questo strumento li usa entrambi, ma non allo stesso modo.

```mermaid
graph TB
    subgraph TS["🟢 trovastrutture.agenas.it"]
        direction TB
        API["API agenas/v1<br/>pubblica, senza autenticazione"]
        API --> IND["412 indicatori<br/>volumi ed esiti"]
        API --> STR["1.197 strutture<br/>83 campi ciascuna"]
        API --> TER["11.738 strutture territoriali<br/>RSA, hospice, consultori"]
        API --> DIS["568 distretti sanitari"]
    end

    subgraph PT["🔴 portaletrasparenzaservizisanitari.it"]
        direction TB
        PBI["Cruscotto Power BI<br/>nessun file scaricabile"]
        PBI --> ATT["Attese per struttura<br/>e prestazione"]
    end

    TS -.->|"estrazione una volta sola"| DB[("Parquet<br/>2 MB")]
    DB --> CLI["opentrovastrutture"]
    PT -.->|"interrogazione live<br/>e fragile"| CLI

    style TS fill:#e8f5e9,stroke:#2e7d32
    style PT fill:#ffebee,stroke:#c62828
    style CLI fill:#e3f2fd,stroke:#1565c0
```

Il primo espone un'API pubblica da cui si estrae tutto una volta e si pubblica il risultato. Il secondo tiene i dati dentro un cruscotto proprietario da cui si può solo guardare: per interrogarlo bisogna comporre le richieste che fa il browser, ed è per questo che il comando `attese` è l'unico fragile.

### Come si legano gli oggetti

```mermaid
erDiagram
    INDICATORI ||--o{ MISURE : "misurato in"
    STRUTTURE  ||--o{ MISURE : "riferito a"
    COMUNI     ||--o{ STRUTTURE : "situata in"
    STRUTTURE  ||..o{ ATTESE_PNLA : "cod_istituto"

    INDICATORI {
        int cod_indicatore PK
        string descrizione
        string tipo "volume, tasso, info_agg"
        string unita_analisi "ospedale oppure asl"
        double valore_riferimento
    }
    MISURE {
        int cod_indicatore FK
        int cod_agenas FK
        double valore
        double valore_italia
        string anno "2025"
    }
    STRUTTURE {
        int cod_agenas PK "chiave del portale"
        string cod_istituto "codice ministeriale"
        string nome
        double lat
        double lon
        string telefono_prenotazioni
        string link_cup
        string link_prenotazioni "link diretto; spesso diverso dal CUP"
    }
    COMUNI {
        string cod_comune PK "ISTAT"
        double lat
        double lon
    }
    ATTESE_PNLA {
        string struttura "codice, spesso locale"
        string prestazione
        string classe_tempo
        int prenotazioni
    }
```

Due cose da leggere in questo schema. Il join interno passa da **`cod_agenas`**, la chiave del portale; **`cod_istituto`** è il codice ministeriale, ed è l'unico aggancio possibile verso la PNLA — tratteggiato perché regge solo per le poche strutture che la PNLA identifica in quel modo. E i **comuni** non vengono da AGENAS: sono i centroidi dei limiti amministrativi ISTAT, perché nessuno dei due portali fornisce le coordinate dei comuni.

### Dalla domanda alla risposta

```mermaid
flowchart TD
    Q["«dove mi opero di<br/>protesi d'anca vicino a Bologna»"] --> C{"esiste un indicatore<br/>a unità ospedale?"}
    C -->|no, solo unità ASL| STOP["fermarsi e spiegare:<br/>quel dato misura i residenti,<br/>non dice dove ci si opera"]
    C -->|sì| P{"la prestazione<br/>è univoca?"}
    P -->|no| ALT["elencare le alternative"]
    P -->|sì| R["strutture entro 30 km<br/>allargando se sono poche"]
    R --> E["affiancare gli esiti<br/>col riferimento nazionale"]
    E --> A["telefono prenotazioni e CUP"]
    A --> OUT["risposta"]

    style STOP fill:#ffebee,stroke:#c62828
    style OUT fill:#e8f5e9,stroke:#2e7d32
```

Il ramo che si interrompe conta quanto quello che arriva in fondo: è la protezione contro l'errore peggiore che questi dati consentono, cioè indicare un'azienda territoriale come luogo dove farsi operare.

## Installazione

```bash
uv tool install git+https://github.com/aborruso/opentrovastrutture
```

Non serve altro: al primo comando i dati vengono scaricati da soli, una volta, in una decina di secondi.

Quei dati non arrivano dall'API di AGENAS ma dalle [release](https://github.com/aborruso/opentrovastrutture/releases) di questo repository, dove è pubblicato il risultato di un'estrazione già fatta: in Parquet l'intero dataset sta in poco più di due megabyte. L'estrazione completa richiede circa mezz'ora e un migliaio di richieste al server di AGENAS, e non ha senso moltiplicare quel carico per ogni installazione.

Per passare a una versione nuova dei dati: `opentrovastrutture sync`. Per aggiornare la CLI: `uv tool upgrade opentrovastrutture`. Per sapere quale versione è installata: `opentrovastrutture --version`.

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

Altri comandi: `strutture` (tutte quelle che erogano una prestazione, per volume), `distretti`, `territoriale` (RSA, hospice, consultori, SerD), `copertura` (quanto variano i dati di contatto sul territorio), `regioni`, `esporta`, `agent-context`.

### Nomi delle regioni

I comandi con `--regione` accettano forme abbreviate e piccoli refusi: `--regione emilia`, `--regione "emilia romagna"` e `--regione EMILIA-ROMAGNA` sono la stessa cosa. Se quanto scritto corrisponde a più regioni la CLI esce con 1 elencandole, invece di sceglierne una.

```bash
opentrovastrutture regioni
```

Serve anche a un'altra cosa: la PNLA usa grafie proprie — `EMILIA ROMAGNA` senza trattino, `VALLE DAOSTA` senza apostrofo, `PROV. AUTON. TRENTO` abbreviato — e la colonna `nome_pnla` le dichiara, per chi interroga quel cruscotto per conto suo.

### Copertura dei dati di contatto

`copertura` misura quanto varia la pubblicazione dei dati di contatto sul territorio nazionale: per ogni regione (o provincia, con `--regione`) mostra la quota di strutture con telefono di prenotazione, CUP regionale, link alle liste di attesa, coordinate e PEC.

```bash
opentrovastrutture copertura                    # una riga per regione
opentrovastrutture copertura --regione sicilia  # dettaglio per provincia
opentrovastrutture -o csv copertura             # per l'elaborazione
```

Non è un dato di navigazione ma di qualità: rende verificabile la disparità — quanti ospedali per regione si possono davvero contattare per prenotare. È il numero su cui chiedere alle Regioni di aprire i dati.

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
