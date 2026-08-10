"""Fixture comuni ai test.

I test girano sul database costruito dai dati pubblicati: due megabyte, pochi
secondi, quindi eseguibili anche in CI senza interrogare AGENAS.
"""

import pytest

from opentrovastrutture import query as q


@pytest.fixture(scope="session")
def con():
    """Connessione in sola lettura al database locale."""
    try:
        return q.connetti()
    except FileNotFoundError as e:
        pytest.skip(f"database non disponibile: {e}")


def conta(con, sql: str, *parametri) -> int:
    return con.execute(sql, list(parametri)).fetchone()[0]
