# Il cruscotto della Piattaforma Nazionale Liste di Attesa

La PNLA è istituita presso AGENAS dall'art. 1 della legge 29 luglio 2024, n. 107, e pubblicata dal 26 giugno 2025 sul Portale della Trasparenza. Le Linee guida adottate con decreto del Ministro della salute del 17 febbraio 2025 stabiliscono che la Piattaforma monitora i tempi di attesa e **la disponibilità delle agende**, e che fra i destinatari dei suoi servizi ci sono «cittadini e associazioni», che «potranno accedere in maniera trasparente a dati in tempo reale».

I dati sono pubblicati **soltanto** dentro un cruscotto Power BI incorporato in <https://www.portaletrasparenzaservizisanitari.it/pnla/>: nessun file scaricabile, nessuna API documentata, nessun dataset su dati.gov.it.

Il cruscotto è però pubblicato in modalità *publish to web*, quindi il suo backend risponde in forma anonima alle stesse richieste che fa il browser di qualunque visitatore. Il modulo `opentrovastrutture/pnla.py` le compone.

## Come è fatto

| | |
|---|---|
| Modello | `sad_pngla_etl VLD` — SAD è la piattaforma di acquisizione che AGENAS cita nelle Linee guida per la raccolta mensile dalle Regioni |
| Campi referenziati | 116, fra colonne di dati e misure calcolate dal report |
| Pagine del report | 44, molte più di quelle raggiungibili dal cruscotto pubblico |

Nulla va cablato: token, chiave, identificativo del modello e del report si rileggono a ogni chiamata dalla pagina pubblica, così una ripubblicazione non rompe il client in silenzio.

Il servizio risponde **a finestre**: il parametro che sembra un limite dimensiona in realtà il numero di righe restituite. Su una regione grande una finestra piccola lascia fuori la maggior parte delle strutture, facendo sembrare assente un dato che c'è — in Sicilia si passa da 4 strutture con 100 righe a 366 con 30.000.

## Tre difetti che rendono i dati poco riutilizzabili

**1. Le strutture non hanno un nome.** I campi che dovrebbero contenere la denominazione — `desc_struttpd`, `struttpd` — sono **sempre nulli**. L'unico identificativo è un codice numerico. Chi consulta il cruscotto legge `000015` e non ha modo di sapere di quale ospedale si tratti.

**2. Il codice struttura non ha un formato unico.** Nella stessa regione convivono codici ministeriali (HSP) e progressivi locali: in Emilia-Romagna si trovano sia `080960` (Istituto Ortopedico Rizzoli, codice ministeriale) sia `000015` e `000108` (progressivi). Interrogando con finestre piccole si vedono solo i progressivi, perché arrivano per primi nell'ordinamento — è un errore facile da commettere e porta a concludere che il codice ministeriale non ci sia.

**3. I progressivi locali non sono univoci a livello nazionale.** `000100` compare sia in Emilia-Romagna sia in Puglia, riferito a due strutture diverse.

Il risultato è che il collegamento con l'anagrafica delle strutture riesce solo per le strutture identificate con il codice ministeriale, e solo se si interroga con una finestra abbastanza ampia da raggiungerle.

## Quanto le due fonti si sovrappongono

Misurato con finestre da 30.000 righe, confrontando i codici struttura della PNLA con i `cod_istituto` delle strutture di Trova Strutture:

| Regione | Strutture PNLA | Strutture Trova Strutture | In comune |
|---|---:|---:|---:|
| Emilia-Romagna | 155 | 89 | 5 |
| Sicilia | 366 | 132 | 2 |
| Puglia | 157 | 63 | 0 |

La sovrapposizione è minima non perché manchino i dati, ma perché **i due insiemi sono diversi**: la PNLA censisce le strutture che erogano visite ed esami specialistici — ambulatori, poliambulatori, case della salute — mentre Trova Strutture censisce gli ospedali che eseguono procedure. Chi cerca i tempi di attesa dell'ospedale dove si opererà, nella grande maggioranza dei casi non li troverà, e non è un difetto dello strumento.

## Cosa contiene, e cosa no

Contiene la **distribuzione delle prenotazioni per classe di giorni di attesa**, per struttura, prestazione, regione e classe di priorità. Riguarda la **specialistica ambulatoriale**: 14 prime visite e 22 esami diagnostici, non le procedure ospedaliere.

Non contiene la **prima data disponibile**: quella si sa solo dal CUP.

Non espone nulla sulla **disponibilità e sullo stato delle agende**, che pure le Linee guida collocano fra le finalità della Piattaforma — e la chiusura non giustificata delle agende è vietata dall'art. 1, comma 282, della legge 23 dicembre 2005, n. 266.

## Attenzione nel calcolare indicatori

Sommare le classi di tempo fino a una soglia unica e presentarla come «quota garantita» è scorretto: il Piano nazionale fissa tempi diversi per classe di priorità — 10 giorni per le brevi, 30 per le differibili, 120 per le programmate — e il dato contiene la classe. Una prestazione programmata a 45 giorni è nei tempi, ma un taglio a 30 giorni la conta come fuori.
