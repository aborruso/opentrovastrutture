"""Layer di interrogazione sul database locale. Nessun output: solo dati."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

DB_ENV = "OPENTROVASTRUTTURE_DB"


def percorso_db() -> Path:
    if env := os.environ.get(DB_ENV):
        return Path(env)
    locale = Path.cwd() / "data" / "out" / "trovastrutture.duckdb"
    if locale.exists():
        return locale
    return Path.home() / ".local" / "share" / "opentrovastrutture" / "trovastrutture.duckdb"


def connetti(db: Path | None = None) -> duckdb.DuckDBPyConnection:
    p = db or percorso_db()
    if not p.exists():
        raise FileNotFoundError(
            f"database non trovato in {p}\n"
            f"eseguire prima: opentrovastrutture sync   (oppure indicare {DB_ENV})"
        )
    return duckdb.connect(str(p), read_only=True)


# distanza in km fra due punti, senza dipendenze geospaziali
HAVERSINE = """
    6371 * 2 * asin(sqrt(
        pow(sin(radians({lat2} - {lat1}) / 2), 2) +
        cos(radians({lat1})) * cos(radians({lat2})) *
        pow(sin(radians({lon2} - {lon1}) / 2), 2)
    ))
"""


def cerca_indicatori(con, testo: str, unita: str | None = "ospedale", tipo: str | None = None,
                     con_info_agg: bool = False):
    """Indicatori che contengono tutte le parole di `testo`, in qualunque ordine.

    La ricerca per sottostringa non basta: chi cerca "protesi anca" deve trovare
    "Protesi di anca".
    """
    filtri: list[str] = []
    params: list[str] = []
    for token in testo.lower().split():
        filtri.append("(lower(descrizione) like ? or lower(parola_chiave) like ?)")
        params += [f"%{token}%", f"%{token}%"]
    if not filtri:
        filtri.append("1=1")
    if unita:
        filtri.append("unita_analisi = ?")
        params.append(unita)
    if tipo:
        filtri.append("tipo = ?")
        params.append(tipo)
    elif not con_info_agg:
        # gli info_agg descrivono le reti cliniche, non misurano nulla: sono
        # metà del catalogo e comparirebbero in cima a ogni ricerca
        filtri.append("tipo <> 'info_agg'")
    return con.execute(f"""
        select cod_indicatore, descrizione, tipo, unita_analisi, n_strutture,
               anno, valore_riferimento, direzione_desiderata, fonte, parola_chiave
        from indicatori
        where {' and '.join(filtri)}
        order by n_strutture desc, cod_indicatore
    """, params).fetchall(), _colonne(con)


def _colonne(con) -> list[str]:
    return [d[0] for d in con.description]


def strutture_per_indicatore(con, cod_indicatore: int, regione=None, provincia=None,
                             solo_pubbliche=False, limit=None):
    filtri, params = ["m.cod_indicatore = ?"], [cod_indicatore]
    if regione:
        filtri.append("lower(s.regione) like ?")
        params.append(f"%{regione.lower()}%")
    if provincia:
        filtri.append("lower(s.provincia) like ?")
        params.append(f"%{provincia.lower()}%")
    if solo_pubbliche:
        filtri.append("s.is_pubblico")
    sql = f"""
        select s.cod_agenas, s.cod_istituto, s.nome, s.tipo, s.comune, s.provincia, s.regione,
               m.valore, m.valore_italia, s.is_pubblico, s.indirizzo,
               s.telefono_prenotazioni, s.link_cup, s.lat, s.lon
        from misure m join strutture s using (cod_agenas)
        where {' and '.join(filtri)}
        order by m.valore desc nulls last
    """
    if limit:
        sql += f" limit {int(limit)}"
    return con.execute(sql, params).fetchall(), _colonne(con)


def risolvi_comune(con, nome: str):
    """Comune → (codice, nome, lat, lon). Codice ISTAT, poi nome esatto, poi parziale.

    Accettare il codice serve a sciogliere le omonimie senza lasciare senza uscita
    chi (o cosa) sta pilotando la CLI.
    """
    if nome.isdigit():
        codice = nome.zfill(6)
        r = con.execute("""
            select cod_comune, comune, lat, lon from comuni where cod_comune = ?
        """, [codice]).fetchall()
        if r:
            return r
    r = con.execute("""
        select cod_comune, comune, lat, lon from comuni
        where lower(comune) = lower(?)
    """, [nome]).fetchall()
    if r:
        return r
    return con.execute("""
        select cod_comune, comune, lat, lon from comuni
        where lower(comune) like lower(?) order by length(comune) limit 10
    """, [f"%{nome}%"]).fetchall()


def strutture_vicine(con, cod_indicatore: int, lat: float, lon: float,
                     entro_km: float = 50, solo_pubbliche=False, limit=None):
    dist = HAVERSINE.format(lat1=lat, lon1=lon, lat2="s.lat", lon2="s.lon")
    filtri = ["m.cod_indicatore = ?", "s.lat is not null"]
    if solo_pubbliche:
        filtri.append("s.is_pubblico")
    sql = f"""
        select s.cod_agenas, s.cod_istituto, s.nome, s.comune, s.provincia, s.regione,
               round({dist}, 1) as km, s.telefono_prenotazioni, m.valore, m.valore_italia,
               s.is_pubblico, s.indirizzo, s.link_cup, s.link_prenotazioni
        from misure m join strutture s using (cod_agenas)
        where {' and '.join(filtri)} and {dist} <= {float(entro_km)}
        order by {dist}, s.cod_agenas, m.cod_istituto
    """
    if limit:
        sql += f" limit {int(limit)}"
    return con.execute(sql, [cod_indicatore]).fetchall(), _colonne(con)


def scheda_struttura(con, cod_agenas: int):
    r = con.execute("select * from strutture where cod_agenas = ?", [cod_agenas]).fetchall()
    return r, _colonne(con)


def prestazioni_di_struttura(con, cod_agenas: int, limit=None):
    sql = """
        select i.cod_indicatore, i.descrizione, i.tipo, m.valore, m.valore_italia, i.unita_analisi
        from misure m join indicatori i using (cod_indicatore)
        where m.cod_agenas = ? and i.unita_analisi = 'ospedale'
        -- prima ciò che ha un valore misurato, poi le informazioni aggiuntive
        order by (m.valore is null), i.tipo, m.valore desc
    """
    if limit:
        sql += f" limit {int(limit)}"
    return con.execute(sql, [cod_agenas]).fetchall(), _colonne(con)


def distretti(con, comune=None, regione=None):
    filtri, params = ["1=1"], []
    if comune:
        filtri.append("lower(distretto) like ? or lower(indirizzo) like ?")
        params += [f"%{comune.lower()}%", f"%{comune.lower()}%"]
    if regione:
        filtri.append("lower(regione) like ?")
        params.append(f"%{regione.lower()}%")
    return con.execute(f"""
        select regione, asl, distretto, indirizzo, popolazione, lat, lon
        from distretti where {' and '.join(filtri)} order by regione, asl, distretto
    """, params).fetchall(), _colonne(con)


def territoriale(con, tipo=None, regione=None, comune=None, limit=None):
    filtri, params = ["1=1"], []
    if tipo:
        # "hospice" o "consultorio" stanno in assistenza_erogata, non in
        # tipo_struttura (che distingue solo residenziale/semiresidenziale/altro)
        filtri.append("(lower(tipo_struttura) like ? or lower(assistenza_erogata) like ?"
                      " or lower(macroarea) like ? or lower(parola_chiave) like ?)")
        params += [f"%{tipo.lower()}%"] * 4
    for campo, valore in (("regione", regione), ("comune", comune)):
        if valore:
            filtri.append(f"lower({campo}) like ?")
            params.append(f"%{valore.lower()}%")
    sql = f"""
        select struttura, tipo_struttura, assistenza_erogata, rapporto_ssn,
               comune, provincia, regione, indirizzo, telefono, email, lat, lon
        from territoriale where {' and '.join(filtri)}
        order by regione, comune, struttura
    """
    if limit:
        sql += f" limit {int(limit)}"
    return con.execute(sql, params).fetchall(), _colonne(con)


def tipi_territoriali(con):
    return con.execute("""
        select tipo_struttura, count(*) as n from territoriale
        group by 1 order by 2 desc
    """).fetchall(), _colonne(con)

def copertura(con, regione=None):
    """Quota di strutture con telefono di prenotazione, CUP, liste di attesa,
    coordinate e PEC, per regione o — con `regione` — per provincia.

    Misura quanto varia la pubblicazione dei dati di contatto sul
    territorio nazionale: è advocacy data-driven.
    """
    gruppo = "provincia" if regione else "regione"
    filtri = [f"{gruppo} is not null"]
    params: list = []
    if regione:
        filtri.append("lower(regione) like ?")
        params.append(f"%{regione.lower()}%")
    sql = f"""
        select {gruppo} as territorio,
               count(*)                                              as strutture,
               cast(round(avg(cast(telefono_prenotazioni is not null
                     and telefono_prenotazioni != '' as int)) * 100, 0) as int) as pct_telefono,
               cast(round(avg(cast(link_cup is not null
                     and link_cup != '' as int)) * 100, 0) as int)             as pct_cup,
               cast(round(avg(cast(link_liste_attesa is not null
                     and link_liste_attesa != '' as int)) * 100, 0) as int)     as pct_attese,
               cast(round(avg(cast(lat is not null
                     and lon is not null as int)) * 100, 0) as int)             as pct_coordinate,
               cast(round(avg(cast(pec is not null
                     and pec != '' as int)) * 100, 0) as int)                   as pct_pec
        from strutture
        where {' and '.join(filtri)}
        group by {gruppo}
        order by strutture desc, territorio
    """
    return con.execute(sql, params).fetchall(), _colonne(con)


def scegli_indicatore(con, testo: str):
    """L'indicatore migliore per rispondere a «dove mi opero di X».

    Si preferisce il volume — quante volte una struttura esegue la procedura —
    perché è la domanda a cui `dove` risponde; in mancanza si ripiega sul tasso.
    Gli `info_agg` sono esclusi sempre: descrivono le reti cliniche, non misurano
    nulla, e sono metà del catalogo.
    """
    righe, _ = cerca_indicatori(con, testo, unita="ospedale")
    utili = [r for r in righe if r[2] != "info_agg"]
    if not utili:
        return None, righe
    volumi = [r for r in utili if r[2] == "volume"]
    candidati = volumi or utili
    scelto = max(candidati, key=lambda r: r[4] or 0)
    # se restano prestazioni chiaramente diverse, la scelta non è ovvia
    parole = {r[9] for r in candidati}
    return scelto, (sorted(candidati, key=lambda r: -(r[4] or 0)) if len(parole) > 1 else [])


def esiti_per_struttura(con, parola_chiave: str, cod_volume: int):
    """Gli altri indicatori della stessa prestazione, per struttura.

    Una riga per (struttura, indicatore): il chiamante le raggruppa per
    struttura, così l'output può essere strutturato invece che una stringa.
    """
    return con.execute("""
        select m.cod_agenas, i.descrizione, m.valore, i.valore_riferimento
        from misure m join indicatori i using (cod_indicatore)
        where i.parola_chiave = ? and i.cod_indicatore <> ?
          and i.unita_analisi = 'ospedale' and i.tipo <> 'info_agg'
          and m.valore is not null
        order by m.cod_agenas, i.cod_indicatore
    """, [parola_chiave, cod_volume]).fetchall()
