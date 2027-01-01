"""Il comportamento della CLI: cosa risponde, con quale codice, su quale flusso.

Due proprietà contano più delle altre e sono verificate qui: che i dati escano
su stdout e gli avvisi su stderr — altrimenti una pipeline con `jq` si rompe al
primo avviso — e che gli indicatori a unità ASL non arrivino mai all'utente
senza la spiegazione che li accompagna.
"""

import json

import pytest
from typer.testing import CliRunner

from opentrovastrutture import query as q
from opentrovastrutture.cli import app

runner = CliRunner()


@pytest.fixture(scope="module", autouse=True)
def _serve_il_database():
    try:
        q.connetti()
    except FileNotFoundError as e:
        pytest.skip(f"database non disponibile: {e}")


def esegui(*argomenti):
    return runner.invoke(app, list(argomenti))


def test_cerca_restituisce_le_colonne_attese():
    r = esegui("-o", "json", "cerca", "protesi anca")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert righe, "nessun indicatore per una prestazione che esiste"
    assert {"cod_indicatore", "descrizione", "tipo", "unita_analisi"} <= set(righe[0])


def test_cerca_solo_asl_esce_con_uno():
    """Il trapianto di fegato è misurato per ASL: va segnalato come errore, non
    come assenza di dati — un agente che vede `[]` con exit 0 concluderebbe
    che nessun ospedale lo esegue. Stdout resta JSON valido: l'uscita diversa
    da zero non deve rompere una pipeline con jq."""
    r = esegui("-o", "json", "cerca", "trapianto di fegato")
    assert r.exit_code == 1
    assert json.loads(r.stdout) == []
    assert "ASL" in r.output


def test_cerca_mostra_gli_asl_se_richiesti_esplicitamente():
    r = esegui("-o", "json", "cerca", "trapianto di fegato", "--unita", "asl")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert righe
    assert {riga["unita_analisi"] for riga in righe} == {"asl"}


def test_dove_risponde_con_esiti_e_contatti():
    r = esegui("-o", "json", "dove", "protesi anca", "--da", "Bologna", "--limit", "3")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert righe
    prima = righe[0]
    assert prima["valore"] > 0
    assert {"km", "esiti", "telefono_prenotazioni", "link_cup"} <= set(prima)
    assert righe == sorted(righe, key=lambda x: x["km"]), "non ordinate per distanza"


def test_dove_esiti_strutturati_in_json():
    """Gli esiti in JSON sono una lista di oggetti, non una stringa: un agente
    deve poterli filtrare e ordinare."""
    r = esegui("-o", "json", "dove", "protesi anca", "--da", "Bologna", "--limit", "5")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert all(isinstance(riga["esiti"], list) for riga in righe)
    con_esiti = [riga["esiti"] for riga in righe if riga["esiti"]]
    assert con_esiti, "nessuna struttura con esiti: la struttura del dato è cambiata"
    assert {"descrizione", "valore", "riferimento"} <= set(con_esiti[0][0])


def test_esiti_vuoti_non_diventano_parentesi_quadre():
    """In tabella e in CSV una lista vuota va resa come cella vuota: `[]` è la
    lista Python che affiora, e chi legge non sa cosa significhi."""
    from opentrovastrutture.cli import _per_display

    assert _per_display([]) == ""
    assert _per_display([{"descrizione": "x", "valore": 1.0, "riferimento": None}]) == "x: 1.0"


def test_agent_context_descrive_i_campi():
    """agent-context deve permettere a un agente di leggere l'output senza
    dover consultare README o skill fuori dalla CLI."""
    r = esegui("-o", "json", "agent-context")
    assert r.exit_code == 0
    ctx = json.loads(r.stdout)
    assert ctx["versione_schema"] == 6
    assert "PNE (edizione" in ctx["anno_riferimento"]
    assert "valore" in ctx["campi"] and "valore_italia" in ctx["campi"]
    assert "pct_telefono" in ctx["campi"] and "territorio" in ctx["campi"]
    assert "link_prenotazioni" in ctx["campi"]
    assert any("direzione_desiderata" in regola for regola in ctx["regole_lettura"])
    # i tre codici di uscita sono un contratto: vanno dichiarati dove l'agente li cerca
    assert set(ctx["codici_uscita"]) == {"0", "1", "2", "10"}


def test_dove_si_ferma_se_la_prestazione_e_misurata_per_asl():
    """Il caso che protegge dall'errore peggiore: mandare qualcuno in una ASL."""
    r = esegui("dove", "trapianto di fegato", "--da", "Bologna")
    assert r.exit_code == 1
    assert "ASL" in r.output


def test_dove_elenca_le_alternative_se_ambiguo():
    r = esegui("dove", "tumore", "--da", "Bologna")
    assert r.exit_code == 1
    assert "diverse" in r.output.lower() or "possibili" in r.output.lower()


def test_stdout_resta_json_valido_anche_con_avvisi():
    """Un avviso su stdout romperebbe qualunque pipeline con jq."""
    r = esegui("-o", "json", "strutture", "62", "--limit", "2")  # indicatore ASL: avvisa
    assert r.exit_code == 0
    json.loads(r.stdout)  # solleva se stdout è inquinato


def test_indicatore_inesistente_esce_con_uno():
    """Vale per entrambi i comandi che prendono un codice: un elenco vuoto con
    uscita 0 si legge come «nessuna struttura», non come «codice sbagliato»."""
    assert esegui("strutture", "999999").exit_code == 1
    assert esegui("vicino", "Bologna", "-i", "999999").exit_code == 1


