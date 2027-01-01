#!/usr/bin/env python3
"""Estrazione dell'intero contenuto dell'API agenas/v1 di trovastrutture.agenas.it.

Idempotente: i file già presenti non vengono riscaricati, così un'estrazione
interrotta riprende da dove si era fermata.
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://trovastrutture.agenas.it"
API = f"{BASE}/wp-json/agenas/v1"
UA = "ondata-trovastrutture-research (open data, https://www.ondata.it)"
DELAY = 0.15


MACROAREE_ITA = {"PNE", "Assistenza Territoriale", "Reti Clinico Assistenziali"}


def get(url, timeout=180):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def get_json(url, **kw):
    return json.loads(get(url, **kw))


def cached(path: Path, url, timeout=180):
    """Scarica url in path se non già presente. Ritorna il JSON."""
    if path.exists() and path.stat().st_size > 0:
        return json.loads(path.read_text())
    data = get(url, timeout=timeout)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    time.sleep(DELAY)
    return json.loads(data)


def log(*a):
    print(*a, flush=True)


def macroaree(RAW: Path):
    """Tutte le macroaree, su tutte le pagine."""
    out, page, total_page = [], 1, 1
    while page <= total_page:
        d = cached(RAW / f"macroaree_p{page}.json", f"{API}/api-data-macroaree?page={page}")
        total_page = d.get("total_page", 1)
        out += d["data"]
        page += 1
    return out


def parole_chiave(aree, RAW: Path):
    """Estrae i term dai link /mappa?term=... nelle pagine macroarea italiane."""
    terms = {}
    pages = RAW / "pagine_macroaree"
    pages.mkdir(parents=True, exist_ok=True)
    for a in aree:
        if a["tipologia"] not in MACROAREE_ITA:
            continue
        f = pages / f"{a['post_name']}.html"
        if not f.exists():
            try:
                f.write_bytes(get(f"{BASE}/macroaree/{a['post_name']}/"))
            except Exception as e:
                log(f"  ! pagina {a['post_name']}: {e}")
                continue
            time.sleep(DELAY)
        for m in re.findall(r"mappa\?term=([^\"'<>]+?)(?:&(?:amp;)?pid=|[\"'])", f.read_text(errors="ignore")):
            terms.setdefault(html.unescape(m).strip(), []).append(a["ID"])
    return terms


def estrai(RAW: Path):
    RAW.mkdir(parents=True, exist_ok=True)

    log("[1/6] macroaree")
    aree = macroaree(RAW)
    (RAW / "macroaree.json").write_text(json.dumps(aree, ensure_ascii=False, indent=1))
    log(f"      {len(aree)} macroaree")

    log("[2/6] parole chiave dalle pagine macroarea")
    terms = parole_chiave(aree, RAW)
    (RAW / "terms.json").write_text(json.dumps(terms, ensure_ascii=False, indent=1))
    log(f"      {len(terms)} parole chiave")
    if not terms:
        # le pagine rispondono ma senza i link alla mappa (successo il 2026-12-01):
        # senza parole chiave non c'è catalogo, e proseguire fallisce più avanti
        # con un errore che non dice il perché
        raise RuntimeError(
            "nessuna parola chiave nelle pagine delle macroaree: il portale non risponde "
            f"come previsto. Prima di riprovare, cancellare {RAW / 'pagine_macroaree'}")

    log("[3/6] catalogo indicatori")
    ind, kmap = {}, {}
    cat = RAW / "indicatori.json"
    if cat.exists():
        ind = json.loads(cat.read_text())
        kmap = json.loads((RAW / "keyword_map.json").read_text())
        log(f"      riuso catalogo esistente: {len(ind)} indicatori")
    else:
        for t in sorted(terms):
            try:
                d = get_json(f"{API}/api-list-indicatori?term={urllib.parse.quote(t)}&lang=ita")
            except Exception as e:
                log(f"  ! list-indicatori {t}: {e}")
                continue
            kmap[t] = [x["cod_indicatore"] for x in d]
            for x in d:
                ind[x["cod_indicatore"]] = x
            time.sleep(DELAY)
        cat.write_text(json.dumps(ind, ensure_ascii=False, indent=1))
        (RAW / "keyword_map.json").write_text(json.dumps(kmap, ensure_ascii=False, indent=1))
    log(f"      {len(ind)} indicatori distinti")

    log("[4/6] dati per indicatore")
    agenas = set()
    for i, c in enumerate(sorted(ind, key=int), 1):
        try:
            d = cached(RAW / "indicatori" / f"{c}.json", f"{API}/api-data-indicatore?term={c}")
        except Exception as e:
            log(f"  ! indicatore {c}: {e}")
            continue
        for r in (d.get("data") or []):
            agenas.add(r["cod_agenas"])
        if i % 50 == 0:
            log(f"      {i}/{len(ind)}  strutture viste: {len(agenas)}")
    log(f"      fatto. {len(agenas)} cod_agenas distinti")

    log("[5/6] anagrafica strutture")
    for i, a in enumerate(sorted(agenas, key=int), 1):
        try:
            cached(RAW / "strutture" / f"{a}.json", f"{API}/api-data-struttura?term={a}")
        except Exception as e:
            log(f"  ! struttura {a}: {e}")
        if i % 200 == 0:
            log(f"      {i}/{len(agenas)}")

    log("[6/6] dataset interi (distretti, territoriale, autocomplete)")
    for name, url, timeout in [
        ("distretti.json", f"{API}/api-data-distretti", 300),
        ("territoriale.json", f"{API}/api-data-territoriale", 900),
        ("autocomplete.json", f"{API}/autocomplete?q=", 300),
    ]:
        p = RAW / name
        if p.exists() and p.stat().st_size > 0:
            log(f"      {name} già presente ({p.stat().st_size/1e6:.1f} MB)")
            continue
        try:
            p.write_bytes(get(url, timeout=timeout))
            log(f"      {name}: {p.stat().st_size/1e6:.1f} MB")
        except Exception as e:
            log(f"  ! {name}: {e}")
        time.sleep(DELAY)

    log("estrazione completata")
    return RAW


# --- centroidi dei comuni ---------------------------------------------------
# Le coordinate dei comuni non esistono nell'API di AGENAS: l'autocomplete non
# le ha e i distretti le hanno solo per sé. Servono per le ricerche "entro N km"
# e si ricavano dai limiti amministrativi ISTAT.
ISTAT_LIMITI = "https://www.istat.it/storage/cartografia/confini_amministrativi/generalizzati/2025/Limiti01012025_g.zip"
ISTAT_SHP = "Com01012025_g/Com01012025_g_WGS84.shp"


def centroidi_comuni(geo: Path):
    """Scarica i limiti ISTAT e ne calcola i centroidi in EPSG:4326."""
    import zipfile

    import duckdb

    geo.mkdir(parents=True, exist_ok=True)
    out = geo / "comuni_centroidi.parquet"
    if out.exists() and out.stat().st_size > 0:
        log(f"      centroidi già presenti ({out.stat().st_size / 1e3:.0f} KB)")
        return out

    zip_path = geo / "Limiti_ISTAT.zip"
    if not zip_path.exists():
        # l'ISTAT rifiuta le richieste senza un User-Agent da browser
        req = urllib.request.Request(ISTAT_LIMITI, headers={"User-Agent": "Mozilla/5.0"})
        zip_path.write_bytes(urllib.request.urlopen(req, timeout=600).read())
    if not (geo / ISTAT_SHP).exists():
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(geo)

    con = duckdb.connect()
    con.execute("install spatial; load spatial;")
    con.execute(f"""
        copy (
            select PRO_COM_T as cod_comune, COMUNE as comune, COD_REG as cod_regione,
                   st_x(st_transform(st_centroid(geom), 'EPSG:32632', 'EPSG:4326', always_xy := true)) as lon,
                   st_y(st_transform(st_centroid(geom), 'EPSG:32632', 'EPSG:4326', always_xy := true)) as lat
            from st_read('{geo / ISTAT_SHP}')
        ) to '{out}' (format parquet)
    """)
    n = con.execute(f"select count(*) from read_parquet('{out}')").fetchone()[0]
    log(f"      {n} centroidi comunali")
    return out


# --- sentinella -------------------------------------------------------------
# Un'estrazione completa costa mezz'ora e circa 1.400 richieste ad AGENAS,
# mentre i dati cambiano di rado (il PNE esce una volta l'anno). Invece di
# riestrarre tutto a cadenza fissa, si controlla con una decina di richieste se
# qualcosa è cambiato, e solo allora si riestrae.
SENTINELLA_TERMINI = ["anca protesi", "tumore mammella", "parto cesareo", "ictus", "infarto"]
SENTINELLA_INDICATORI = ["124", "107", "131"]


def impronta_fonte() -> dict:
    """Impronta leggera della fonte: ~10 richieste invece di 1.400."""
    import hashlib

    stato: dict = {}
    d = get_json(f"{API}/api-data-macroaree?page=1")
    stato["macroaree_totali"] = d.get("total")

    indicatori = {}
    for t in SENTINELLA_TERMINI:
        try:
            lista = get_json(f"{API}/api-list-indicatori?term={urllib.parse.quote(t)}&lang=ita")
        except Exception as e:
            log(f"  ! sentinella {t}: {e}")
            continue
        indicatori[t] = sorted(x["cod_indicatore"] for x in lista)
        time.sleep(DELAY)
    stato["indicatori_per_termine"] = indicatori

    misure = {}
    for c in SENTINELLA_INDICATORI:
        try:
            dati = get_json(f"{API}/api-data-indicatore?term={c}")
        except Exception as e:
            log(f"  ! sentinella indicatore {c}: {e}")
            continue
        righe = dati.get("data") or []
        h = hashlib.sha256()
        for r in sorted(righe, key=lambda x: (x.get("cod_agenas") or "", x.get("cod_istituto") or "")):
            h.update(f"{r.get('cod_agenas')}|{r.get('cod_istituto')}|{r.get('valore_ind')}|{r.get('anno')}".encode())
        misure[c] = {"righe": len(righe), "sha256": h.hexdigest()[:16]}
        time.sleep(DELAY)
    stato["misure_campione"] = misure
    return stato
