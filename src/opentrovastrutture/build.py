"""Normalizza i JSON grezzi dell'API agenas/v1 in un database DuckDB interrogabile.

Il campo critico prodotto qui è `unita_analisi`: dice se un indicatore misura
gli ospedali che erogano la prestazione o le ASL di residenza dei pazienti.
Non è deducibile dai metadati dell'indicatore, va ricavato risolvendo le sue
entità sull'anagrafica delle strutture.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

# Sotto questa quota di entità territoriali l'indicatore è considerato su ospedali,
# sopra la quota complementare è considerato su ASL. In mezzo resta "misto".
SOGLIA_ASL = 0.8
SOGLIA_OSPEDALE = 0.2


def _vuoto_e_null(col: str) -> str:
    """Le API restituiscono indifferentemente null e stringa vuota."""
    return f"nullif(trim({col}), '')"


def costruisci(raw: Path, db_path: Path, geo: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Costruisce il database a partire dai JSON in `raw`. Sovrascrive `db_path`."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    con.execute("install spatial; load spatial;")

    n = _vuoto_e_null

    # --- strutture: anagrafica, contatti, servizi -----------------------------
    con.execute(f"""
        create table strutture as
        select
            cod_agenas::int                       as cod_agenas,
            {n('cod_istituto')}                   as cod_istituto,
            {n('nome_azienda')}                   as nome,
            {n('tipo')}                           as tipo,
            {n('cod_tipo_istituto')}              as cod_tipo_istituto,
            is_pubblico::boolean                  as is_pubblico,
            {n('cod_regione')}                    as cod_regione,
            {n('des_regione')}                    as regione,
            {n('cod_provincia')}                  as cod_provincia,
            {n('des_provincia')}                  as provincia,
            {n('cod_comune')}                     as cod_comune,
            {n('comune')}                         as comune,
            {n('indirizzo')}                      as indirizzo,
            {n('cap')}                            as cap,
            try_cast({n('latitudine')} as double) as lat,
            try_cast({n('longitudine')} as double) as lon,
            {n('sito_web')}                       as sito_web,
            {n('telefono_centralino')}            as telefono_centralino,
            {n('prenotazione_visita_telefono')}   as telefono_prenotazioni,
            {n('prenotazione_visita_link')}       as link_prenotazioni,
            {n('link_pagina_web_prenotazioni')}   as link_cup,
            {n('link_pagina_web_liste_di_atte')}  as link_liste_attesa,
            {n('link_pagina_web_tempi_medi_er')}  as link_tempi_pronto_soccorso,
            {n('email')}                          as email,
            {n('pec')}                            as pec,
            {n('urp_telefono')}                   as urp_telefono,
            {n('urp_mail')}                       as urp_email,
            {n('carta_servizi')}                  as carta_servizi,
            {n('link_pagina_ritiro_referti')}     as link_referti,
            {n('intramoenia')}                    as intramoenia,
            {n('tempi_attesa_intramoenia')}       as tempi_attesa_intramoenia,
            {n('servizio_dialisi')}               as servizio_dialisi,
            {n('servizio_rianimazione')}          as servizio_rianimazione,
            {n('terapia_intensiva')}              as terapia_intensiva,
            {n('terapia_intensiva_neonatale')}    as terapia_intensiva_neonatale,
            {n('centro_trasfusionale')}           as centro_trasfusionale,
            {n('flg_vld')}                        as flg_vld
        from read_json('{raw}/strutture/*.json', union_by_name=true)
        -- 4 cod_agenas hanno due anagrafiche (codici ministeriali diversi, stessa
        -- struttura): si tiene la variante più descrittiva. Il join con le misure
        -- resta su cod_agenas, che è la chiave usata dal portale stesso
        qualify row_number() over (
            partition by cod_agenas
            order by length(coalesce(nome_azienda, '') || coalesce(indirizzo, '')) desc
        ) = 1
    """)

    # --- misure: una riga per (indicatore, struttura) -------------------------
    con.execute(f"""
        create table misure as
        select
            regexp_extract(filename, '(\\d+)\\.json$', 1)::int as cod_indicatore,
            d.cod_agenas::int                        as cod_agenas,
            {n('d.cod_istituto')}                    as cod_istituto,
            try_cast({n('d.valore_ind')} as double)  as valore,
            try_cast({n('d.valore_ind2')} as double) as valore2,
            try_cast({n('d.valore_ind_ita')} as double) as valore_italia,
            try_cast({n('d.valore_ind_p_m')} as double) as valore_p_m,
            {n('d.anno')}                            as anno,
            try_cast(d.flg_pub_priv as int)          as flg_pub_priv
        from (
            select filename, unnest(data) as d
            from read_json('{raw}/indicatori/*.json', union_by_name=true, filename=true)
            where data is not null
        )
        -- doppioni nel dato di origine: stessa struttura ripetuta nello stesso
        -- indicatore. Si tiene la riga con il valore valorizzato
        qualify row_number() over (
            partition by cod_indicatore, cod_agenas, cod_istituto
            order by (valore is null), valore desc
        ) = 1
    """)

    # --- strutture presenti negli indicatori ma assenti dall'anagrafica -------
    # api-data-struttura restituisce [] per 27 cod_agenas che compaiono comunque
    # nei dati degli indicatori. Si ricostruisce il minimo indispensabile da lì,
    # per non perdere le loro misure. Sono prive di contatti.
    con.execute(f"""
        insert into strutture (cod_agenas, cod_istituto, nome, cod_regione, regione,
                               cod_provincia, provincia, cod_comune, comune, indirizzo, cap,
                               lat, lon, is_pubblico)
        select distinct on (d.cod_agenas::int)
            d.cod_agenas::int, {n('d.cod_istituto')}, {n('d.nome_azienda')},
            {n('d.cod_regione')}, {n('d.des_regione')},
            {n('d.cod_provincia')}, {n('d.des_provincia')},
            {n('d.cod_comune')}, {n('d.comune')}, {n('d.indirizzo')}, {n('d.cap')},
            try_cast({n('d.latitudine')} as double), try_cast({n('d.longitudine')} as double),
            d.flg_pub_priv = 1
        from (select unnest(data) as d
              from read_json('{raw}/indicatori/*.json', union_by_name=true)
              where data is not null) t
        where d.cod_agenas::int not in (select cod_agenas from strutture)
    """)
    con.execute("alter table strutture add column ha_anagrafica boolean default true")
    con.execute("""
        update strutture set ha_anagrafica = false
        where sito_web is null and pec is null and tipo is null
    """)

    # --- indicatori: metadati + unità di analisi calcolata --------------------
    con.execute(f"""
        create table indicatori as
        with meta as (
            select
                unnest(map_values(j))                as v
            from (select json(content)::map(varchar, json) as j
                  from read_text('{raw}/indicatori.json'))
        ),
        base as (
            select
                (v->>'cod_indicatore')::int       as cod_indicatore,
                v->>'des_indicatore'              as descrizione,
                v->>'des_tipo_indicatore'         as tipo,
                v->>'anno'                        as anno,
                v->>'fonte'                       as fonte,
                v->>'indicazione_tasso'           as direzione_desiderata,
                try_cast(v->>'valore_riferimento' as double) as valore_riferimento,
                v->>'parola_chiave'               as parola_chiave
            from meta
        ),
        unita as (
            select
                m.cod_indicatore,
                count(*)                                             as n_entita,
                count(*) filter (where s.tipo = 'Azienda Territoriale') as n_asl,
                count(*) filter (where s.is_pubblico)                as n_pubbliche
            from misure m join strutture s using (cod_agenas)
            group by 1
        )
        select
            b.*,
            coalesce(u.n_entita, 0) as n_strutture,
            u.n_pubbliche,
            case
                when u.n_entita is null or u.n_entita = 0 then 'senza_dati'
                when u.n_asl::double / u.n_entita >= {SOGLIA_ASL} then 'asl'
                when u.n_asl::double / u.n_entita <= {SOGLIA_OSPEDALE} then 'ospedale'
                else 'misto'
            end as unita_analisi
        from base b left join unita u using (cod_indicatore)
    """)

    # --- parole chiave e macroaree -------------------------------------------
    con.execute(f"""
        create table macroaree as
        select
            (v->>'ID')::int      as pid,
            v->>'post_name'      as slug,
            v->>'post_title'     as titolo,
            v->>'tipologia'      as tipologia,
            v->>'descrizione'    as descrizione
        from (select unnest(json(content)::json[]) as v from read_text('{raw}/macroaree.json'))
    """)
    con.execute(f"""
        create table parole_chiave as
        select
            k.key                            as parola_chiave,
            unnest(k.value::int[])           as pid
        from (
            select unnest(map_entries(json(content)::map(varchar, json))) as k
            from read_text('{raw}/terms.json')
        )
    """)

    # --- distretti sanitari ---------------------------------------------------
    con.execute(f"""
        create table distretti as
        select
            {n('d.cod_regione')}   as cod_regione,
            {n('d.regione')}       as regione,
            {n('d.denominazione_asl')}       as asl,
            {n('d.denominazione_distretto')} as distretto,
            {n('d.cod_distretto')}           as cod_distretto,
            {n('d.indirizzo_direzione_distretto')} as indirizzo,
            try_cast({n('d.coord_lat')} as double) as lat,
            try_cast({n('d.coord_lon')} as double) as lon,
            try_cast(d.popolazione as int)   as popolazione
        from (select unnest(data) as d
              from read_json('{raw}/distretti.json', maximum_object_size=200000000))
    """)

    # --- assistenza territoriale (RSA, hospice, consultori, SerD, ...) --------
    con.execute(f"""
        create table territoriale as
        select
            {n('d.anno')}                as anno,
            {n('d.des_regione')}         as regione,
            {n('d.des_azienda')}         as azienda,
            {n('d.cod_struttura_ter')}   as cod_struttura,
            {n('d.des_struttura_ter')}   as struttura,
            {n('d.tipo_struttura')}      as tipo_struttura,
            {n('d.des_tipo_rapporto_ssn')} as rapporto_ssn,
            {n('d.des_tipo_assistenza_erogata')} as assistenza_erogata,
            {n('d.parola_chiave')}       as parola_chiave,
            {n('d.des_macroarea')}       as macroarea,
            {n('d.indirizzo')}           as indirizzo,
            {n('d.cap')}                 as cap,
            {n('d.des_comune')}          as comune,
            {n('d.cod_comune')}          as cod_comune,
            {n('d.des_provincia')}       as provincia,
            {n('d.telefono')}            as telefono,
            {n('d.e_mail')}              as email,
            {n('d.sito_web')}            as sito_web,
            try_cast({n('d.latitudine')} as double)  as lat,
            try_cast({n('d.longitudine')} as double) as lon
        from (select unnest(data) as d
              from read_json('{raw}/territoriale.json', maximum_object_size=200000000))
    """)

    # --- comuni: centroidi ISTAT, per le ricerche "vicino a" ------------------
    if geo and (geo / "comuni_centroidi.parquet").exists():
        con.execute(f"""
            create table comuni as
            select cod_comune, comune, cod_regione::varchar as cod_regione, lat, lon
            from read_parquet('{geo}/comuni_centroidi.parquet')
        """)
    else:
        con.execute("""create table comuni (cod_comune varchar, comune varchar,
                       cod_regione varchar, lat double, lon double)""")

    return con


def riepilogo(con: duckdb.DuckDBPyConnection) -> list[tuple[str, int]]:
    tabelle = ["strutture", "misure", "indicatori", "macroaree", "parole_chiave",
               "distretti", "territoriale", "comuni"]
    return [(t, con.execute(f"select count(*) from {t}").fetchone()[0]) for t in tabelle]
