"""Scarico dei dati già estratti e pubblicati come asset di release.

Estrarre tutto dall'API di AGENAS richiede circa mezz'ora e un migliaio di
richieste al loro server: non ha senso farlo pagare a ogni persona che installa
lo strumento, né moltiplicare quel carico per il numero di installazioni.
L'estrazione la si fa una volta sola e se ne pubblica il risultato: in Parquet
l'intero dataset sta in meno di due megabyte.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

BASE = "https://github.com/aborruso/opentrovastrutture/releases/latest/download"

TABELLE = ["strutture", "misure", "indicatori", "macroaree", "parole_chiave",
           "distretti", "territoriale", "comuni"]

UA = "opentrovastrutture"


def cartella_dati() -> Path:
    return Path.home() / ".local" / "share" / "opentrovastrutture" / "dati"


def scarica_pubblicati(log=print, base: str = BASE, forza: bool = False) -> Path:
    """Scarica i Parquet pubblicati. Ritorna la cartella che li contiene."""
    dest = cartella_dati()
    dest.mkdir(parents=True, exist_ok=True)
    log(f"[dim]scarico i dati pubblicati da {base}[/dim]")
    for t in TABELLE:
        f = dest / f"{t}.parquet"
        if f.exists() and f.stat().st_size > 0 and not forza:
            continue
        req = urllib.request.Request(f"{base}/{t}.parquet", headers={"User-Agent": UA})
        f.write_bytes(urllib.request.urlopen(req, timeout=180).read())
    totale = sum(f.stat().st_size for f in dest.glob("*.parquet"))
    log(f"[dim]{len(TABELLE)} tabelle, {totale / 1e6:.1f} MB[/dim]")
    return dest


def impronta(cartella: Path) -> dict:
    """Impronta del contenuto dei Parquet, per capire se i dati sono cambiati.

    Non si confrontano i byte dei file: due Parquet scritti in momenti diversi
    dagli stessi dati possono differire (metadati, compressione, ordine delle
    righe). Si confronta il contenuto, ordinato in modo deterministico.
    """
    import duckdb

    con = duckdb.connect()
    out = {}
    for t in TABELLE:
        f = cartella / f"{t}.parquet"
        if not f.exists():
            continue
        righe = con.execute(
            f"select * from read_parquet('{f}') order by all"
        ).fetchall()
        h = hashlib.sha256()
        for r in righe:
            h.update(repr(r).encode())
        out[t] = {"righe": len(righe), "sha256": h.hexdigest()[:16]}
    return out


def scrivi_manifesto(cartella: Path, note: dict | None = None) -> Path:
    m = {"tabelle": impronta(cartella)}
    if note:
        m.update(note)
    p = cartella / "MANIFESTO.json"
    p.write_text(json.dumps(m, ensure_ascii=False, indent=1))
    return p


def dati_cambiati(cartella: Path, base: str = BASE) -> bool:
    """Vero se i dati locali differiscono da quelli dell'ultima release."""
    try:
        req = urllib.request.Request(f"{base}/MANIFESTO.json", headers={"User-Agent": UA})
        remoto = json.loads(urllib.request.urlopen(req, timeout=60).read())
    except Exception:
        return True  # nessuna release pubblicata: c'è tutto da pubblicare
    return impronta(cartella) != remoto.get("tabelle")
