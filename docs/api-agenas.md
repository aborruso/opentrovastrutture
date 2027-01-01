# API `agenas/v1` di Trova Strutture

Documentazione ricostruita dell'API che alimenta <https://trovastrutture.agenas.it/>, il Portale della Trasparenza di AGENAS. **AGENAS non pubblica questa documentazione**: quanto segue è stato ricavato leggendo `wp-content/themes/trovastrutture/js/funzioni_mappa.js` e interrogando gli endpoint.

Base: `https://trovastrutture.agenas.it/wp-json/agenas/v1`

Tutti gli endpoint sono **GET pubblici**: nessuna autenticazione, nessun cookie, nessun token, nessun header speciale, nessun CSRF. `robots.txt` non pone restrizioni. Nessun rate limit rilevato; l'estrazione completa è stata comunque eseguita con 0,15 s di intervallo e User-Agent identificabile.

I parametri **non sono dichiarati** nello schema REST (`args` vuoti), quindi non sono introspezionabili: vanno conosciuti.

## Endpoint

### `/autocomplete`

| Parametro | Valore |
|---|---|
| `q` | testo da cercare; **se vuoto restituisce l'intero catalogo** |

Catalogo geografico: 8.472 voci fra regioni, province, comuni e aziende sanitarie.

```bash
curl -s 'https://trovastrutture.agenas.it/wp-json/agenas/v1/autocomplete?q=' | jq '.[0]'
# {"codice": "130", "descrizione": "ABRUZZO", "categoria": "regione"}
```

I codici dei comuni sono codici ISTAT (`001272` = Torino). Non ci sono coordinate.

### `/api-list-indicatori`

| Parametro | Valore |
|---|---|
| `term` | parola chiave della prestazione, es. `appendicectomia` |
| `lang` | `ita` o `eng`; traduce le etichette, **non** le parole chiave |

```bash
curl -s '…/api-list-indicatori?term=anca%20protesi&lang=ita' | jq '.[0]'
```

```json
{
  "cod_indicatore": "124",
  "des_indicatore": "Protesi di anca",
  "des_tipo_indicatore": "volume",
  "anno": "2025",
  "fonte": "PNE (edizione 2026)",
  "indicazione_tasso": null,
  "parola_chiave": "anca protesi",
  "valore_riferimento": null
}
```

Con `term` vuoto restituisce `[]`: non esiste un modo diretto per ottenere l'elenco completo degli indicatori. Le parole chiave valide si ricavano dai link `mappa?term=…` nelle pagine `/macroaree/<slug>/`. Solo in italiano: le parole chiave inglesi non trovano corrispondenza.

### `/api-data-indicatore`

| Parametro | Valore |
|---|---|
| `term` | `cod_indicatore` (numerico) |

È l'endpoint principale. Restituisce `{"data": [...], "spoke_hub_data": [...]}` con una riga per struttura:

```json
{
  "cod_agenas": "1729", "cod_istituto": "19097001",
  "nome_azienda": "DIPARTIMENTO RIZZOLI-SICILIA",
  "latitudine": "38.0789178", "longitudine": "13.512365",
  "des_regione": "SICILIA", "des_provincia": "PALERMO", "comune": "BAGHERIA",
  "indirizzo": "SS13 AL KM 246", "cap": "90011",
  "cod_indicatore": "124", "valore_ind": "416.00",
  "valore_ind_ita": null, "anno": "2024",
  "flg_anno_corrente": "1", "flg_pub_priv": 1
}
```

Senza `term` restituisce in chiaro l'errore del database:

```
"Errore nella connessione al database o nell'esecuzione delle query:
 SQLSTATE[22P02]: Invalid text representation: 7 ERROR: invalid input syntax for type numeric"
```

**Una sola riga per struttura, sempre dell'ultimo anno disponibile (2025 da gennaio 2027) e `flg_anno_corrente = 1`**: l'API non espone serie storiche.

### `/api-data-struttura`

| Parametro | Valore |
|---|---|
| `term` | `cod_agenas` |

Anagrafica completa: **83 campi**, molti più di quelli che il portale mostra. Fra i più utili:

| Campo | Contenuto |
|---|---|
| `nome_azienda`, `tipo`, `cod_tipo_istituto`, `is_pubblico` | identificazione e natura giuridica |
| `indirizzo`, `cap`, `comune`, `latitudine`, `longitudine` | localizzazione |
| `prenotazione_visita_telefono`, `prenotazione_visita_link` | **come prenotare** |
| `link_pagina_web_prenotazioni` | CUP regionale |
| `link_pagina_web_liste_di_atte` | pagina regionale di monitoraggio dei tempi di attesa (un URL, non i tempi) |
| `link_pagina_web_tempi_medi_er` | monitoraggio tempi pronto soccorso |
| `telefono_centralino`, `email`, `pec`, `urp_telefono`, `urp_mail` | contatti |
| `carta_servizi`, `link_pagina_ritiro_referti`, `cartelle_cliniche_documentazi` | servizi al cittadino |
| `servizio_dialisi`, `servizio_rianimazione`, `terapia_intensiva`, `centro_trasfusionale` | dotazioni |

