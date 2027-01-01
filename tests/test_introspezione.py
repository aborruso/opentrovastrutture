"""La CLI si descrive da sola: `agent-context` non deve divergere dai comandi.

Questi test non usano il database: un agente deve potersi orientare prima di
aver scaricato i dati.
"""

import json
import tomllib
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from opentrovastrutture import cli, dati

RADICE = typer.main.get_command(cli.app)
COMANDI = list(RADICE.commands)


@pytest.fixture(autouse=True)
def _senza_dati(tmp_path, monkeypatch):
    def vietato(*a, **k):
        raise AssertionError("agent-context non deve usare la rete")
    monkeypatch.setenv("OPENTROVASTRUTTURE_DB", str(tmp_path / "assente.duckdb"))
    monkeypatch.setattr("urllib.request.urlopen", vietato)


def esegui(*argomenti):
    return CliRunner().invoke(cli.app, list(argomenti))


def test_contesto_completo_senza_database_ne_rete():
    r = esegui("agent-context")
    assert r.exit_code == 0
    ctx = json.loads(r.stdout)
    assert [c["comando"] for c in ctx["comandi"]] == COMANDI
    assert ctx["conteggi"] is None and ctx["anno_riferimento"] is None


def test_gli_effetti_coprono_tutti_i_comandi():
    assert set(cli.EFFETTI) == set(COMANDI)


@pytest.mark.parametrize("nome", COMANDI)
def test_un_comando_solo_con_le_opzioni_del_suo_help(nome):
    ctx = json.loads(esegui("agent-context", nome).stdout)
    aiuto = esegui(nome, "--help").stdout
    assert ctx["comando"] == nome and "comandi" not in ctx
    for p in ctx["parametri"]:
        assert p["nome"] in aiuto
        assert p["descrizione"], f"{nome} {p['nome']} senza descrizione"


def test_indice_leggero():
    ctx = json.loads(esegui("agent-context", "--indice").stdout)
    assert list(ctx["comandi"]) == COMANDI


def test_comando_sconosciuto_e_un_errore():
    r = esegui("agent-context", "inesistente")
    assert r.exit_code == 2
    assert r.stdout == ""


def test_help_principale_orienta_e_non_tronca():
    aiuto = esegui("--help").stdout
    assert "agent-context" in aiuto and "Da dove partire" in aiuto
    assert "..." not in aiuto.split("Commands:")[1]


def test_versione():
    attesa = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["version"]
    assert esegui("--version").stdout.strip() == f"opentrovastrutture {attesa}"


def test_sync_riscarica_e_aggiorna_il_database_in_uso(tmp_path, monkeypatch):
    """Con i file già presenti `sync` non scaricava nulla: i dati restavano vecchi."""
    chiamate = {}
    monkeypatch.setattr(dati, "scarica_pubblicati", lambda log, forza=False: chiamate.update(forza=forza) or tmp_path)
    monkeypatch.setattr(cli, "_da_parquet", lambda cartella, db: chiamate.update(db=db))
    assert esegui("sync").exit_code == 0
    assert chiamate == {"forza": True, "db": tmp_path / "assente.duckdb"}
