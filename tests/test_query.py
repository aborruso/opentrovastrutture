"""L'ordine dei risultati è ripetibile: `--limit` non esclude strutture a caso."""

import duckdb

from opentrovastrutture import query as q


def test_ordine_per_distanza_esatta_poi_codice():
    """Distanze uguali una volta arrotondate: prima la più vicina, poi il codice."""
    con = duckdb.connect()
    con.execute("""
        create table strutture as
        select cod_agenas, '' as cod_istituto, '' as nome, '' as comune, '' as provincia, '' as regione,
               '' as telefono_prenotazioni, true as is_pubblico, '' as indirizzo, '' as link_cup,
               '' as link_prenotazioni, lat, 11.0 as lon
        from (values (1, 44.0002), (9, 44.0001), (7, 44.0001)) t(cod_agenas, lat)
    """)
    con.execute("""
        create table misure as
        select 124 as cod_indicatore, cod_agenas, '' as cod_istituto, 1.0 as valore, 1.0 as valore_italia
        from strutture
    """)
    righe, _ = q.strutture_vicine(con, 124, 44.0, 11.0)
    assert [r[0] for r in righe] == [7, 9, 1]
    assert len({r[6] for r in righe}) == 1  # stessi km arrotondati