**Dieci campi non sono mai valorizzati**, su nessuna delle 1.170 strutture: `intramoenia`, `tempi_attesa_intramoenia`, `apparecchiature_presenti`, `n_sale_operatorie`, `n_parti`, `centro_trapianti`, `donazione_sangue`, `struttura_convenzionata`, `scuola_in_ospedale`, `bus_navetta`. Lo schema li prevede, il dato non c'è: chi progetta un riuso su questi campi costruisce sul vuoto.

**Non esiste alcuna informazione su agende, calendari o sospensione delle prenotazioni.** Il campo `orario` è presente ma sempre vuoto. Trova Strutture dice dove si eroga una prestazione e con quali esiti, non quando è possibile prenotarla.

Diversi nomi di campo sono troncati a 29 caratteri (`link_pagina_web_liste_di_atte`, `cartelle_cliniche_documentazi`): sembra un limite di lunghezza delle colonne nel database di origine.

### `/api-data-distretti`

Nessun parametro. 568 distretti sanitari con ASL, indirizzo della direzione, coordinate, popolazione e link ai siti.

### `/api-data-macroaree`

| Parametro | Valore |
|---|---|
| `page` | pagina, 20 elementi ciascuna (`per_page` viene ignorato) |

58 macroaree (44 in italiano, 14 in inglese) su tre tipologie: `PNE`, `Assistenza Territoriale`, `Reti Clinico Assistenziali`. L'`ID` corrisponde al parametro `pid` negli URL della mappa. La rotta `/api-data-macroaree/{id}` dichiarata nello schema restituisce 404.

### `/api-data-territoriale`

Nessun parametro. **19 MB**, 11.738 strutture territoriali (residenziali, semiresidenziali, altro) con anno, azienda, tipo di rapporto con l'SSN, assistenza erogata, indirizzo, coordinate, **telefono ed email diretti**.

## Catena d'uso

```
macroarea (pid) → parola chiave (term) → api-list-indicatori → cod_indicatore
                → api-data-indicatore → strutture georeferenziate con valori
                → api-data-struttura (cod_agenas) → contatti e CUP
```

## Trappole

**1. L'unità di analisi cambia da indicatore a indicatore e non è dichiarata.** Alcuni indicatori sono calcolati sugli **ospedali** che erogano la prestazione, altri sulle **ASL di residenza** dei pazienti. Non è deducibile da `des_tipo_indicatore`: l'indicatore 160 è di tipo `volume` ma le sue 119 entità sono ASL, mentre l'indicatore 124 (`volume`) è su ospedali. Può anche cambiare da un'edizione all'altra: gli indicatori 138, 139, 140 e 141 (appendicectomie e tonsillectomie pediatriche) erano su ASL nel PNE 2025 e sono su ospedali nel PNE 2026. L'unico modo per saperlo è risolvere i `cod_agenas` sull'anagrafica e guardare il campo `tipo`. Confondere le due cose porta a suggerire un'ASL come luogo dove farsi operare.

**2. `cod_agenas` non è la chiave della struttura.** La chiave è `cod_istituto` (codice ministeriale). Negli indicatori `cod_istituto` ha due cifre in più, che identificano lo stabilimento (`01090601` = istituto `010906`, stabilimento `01`). Quattro `cod_agenas` restituiscono due anagrafiche distinte.

**3. Stringhe vuote al posto di null.** Molti campi contengono `""` invece di `null`: contare i valori "presenti" senza escluderle sovrastima la copertura (per `link_pagina_web_liste_di_atte`: 84 su 119 contando le stringhe vuote, 72 escludendole).

**4. 27 strutture citate negli indicatori non hanno anagrafica**: `api-data-struttura` restituisce `[]` per i loro `cod_agenas`, pur essendo presenti con nome e coordinate nei dati degli indicatori.

**5. Doppioni nel dato di origine.** Su 87.776 righe restituite dall'API, 194 combinazioni (indicatore, struttura, stabilimento) compaiono più volte, quasi sempre con valore identico; salgono a 207 se si ignora lo stabilimento. Nel database prodotto da questo progetto sono deduplicate: il conteggio riguarda l'API, non il dataset esportato.

**6. `indicazione_tasso` (la direzione desiderata) può essere sbagliata.** L'indicatore 640, «Frattura del collo del femore - intervento chirurgico < 48hh», è la percentuale di pazienti operati entro 48 ore: media nazionale 59,9% su 624 strutture, riferimento 60,49, e lo standard ministeriale chiede di stare **almeno al 60%**. Il campo dichiara però `sotto`. Il suo gemello, l'indicatore 42 («intervento chirurgico < 2gg»), dichiara correttamente `sopra` ma non ha misure associate. Chi usa il campo alla lettera classifica come peggiore della media un ospedale che opera l'85% dei pazienti entro 48 ore, cioè uno dei migliori. Su 412 indicatori, 290 hanno il campo nullo, 20 vuoto, 94 `sotto` e 8 `sopra`.

## Riproduzione

L'estrazione completa è nel modulo `opentrovastrutture.estrazione`, idempotente: i file già scaricati non vengono richiesti di nuovo, così un'estrazione interrotta riprende da dove si era fermata.

```bash
opentrovastrutture sync     # ~76 MB, circa mezz'ora
```

`sync` scarica anche i centroidi comunali dai limiti amministrativi ISTAT, che servono alle ricerche per distanza e che l'API di AGENAS non fornisce.