def test_comune_ambiguo_esce_con_uno():
    r = esegui("dove", "protesi anca", "--da", "San Giorgio")
    assert r.exit_code == 1
    assert "ambiguo" in r.output.lower()


def test_comune_risolto_per_codice_istat():
    r = esegui("-o", "json", "dove", "protesi anca", "--da", "037006", "--limit", "1")
    assert r.exit_code == 0
    assert json.loads(r.stdout)


def test_dati_non_scaricabili_escono_con_due(monkeypatch, tmp_path):
    """Se il database manca la CLI lo scarica; se anche il download fallisce,
    deve dirlo con chiarezza e uscire con 2, non con una traccia di stack."""
    from opentrovastrutture import dati

    monkeypatch.setenv(q.DB_ENV, str(tmp_path / "assente.duckdb"))
    monkeypatch.setattr(dati, "scarica_pubblicati",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("rete non raggiungibile")))
    r = esegui("-o", "json", "cerca", "protesi anca")
    assert r.exit_code == 2
    assert "sync" in r.output


def test_struttura_inesistente_esce_con_uno():
    assert esegui("struttura", "999999").exit_code == 1


def test_copertura_restituisce_le_colonne_attese():
    """copertura misura quanto varia la pubblicazione dei dati di contatto:
    un agente deve poter leggere le percentuali senza ambiguità."""
    r = esegui("-o", "json", "copertura")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert len(righe) > 0
    assert {"territorio", "strutture", "pct_telefono", "pct_cup",
            "pct_attese", "pct_coordinate", "pct_pec"} <= set(righe[0])


def test_copertura_percentuali_nel_range():
    r = esegui("-o", "json", "copertura")
    righe = json.loads(r.stdout)
    for riga in righe:
        for campo in ("pct_telefono", "pct_cup", "pct_attese",
                      "pct_coordinate", "pct_pec"):
            assert 0 <= riga[campo] <= 100, f"{campo}={riga[campo]} fuori range"


def test_copertura_region_passa_a_provincia():
    """Senza --regione raggruppa per regione; con --regione per provincia."""
    r = esegui("-o", "json", "copertura", "--regione", "sicilia")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert len(righe) > 0
    province = {riga["territorio"] for riga in righe}
    assert "PALERMO" in province


def test_dove_avvisa_che_il_calendario_puo_essere_bloccato():
    """Trovare la struttura non basta: la disponibilità si verifica dal CUP o
    al telefono. L'avviso va su stderr, senza inquinare stdout (JSON valido)."""
    r = esegui("-o", "json", "dove", "protesi anca", "--da", "Bologna", "--limit", "2")
    assert r.exit_code == 0
    json.loads(r.stdout)  # solleva se stdout è inquinato
    assert "non se oggi c'è posto" in r.stderr
    assert "CUP" in r.stderr


def test_vicino_espone_il_link_di_prenotazione_diretto():
    """vicino deve restituire link_prenotazioni (diretto della struttura),
    non solo link_cup (portale regionale): in ~600 casi puntano a pagine diverse."""
    r = esegui("-o", "json", "vicino", "Bologna", "-i", "124", "--entro", "50", "--limit", "5")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert righe
    assert {"link_cup", "link_prenotazioni"} <= set(righe[0])


def test_regioni_elenca_i_nomi_standard():
    """L'elenco di riferimento per chi non sa come si scrive una regione."""
    r = esegui("-o", "json", "regioni")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert len(righe) == 21
    assert {"regione", "nome_pnla", "n_strutture"} <= set(righe[0])
    emilia = next(x for x in righe if x["regione"] == "EMILIA-ROMAGNA")
    assert emilia["nome_pnla"] == "EMILIA ROMAGNA"


def test_regione_scritta_in_altro_modo_filtra_lo_stesso():
    """Prima, una grafia diversa restituiva zero righe senza dire perché."""
    canonica = esegui("-o", "json", "copertura", "--regione", "EMILIA-ROMAGNA")
    variante = esegui("-o", "json", "copertura", "--regione", "emilia romagna")
    assert canonica.exit_code == variante.exit_code == 0
    assert json.loads(canonica.stdout) == json.loads(variante.stdout)


def test_regione_ambigua_esce_con_uno():
    """Due province autonome: sceglierne una a caso darebbe dati sbagliati."""
    r = esegui("copertura", "--regione", "provincia autonoma")
    assert r.exit_code == 1
    assert "BOLZANO" in r.output and "TRENTO" in r.output


def test_regione_inesistente_esce_con_uno():
    r = esegui("copertura", "--regione", "marte")
    assert r.exit_code == 1


def test_esporta_scrive_tutto_con_le_coordinate_giuste(tmp_path):
    """Il GeoJSON vuole (longitudine, latitudine): invertite, l'Italia finisce in Africa."""
    r = esegui("esporta", "--in", str(tmp_path))
    assert r.exit_code == 0, r.output
    for nome in ("strutture", "territoriale", "distretti"):
        assert (tmp_path / f"{nome}.parquet").exists() and (tmp_path / f"{nome}.csv").exists()
        punti = json.loads((tmp_path / f"{nome}.geojson").read_text())["features"]
        assert punti
        lon, lat = punti[0]["geometry"]["coordinates"]
        assert 6 <= lon <= 19 and 35 <= lat <= 48
    assert (tmp_path / "README.md").exists()
