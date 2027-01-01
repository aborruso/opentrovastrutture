"""L'estrazione si ferma subito se il portale non risponde come previsto."""

import pytest

from opentrovastrutture import estrazione


def test_senza_parole_chiave_si_ferma(tmp_path, monkeypatch):
    """Pagine senza link alla mappa: errore chiaro, non un'estrazione vuota."""
    aree = [{"ID": 33, "post_name": "pne", "tipologia": "PNE"}]
    monkeypatch.setattr(estrazione, "macroaree", lambda RAW: aree)
    monkeypatch.setattr(estrazione, "get", lambda url, **kw: b"<html></html>")
    monkeypatch.setattr(estrazione, "DELAY", 0)
    with pytest.raises(RuntimeError, match="nessuna parola chiave"):
        estrazione.estrai(tmp_path)
