"""Le proprietà dei dati su cui si regge tutto il resto.

Il rischio di questo progetto non è nel codice ma nei dati: una nuova
estrazione può rompere in silenzio una di queste proprietà, e nessuno se ne
accorgerebbe finché qualcuno non riceve un consiglio sbagliato. Ogni test qui
protegge un'affermazione che lo strumento fa all'utente.
"""

from conftest import conta

# valori noti al 10 agosto 2026, usati come soglie minime: servono a far fallire
# un'estrazione parziale, non a fissare il numero esatto
ATTESI = {"strutture": 1197, "misure": 87546, "indicatori": 412, "comuni": 7896}


def test_nessuna_misura_orfana(con):
    """Ogni misura deve agganciarsi a una struttura.

    Il join corretto è su cod_agenas: usare cod_istituto lascia 39.000 righe
    orfane, perché negli indicatori quel codice porta due cifre in più per lo
    stabilimento.
    """
    orfane = conta(con, """
        select count(*) from misure m
        left join strutture s using (cod_agenas)
        where s.cod_agenas is null
    """)
    assert orfane == 0


def test_nessun_duplicato(con):
    """La deduplicazione della build deve reggere.

    L'API restituisce 194 combinazioni ripetute: se il `qualify` sparisce, una
    struttura comparirebbe due volte nella stessa ricerca.
    """
    assert conta(con, """
        select count(*) from (
            select 1 from misure group by cod_indicatore, cod_agenas, cod_istituto
            having count(*) > 1)
    """) == 0
    assert conta(con, """
        select count(*) from (select 1 from strutture group by cod_agenas having count(*) > 1)
    """) == 0


def test_unita_analisi_coerente_con_le_entita(con):
    """Un indicatore marcato `ospedale` non può avere quasi solo ASL, e viceversa.

    È il campo che impedisce di suggerire un'azienda territoriale come luogo
    dove farsi operare: se si sfalda, lo strumento diventa pericoloso.
    """
    incoerenti = con.execute("""
        with quota as (
            select i.cod_indicatore, i.unita_analisi,
                   count(*) filter (where s.tipo = 'Azienda Territoriale')::double / count(*) as asl
            from indicatori i join misure m using (cod_indicatore)
            join strutture s using (cod_agenas)
            where i.unita_analisi in ('ospedale', 'asl')
            group by 1, 2
        )
        select cod_indicatore, unita_analisi, round(asl, 2) from quota
        where (unita_analisi = 'ospedale' and asl > 0.2)
           or (unita_analisi = 'asl' and asl < 0.8)
    """).fetchall()
    assert incoerenti == [], f"indicatori con unità incoerente: {incoerenti}"


def test_i_due_casi_noti(con):
    """124 è su ospedali, 160 su ASL: la coppia che rende evidente la trappola.

    Sono entrambi di tipo `volume`, quindi il tipo non basta a distinguerli.
    L'unità di un indicatore può cambiare da un'edizione del PNE all'altra: il 138
    era su ASL nell'edizione 2025 ed è su ospedali nella 2026.
    """
    unita = dict(con.execute(
        "select cod_indicatore, unita_analisi from indicatori where cod_indicatore in (124, 160)"
    ).fetchall())
    assert unita[124] == "ospedale"
    assert unita[160] == "asl"


def test_coordinate_dentro_l_italia(con):
    """Latitudine e longitudine non devono essere scambiate né fuori scala."""
    for tabella in ("strutture", "distretti", "territoriale", "comuni"):
        fuori = conta(con, f"""
            select count(*) from {tabella}
            where lat is not null and lon is not null
              and (lat not between 35 and 48 or lon not between 6 and 19)
        """)
        assert fuori == 0, f"{tabella}: {fuori} coordinate fuori dall'Italia"


def test_copertura_minima(con):
    """Un'estrazione parziale non deve passare inosservata."""
    for tabella, atteso in ATTESI.items():
        n = conta(con, f"select count(*) from {tabella}")
        assert n >= atteso * 0.95, f"{tabella}: {n} righe, attese almeno {atteso}"


def test_ogni_ospedale_ha_cup_e_sito(con):
    """La promessa «come si contatta» si regge su questi due campi."""
    senza = conta(con, """
        select count(*) from strutture
        where tipo is not null and tipo <> 'Azienda Territoriale'
          and (link_cup is null or sito_web is null)
    """)
    assert senza == 0, f"{senza} ospedali senza CUP o sito web"


def test_gli_indicatori_hanno_una_unita(con):
    """Nessun indicatore con dati può restare senza unità di analisi."""
    assert conta(con, """
        select count(*) from indicatori
        where n_strutture > 0 and unita_analisi not in ('ospedale', 'asl', 'misto')
    """) == 0
