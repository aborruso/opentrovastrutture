"""Il vocabolario delle regioni.

Il difetto che ha originato questo modulo: `attese --regione "emilia-romagna"`
tornava a mani vuote perché la PNLA scrive «EMILIA ROMAGNA» senza trattino. Un
elenco vuoto con uscita 0 si legge come «nessun dato per questa regione», che è
falso — lo stesso errore di lettura che la CLI evita altrove.
"""

import pytest

from opentrovastrutture import regioni as reg


def test_l_elenco_canonico_e_quello_del_database(con):
    """Se una nuova estrazione rinomina una regione, questo test deve rompersi.

    Senza, il vocabolario resterebbe allineato solo per fortuna e i filtri
    tornerebbero a fallire in silenzio.
    """
    nel_db = {r[0] for r in con.execute(
        "select distinct regione from strutture where regione is not null").fetchall()}
    assert nel_db == set(reg.CANONICHE)


@pytest.mark.parametrize("scritto,atteso", [
    ("EMILIA-ROMAGNA", "EMILIA-ROMAGNA"),          # forma canonica
    ("emilia-romagna", "EMILIA-ROMAGNA"),          # minuscolo
    ("EMILIA ROMAGNA", "EMILIA-ROMAGNA"),          # grafia PNLA, senza trattino
    ("emilia", "EMILIA-ROMAGNA"),                  # prefisso: funzionava già, non deve regredire
    ("valle d'aosta", "VALLE D'AOSTA"),
    ("VALLE DAOSTA", "VALLE D'AOSTA"),             # nella PNLA l'apostrofo non c'è
    ("aosta", "VALLE D'AOSTA"),                    # sottostringa
    ("trento", "PROVINCIA AUTONOMA TRENTO"),
    ("friuli", "FRIULI-VENEZIA GIULIA"),
    ("sicila", "SICILIA"),                         # refuso: è qui che serve la somiglianza
    ("lombardi", "LOMBARDIA"),
])
def test_risolve_le_forme_d_uso(scritto, atteso):
    assert reg.risolvi(scritto) == atteso


def test_piu_corrispondenze_sono_un_errore_non_una_scelta_arbitraria():
    """«provincia autonoma» sono due: sceglierne una a caso darebbe dati sbagliati."""
    with pytest.raises(reg.RegioneAmbigua) as e:
        reg.risolvi("provincia autonoma")
    assert set(e.value.candidati) == {"PROVINCIA AUTONOMA BOLZANO", "PROVINCIA AUTONOMA TRENTO"}


def test_nome_inesistente_propone_i_vicini():
    with pytest.raises(reg.RegioneSconosciuta) as e:
        reg.risolvi("marte")
    assert e.value.vicine


def test_la_grafia_pnla_e_quella_accertata_sul_cruscotto():
    """Verificate interrogando la PNLA, non dedotte: una regola «trattino
    diventa spazio» sbaglierebbe tre di questi cinque casi."""
    assert reg.pnla("EMILIA-ROMAGNA") == "EMILIA ROMAGNA"
    assert reg.pnla("FRIULI-VENEZIA GIULIA") == "FRIULI VENEZIA GIULIA"
    assert reg.pnla("VALLE D'AOSTA") == "VALLE DAOSTA"
    assert reg.pnla("PROVINCIA AUTONOMA BOLZANO") == "PROV. AUTON. BOLZANO"
    assert reg.pnla("PROVINCIA AUTONOMA TRENTO") == "PROV. AUTON. TRENTO"
    assert reg.pnla("SICILIA") == "SICILIA"


def test_i_suggerimenti_non_si_ripetono():
    """Le province autonome hanno due chiavi, perché la PNLA le abbrevia in
    «PROV. AUTON.»: senza deduplicare la stessa regione compariva due volte fra
    i suggerimenti, occupando il posto di un'alternativa vera."""
    with pytest.raises(reg.RegioneSconosciuta) as e:
        reg.risolvi("provinc auton bolzan")
    assert len(e.value.vicine) == len(set(e.value.vicine))
