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


def test_cerca_esclude_gli_indicatori_asl():
    """L'appendicectomia è misurata per ASL: non deve comparire fra i risultati."""
    r = esegui("-o", "json", "cerca", "appendicectomia")
    assert json.loads(r.stdout) == []


def test_dove_risponde_con_esiti_e_contatti():
    r = esegui("-o", "json", "dove", "protesi anca", "--da", "Bologna", "--limit", "3")
    assert r.exit_code == 0
    righe = json.loads(r.stdout)
    assert righe
    prima = righe[0]
    assert prima["valore"] > 0
    assert {"km", "esiti", "telefono_prenotazioni", "link_cup"} <= set(prima)
    assert righe == sorted(righe, key=lambda x: x["km"]), "non ordinate per distanza"


def test_dove_si_ferma_se_la_prestazione_e_misurata_per_asl():
    """Il caso che protegge dall'errore peggiore: mandare qualcuno in una ASL."""
    r = esegui("dove", "appendicectomia", "--da", "Bologna")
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
    assert esegui("strutture", "999999").exit_code == 1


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
