"""Il vocabolario delle regioni, e come riconoscerle da quello che scrive l'utente.

Le regioni compaiono con due grafie diverse: quella del database locale (che
viene da Trova Strutture) e quella del cruscotto PNLA. Non differiscono solo
per il trattino — nella PNLA la Valle d'Aosta perde l'apostrofo e le province
autonome sono abbreviate — quindi la corrispondenza è una tabella accertata
interrogando le due fonti, non una regola di conversione.
"""

from __future__ import annotations

import unicodedata
from difflib import SequenceMatcher

# nome canonico (come nel database) -> grafia PNLA, se diversa
_PNLA = {
    "EMILIA-ROMAGNA": "EMILIA ROMAGNA",
    "FRIULI-VENEZIA GIULIA": "FRIULI VENEZIA GIULIA",
    "VALLE D'AOSTA": "VALLE DAOSTA",
    "PROVINCIA AUTONOMA BOLZANO": "PROV. AUTON. BOLZANO",
    "PROVINCIA AUTONOMA TRENTO": "PROV. AUTON. TRENTO",
}

CANONICHE = (
    "ABRUZZO", "BASILICATA", "CALABRIA", "CAMPANIA", "EMILIA-ROMAGNA",
    "FRIULI-VENEZIA GIULIA", "LAZIO", "LIGURIA", "LOMBARDIA", "MARCHE",
    "MOLISE", "PIEMONTE", "PROVINCIA AUTONOMA BOLZANO",
    "PROVINCIA AUTONOMA TRENTO", "PUGLIA", "SARDEGNA", "SICILIA", "TOSCANA",
    "UMBRIA", "VALLE D'AOSTA", "VENETO",
)

SOGLIA = 0.9


class RegioneAmbigua(ValueError):
    """Più regioni corrispondono a quanto scritto."""

    def __init__(self, testo: str, candidati: list[str]):
        self.testo, self.candidati = testo, candidati
        super().__init__(f"«{testo}» corrisponde a più regioni: {', '.join(candidati)}")


class RegioneSconosciuta(ValueError):
    """Nessuna regione corrisponde."""

    def __init__(self, testo: str, vicine: list[str]):
        self.testo, self.vicine = testo, vicine
        super().__init__(f"«{testo}» non è una regione")


def _normalizza(testo: str) -> str:
    """Forma di confronto: senza accenti, senza apostrofi, separatori uniformati.

    L'apostrofo si toglie senza lasciare spazio perché la PNLA scrive
    «VALLE DAOSTA»: così quella grafia e «Valle d'Aosta» collassano sulla
    stessa chiave.
    """
    piatto = unicodedata.normalize("NFKD", testo.lower())
    piatto = "".join(c for c in piatto if not unicodedata.combining(c))
    piatto = piatto.replace("'", "").replace("’", "")
    piatto = "".join(c if c.isalnum() else " " for c in piatto)
    return " ".join(piatto.split())


_INDICE = {_normalizza(r): r for r in CANONICHE}
_INDICE.update({_normalizza(p): c for c, p in _PNLA.items()})


def pnla(canonica: str) -> str:
    """La grafia con cui il cruscotto PNLA chiama questa regione."""
    return _PNLA.get(canonica, canonica)


def risolvi(testo: str) -> str:
    """Il nome canonico della regione indicata, o un errore che elenca i candidati.

    Nell'ordine: forma esatta, prefisso, sottostringa, somiglianza. Le prime
    tre servono alle abbreviazioni d'uso comune («emilia», «aosta»), che la
    somiglianza da sola scarterebbe: «emilia» contro «EMILIA-ROMAGNA» vale
    0,60. La somiglianza copre i refusi.
    """
    cercato = _normalizza(testo)
    if not cercato:
        raise RegioneSconosciuta(testo, list(CANONICHE))

    if cercato in _INDICE:
        return _INDICE[cercato]

    for prova in (lambda k: k.startswith(cercato), lambda k: cercato in k):
        trovati = sorted({v for k, v in _INDICE.items() if prova(k)})
        if len(trovati) == 1:
            return trovati[0]
        if trovati:
            raise RegioneAmbigua(testo, trovati)

    punteggi = sorted(
        ((SequenceMatcher(None, cercato, k).ratio(), v) for k, v in _INDICE.items()),
        reverse=True,
    )
    if punteggi and punteggi[0][0] >= SOGLIA:
        return punteggi[0][1]

    # le province autonome hanno due chiavi (la PNLA le abbrevia in «PROV. AUTON.»):
    # senza deduplicare, la stessa regione comparirebbe due volte fra i suggerimenti
    # e occuperebbe il posto di un'alternativa vera
    vicine: list[str] = []
    for _, nome in punteggi:
        if nome not in vicine:
            vicine.append(nome)
        if len(vicine) == 3:
            break
    raise RegioneSconosciuta(testo, vicine)
