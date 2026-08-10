"""Tempi di attesa dalla Piattaforma Nazionale Liste di Attesa (AGENAS).

La PNLA pubblica i propri dati soltanto dentro un cruscotto Power BI incorporato
nel Portale della Trasparenza: nessun file scaricabile, nessuna API documentata.
Il cruscotto è però pubblicato in modalità "publish to web", quindi il suo
backend risponde in forma anonima alle stesse richieste che fa il browser di
chiunque apra la pagina. Questo modulo compone quelle richieste.

È un appoggio fragile per costruzione: dipende da identificativi che AGENAS può
cambiare ripubblicando il report. Per questo nulla è cablato — token, chiave,
modello e report vengono riletti ogni volta dalla pagina pubblica.
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import urllib.request
from dataclasses import dataclass

PAGINA = "https://www.portaletrasparenzaservizisanitari.it/pnla/"
UA = "Mozilla/5.0 (compatible; opentrovastrutture)"

# nomi dei campi nel modello, così come sono (refusi compresi)
TABELLA = "sad_pngla_etl VLD"
CAMPI = {
    "struttura": "struttapp",
    "regione": "des_regione",
    "prestazione": "desc_prestazione",
    "classe_tempo": "Classe_Tempo_appuntamento-contatto",
}
MISURA = "CONTEGGIO_CAMPO_VOLUMI"


class PnlaNonDisponibile(RuntimeError):
    """Il cruscotto è cambiato o non è raggiungibile."""


@dataclass
class Contesto:
    host: str
    chiave: str
    modello: int
    dataset: str
    report: str


def _leggi(url: str, dati: bytes | None = None, headers: dict | None = None, timeout: int = 60) -> bytes:
    """GET o POST, decomprimendo la risposta: il servizio comprime comunque,
    anche quando si chiede una codifica di identità."""
    req = urllib.request.Request(url, data=dati, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        corpo = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            corpo = gzip.decompress(corpo)
    return corpo


def contesto() -> Contesto:
    """Ricava dalla pagina pubblica tutto ciò che serve a interrogare il report."""
    try:
        pagina = _leggi(PAGINA).decode("utf-8", "ignore")
        token = re.search(r"powerbi\.com/view\?r=([A-Za-z0-9%_-]+)", pagina).group(1)
        conf = json.loads(base64.b64decode(token + "=" * (-len(token) % 4)))
        chiave = conf["k"]

        vista = _leggi(f"https://app.powerbi.com/view?r={token}").decode("utf-8", "ignore")
        redirect = re.search(r"https://([a-z0-9.-]+analysis\.windows\.net)", vista).group(1)
        host = "https://" + redirect.replace("-redirect.", "-api.")

        me = json.loads(_leggi(
            f"{host}/public/reports/{chiave}/modelsAndExploration?preferReadOnlySession=true",
            headers={"X-PowerBI-ResourceKey": chiave, "Accept-Encoding": "gzip"},
        ))
        return Contesto(
            host=host,
            chiave=chiave,
            modello=me["models"][0]["id"],
            dataset=me["models"][0]["dbName"],
            report=me["exploration"]["report"]["objectId"],
        )
    except Exception as e:
        raise PnlaNonDisponibile(
            "impossibile leggere il cruscotto PNLA: la pagina pubblica potrebbe essere "
            f"cambiata ({type(e).__name__})"
        ) from e


def _colonna(prop: str, nome: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": prop}, "Name": nome}


def _contiene(prop: str, valore: str) -> dict:
    return {"Condition": {"Contains": {
        "Left": {"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": prop}},
        "Right": {"Literal": {"Value": f"'{valore}'"}},
    }}}


def interroga(ctx: Contesto, regione=None, prestazione=None, struttura=None, limite=200):
    """Restituisce (colonne, righe) con la distribuzione delle attese."""
    select = [_colonna(CAMPI[k], k) for k in ("struttura", "regione", "prestazione", "classe_tempo")]
    select.append({"Measure": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": MISURA},
                   "Name": "prenotazioni"})

    where = []
    for prop, valore in ((CAMPI["regione"], regione), (CAMPI["prestazione"], prestazione),
                         (CAMPI["struttura"], struttura)):
        if valore:
            where.append(_contiene(prop, valore.upper()))

    query: dict = {"Version": 2, "From": [{"Name": "s", "Entity": TABELLA, "Type": 0}], "Select": select}
    if where:
        query["Where"] = where

    corpo = {"version": "1.0.0", "queries": [{
        "Query": {"Commands": [{"SemanticQueryDataShapeCommand": {
            "Query": query,
            "Binding": {"Primary": {"Groupings": [{"Projections": list(range(len(select)))}]},
                        "DataReduction": {"DataVolume": 3, "Primary": {"Window": {"Count": int(limite)}}},
                        "Version": 1},
        }}]},
        "QueryId": "",
        "ApplicationContext": {"DatasetId": ctx.dataset, "Sources": [{"ReportId": ctx.report}]},
    }], "cancelQueries": [], "modelId": ctx.modello}

    risposta = json.loads(_leggi(
        f"{ctx.host}/public/reports/querydata?synchronous=true",
        dati=json.dumps(corpo).encode(),
        headers={"X-PowerBI-ResourceKey": ctx.chiave,
                 "Content-Type": "application/json;charset=UTF-8",
                 "Accept-Encoding": "gzip"},
    ))
    ds = risposta["results"][0]["result"]["data"]["dsr"]["DS"][0]
    nomi = ["struttura", "regione", "prestazione", "classe_tempo", "prenotazioni"]
    return nomi, decodifica(ds)


def decodifica(ds: dict) -> list[list]:
    """Ricostruisce le righe dal formato compattato di Power BI.

    Il servizio non spedisce una riga per riga: i valori ripetuti stanno in
    dizionari e le righe li referenziano per indice, con due maschere di bit —
    `R` dice quali colonne ripetono il valore della riga precedente, `Ø` quali
    sono nulle. In `C` compaiono solo le colonne che non ricadono in nessuno
    dei due casi.
    """
    dizionari = ds.get("ValueDicts", {})
    grezze = ds["PH"][0]["DM0"]
    if not grezze:
        return []
    schema = grezze[0]["S"]
    dizionario_di = [c.get("DN") for c in schema]
    n = len(schema)

    righe, precedente = [], [None] * n
    for r in grezze:
        valori, ripetute, nulle = r.get("C", []), r.get("R", 0), r.get("Ø", 0)
        corrente, k = [], 0
        for i in range(n):
            if ripetute & (1 << i):
                corrente.append(precedente[i])
            elif nulle & (1 << i):
                corrente.append(None)
            else:
                v = valori[k] if k < len(valori) else None
                k += 1
                dn = dizionario_di[i]
                if dn and isinstance(v, int) and dn in dizionari:
                    voci = dizionari[dn]
                    v = voci[v] if v < len(voci) else v
                corrente.append(v.strip() if isinstance(v, str) else v)
        righe.append(corrente)
        precedente = corrente
    return righe
