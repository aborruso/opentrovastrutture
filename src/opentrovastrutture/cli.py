"""CLI di opentrovastrutture. Pensata per essere guidata da un agente:
output su stdout in tabella, JSON o CSV; avvisi e diagnostica su stderr.
"""

from __future__ import annotations

import csv
import inspect
import json
import sys
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, get_args, get_type_hints

import typer
from rich.console import Console
from rich.table import Table

from . import query as q
from . import regioni as reg

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    rich_markup_mode=None,  # testo semplice: resta intero anche in una pipe
    help="""Dati di Trova Strutture (AGENAS): dove si eroga una procedura ospedaliera,
    con quali volumi ed esiti, e come si contatta la struttura. Non prenota e non
    dice se c'è posto. Non ufficiale.

    \b
    Da dove partire:
      1. opentrovastrutture dove "protesi anca" --da Bologna --limit 3
      2. se la prestazione è ambigua: opentrovastrutture cerca "tumore polmone"
         e poi: opentrovastrutture vicino Bologna -i <cod_indicatore>
      3. contatti: opentrovastrutture struttura <cod_agenas>

    \b
    Per un agente o un programma:
      opentrovastrutture agent-context --indice     elenco dei comandi, in JSON
      opentrovastrutture agent-context <comando>    un comando solo
      opentrovastrutture agent-context              tutto, con il significato dei campi

    \b
    Output: -o va PRIMA del comando (opentrovastrutture -o json dove ...).
      Dati su stdout, avvisi su stderr. La tabella nasconde alcune colonne:
      json e csv le danno tutte.

    \b
    Codici di uscita:
      0  risposta valida, anche vuota
      1  non posso rispondere come chiesto: il motivo è su stderr
      2  uso non valido, oppure dati o servizio non raggiungibili

    Dati: al primo uso scarica circa 2 MB da GitHub, poi lavora senza rete; solo
    'attese' e 'vicino --attese' interrogano un servizio remoto. Non servono
    chiavi. 'sync' li aggiorna.""",
)
err = Console(stderr=True)
out = Console()


class Formato(StrEnum):
    table = "table"
    json = "json"
    csv = "csv"


class Unita(StrEnum):
    ospedale = "ospedale"
    asl = "asl"
    tutte = "tutte"


AVVISO_ASL = (
    "Gli indicatori a unità ASL misurano l'ospedalizzazione dei residenti di quella ASL: "
    "non dicono presso quale struttura si viene operati. Esclusi per default; "
    "usare --unita asl o --unita tutte per vederli."
)

# trovare dove si viene operati non basta: il calendario può essere bloccato.
# Va detto a ogni risposta che indica una struttura, non stampato solo nello skill.
AVVISO_PRENOTAZIONE = (
    "Questi dati mostrano dove la prestazione viene eseguita, non se oggi c'è posto. "
    "La disponibilità reale e la prima data utile si verificano solo chiamando il "
    "numero censito, o sul CUP regionale."
)


def _avvisa_prenotazione() -> None:
    """Su stderr, a chiusura di ogni risposta che indica dove andare."""
    err.print(f"[yellow]{AVVISO_PRENOTAZIONE}[/yellow]")



def _regione(testo: str | None) -> str | None:
    """Il nome canonico della regione indicata, o uscita 1 con i candidati.

    Le regioni hanno due grafie (database e PNLA) e gli utenti ne scrivono una
    terza: senza questo passaggio `--regione "emilia-romagna"` interrogava la
    PNLA, che la chiama «EMILIA ROMAGNA», e tornava a mani vuote come se il
    dato non esistesse.
    """
    if testo is None:
        return None
    try:
        return reg.risolvi(testo)
    except reg.RegioneAmbigua as e:
        err.print(f"[red]{e}[/red]")
        err.print("[dim]indicarne una sola; elenco completo: opentrovastrutture regioni[/dim]")
        raise typer.Exit(1) from None
    except reg.RegioneSconosciuta as e:
        err.print(f"[red]{e}.[/red] [dim]Forse: {', '.join(e.vicine)}[/dim]")
        err.print("[dim]elenco completo: opentrovastrutture regioni[/dim]")
        raise typer.Exit(1) from None


_stato: dict[str, object] = {"formato": Formato.table}


def _emetti(righe: list[tuple], colonne: list[str], titolo: str = "",
            essenziali: list[str] | None = None) -> None:
    """Emette i risultati. In tabella si mostrano solo le colonne `essenziali`.

    Un terminale non regge dieci campi: spezzati carattere per carattere
    diventano illeggibili. JSON e CSV, che servono a essere elaborati,
    restituiscono sempre tutto.
    """
    formato = _stato["formato"]
    if formato == Formato.table and essenziali:
        tenute = [i for i, c in enumerate(colonne) if c in essenziali]
        if 1 < len(tenute) < len(colonne):
            nascoste = len(colonne) - len(tenute)
            righe = [tuple(r[i] for i in tenute) for r in righe]
            colonne = [colonne[i] for i in tenute]
            if righe:
                err.print(f"[dim]{nascoste} colonne nascoste: -o json o -o csv per averle tutte[/dim]")
    if formato == Formato.json:
        json.dump([dict(zip(colonne, r, strict=True)) for r in righe],
                  sys.stdout, ensure_ascii=False, indent=1, default=str)
        sys.stdout.write("\n")
    elif formato == Formato.csv:
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(colonne)
        w.writerows([_per_display(v) for v in r] for r in righe)
    else:
        if not righe:
            err.print("[yellow]nessun risultato[/yellow]")
            return
        t = Table(title=titolo or None, header_style="bold")
        for c in colonne:
            t.add_column(c, overflow="fold")
        for r in righe:
            t.add_row(*["" if v is None else str(v) for v in map(_per_display, r)])
        out.print(t)
        err.print(f"[dim]{len(righe)} righe[/dim]")


def _per_display(valore):
    """Rappresentazione testuale per table/CSV di un campo strutturato.

    Il comando `dove` mette gli esiti in JSON come lista di oggetti; un
    terminale e un CSV non la sanno mostrare, quindi qui si ricostruisce la
    stringa leggibile. In JSON il valore arriva senza passare da qui.
    Nessun'altra query restituisce liste: per tutto il resto è l'identità.
    """
    if not isinstance(valore, list):
        return valore
    return "; ".join(
        f"{e['descrizione']}: {e['valore']}"
        + (f" (rif. {e['riferimento']})" if e["riferimento"] is not None else "")
        for e in valore
    )


def _con(db: Path | None = None):
    """Connessione al database, scaricandolo al primo uso se non c'è ancora.

    Chiedere all'utente di lanciare un comando di preparazione, per poi
    scaricare due megabyte in sette secondi, è un attrito senza contropartita.
    """
    try:
        return q.connetti(db)
    except FileNotFoundError:
        pass
    destinazione = db or q.percorso_db()
    err.print("[dim]primo avvio: scarico i dati pubblicati (una sola volta)[/dim]")
    try:
        from .dati import scarica_pubblicati

        _da_parquet(scarica_pubblicati(err.print), destinazione, riepiloga=False)
    except Exception as e:
        err.print(f"[red]impossibile preparare i dati: {e}[/red]")
        err.print(f"[dim]riprovare con: opentrovastrutture sync   (oppure indicare {q.DB_ENV})[/dim]")
        raise typer.Exit(2) from None
    return q.connetti(destinazione)


def _versione(mostra: bool) -> None:
    if mostra:
        print(f"opentrovastrutture {version('opentrovastrutture')}")
        raise typer.Exit()


@app.callback()
def principale(
    formato: Annotated[Formato, typer.Option("--output", "-o",
        help="Formato di output; va prima del comando")] = Formato.table,
    versione: Annotated[bool, typer.Option("--version", callback=_versione, is_eager=True,
        help="Mostra la versione ed esce")] = False,
) -> None:
    _stato["formato"] = formato


@app.command()
def cerca(
    testo: Annotated[str, typer.Argument(help="Parte del nome della prestazione, es. 'protesi anca'")],
    unita: Annotated[Unita, typer.Option(help="Unità di analisi dell'indicatore")] = Unita.ospedale,
    tipo: Annotated[str | None, typer.Option(
        help="Tipo di indicatore: volume, tasso, tempo_medio, info_agg")] = None,
    tutti: Annotated[bool, typer.Option("--tutti",
        help="Includi gli info_agg: descrivono le reti cliniche, non misurano nulla")] = False,
) -> None:
    """Cerca gli indicatori disponibili per una prestazione.

    Tutte le parole devono comparire nel nome, in qualunque ordine. Il
    cod_indicatore trovato serve a 'vicino' e a 'strutture'. Esce con 1 se la
    prestazione è misurata solo per ASL di residenza.

    \b
    Esempi:
      opentrovastrutture cerca "protesi anca"
      opentrovastrutture -o json cerca "parto cesareo" --tipo volume
    """
    con = _con()
    filtro = None if unita == Unita.tutte else unita.value
    righe, colonne = q.cerca_indicatori(con, testo, unita=filtro, tipo=tipo, con_info_agg=tutti)
    solo_altre_unita = False
    if not righe and unita == Unita.ospedale:
        tutte, _ = q.cerca_indicatori(con, testo, unita=None, tipo=tipo, con_info_agg=tutti)
        if tutte:
            err.print(f"[yellow]Nessun indicatore su ospedali, ma {len(tutte)} su altre unità.[/yellow]")
            err.print(f"[dim]{AVVISO_ASL}[/dim]")
            solo_altre_unita = True
    _emetti(righe, colonne, f"Indicatori per «{testo}»",
            ["cod_indicatore", "descrizione", "tipo", "unita_analisi", "n_strutture"])
    # un risultato vuoto con uscita 0 si legge come «nessuno la eroga»: qui
    # invece la prestazione c'è, ma misurata in un modo che non dice dove andare
    if solo_altre_unita:
        raise typer.Exit(1)


@app.command()
def strutture(
    cod_indicatore: Annotated[int, typer.Argument(help="Codice indicatore (da `cerca`)")],
    regione: Annotated[str | None, typer.Option(help="Filtra per regione")] = None,
    provincia: Annotated[str | None, typer.Option(help="Filtra per provincia")] = None,
    solo_pubbliche: Annotated[bool, typer.Option("--solo-pubbliche", help="Escludi le private accreditate")] = False,
    limite: Annotated[int | None, typer.Option("--limit", help="Numero massimo di righe")] = None,
) -> None:
    """Strutture che erogano la prestazione, ordinate per valore decrescente.

    Con un indicatore di esito (tipo tasso) in cima ci sono i valori più alti, che
    possono essere i peggiori. Senza --limit restituisce tutte le strutture.

    \b
    Esempi:
      opentrovastrutture strutture 124 --limit 20
      opentrovastrutture -o csv strutture 124 --regione sicilia
    """
    con = _con()
    info = con.execute(
        "select descrizione, unita_analisi, tipo, anno from indicatori where cod_indicatore = ?",
        [cod_indicatore]).fetchone()
    if info is None:
        err.print(f"[red]indicatore {cod_indicatore} inesistente[/red]")
        raise typer.Exit(1)
    if info[1] == "asl":
        err.print(f"[yellow]Attenzione: indicatore a unità ASL.[/yellow] [dim]{AVVISO_ASL}[/dim]")
    righe, colonne = q.strutture_per_indicatore(
        con, cod_indicatore, _regione(regione), provincia, solo_pubbliche, limite)
    _emetti(righe, colonne, f"{info[0]} ({info[2]}, {info[3]})",
            ["cod_agenas", "nome", "comune", "provincia", "valore", "valore_italia"])


@app.command()
def vicino(
    comune: Annotated[str, typer.Argument(help="Comune di partenza")],
    cod_indicatore: Annotated[int, typer.Option("--indicatore", "-i", help="Codice indicatore (da `cerca`)")],
    entro: Annotated[float, typer.Option(help="Raggio in chilometri")] = 50,
    solo_pubbliche: Annotated[bool, typer.Option("--solo-pubbliche", help="Escludi le private accreditate")] = False,
    limite: Annotated[int | None, typer.Option("--limit", help="Numero massimo di righe")] = None,
    con_attese: Annotated[bool, typer.Option("--attese",
        help="Aggiungi i dati di attesa della PNLA, dove esistono")] = False,
) -> None:
    """Strutture entro un raggio dal comune indicato, ordinate per distanza.

    La distanza è in linea d'aria. Se il nome del comune è ambiguo esce con 1 ed
    elenca i codici ISTAT, da usare al posto del nome.

    \b
    Esempi:
      opentrovastrutture vicino Bagheria -i 124 --entro 40
      opentrovastrutture -o json vicino 082006 -i 124 --limit 5
    """
    con = _con()
    comuni = q.risolvi_comune(con, comune)
    if not comuni:
        err.print(f"[red]comune «{comune}» non trovato[/red]")
        raise typer.Exit(1)
    if len(comuni) > 1:
        err.print(f"[yellow]«{comune}» è ambiguo:[/yellow] " +
                  ", ".join(f"{c[1]} ({c[0]})" for c in comuni[:10]))
        raise typer.Exit(1)
    cod, nome, lat, lon = comuni[0]
    info = con.execute(
        "select descrizione, unita_analisi from indicatori where cod_indicatore = ?",
        [cod_indicatore]).fetchone()
    if info is None:
        # senza questo si otterrebbe un elenco vuoto con uscita 0, che si legge
        # come «nessuna struttura vicina» invece che «codice sbagliato»
        err.print(f"[red]indicatore {cod_indicatore} inesistente[/red]")
        raise typer.Exit(1)
    if info[1] == "asl":
        err.print(f"[yellow]Attenzione: indicatore a unità ASL.[/yellow] [dim]{AVVISO_ASL}[/dim]")
    righe, colonne = q.strutture_vicine(con, cod_indicatore, lat, lon, entro, solo_pubbliche, limite)
    err.print(f"[dim]origine: {nome} ({cod}) — raggio {entro} km, distanza in linea d'aria[/dim]")
    essenziali = ["cod_agenas", "nome", "comune", "km", "telefono_prenotazioni", "valore"]
    if con_attese:
        righe, colonne = _aggiungi_attese(righe, colonne)
        essenziali += ["pnla_prestazioni", "pnla_prenotazioni"]
    _emetti(righe, colonne, info[0], essenziali)
    _avvisa_prenotazione()


def _aggiungi_attese(righe: list[tuple], colonne: list[str], massimo: int = 12
                    ) -> tuple[list[tuple], list[str]]:
    """Affianca alle strutture i loro dati di attesa nella PNLA.

    Si interroga una struttura alla volta invece di scaricare l'intera regione:
    il servizio restituisce le righe a finestre, e su una regione grande una
    finestra qualsiasi ne lascia fuori la maggior parte, facendo sembrare
    assente un dato che c'è. Una query per struttura costa circa un secondo ed
    è completa.
    """
    from .pnla import PnlaNonDisponibile, contesto, interroga

    i_ist = colonne.index("cod_istituto")
    codici = [r[i_ist] for r in righe if r[i_ist]][:massimo]
    if len(righe) > massimo:
        err.print(f"[dim]attese cercate per le prime {massimo} strutture[/dim]")

    conteggi: dict[str, tuple[int, int]] = {}
    try:
        ctx = contesto()
        for codice in codici:
            _, attese = interroga(ctx, struttura=codice, limite=5000)
            prestazioni = {a[2] for a in attese if a[0] == codice}
            prenotazioni = sum(a[4] or 0 for a in attese if a[0] == codice)
            if prestazioni:
                conteggi[codice] = (len(prestazioni), prenotazioni)
    except PnlaNonDisponibile as e:
        err.print(f"[yellow]dati di attesa non recuperati: {e}[/yellow]")
        return righe, colonne

    err.print(f"[dim]PNLA: dati per {len(conteggi)} strutture su {len(codici)} interrogate. "
              f"Dettaglio: opentrovastrutture attese --struttura <cod_istituto>[/dim]")
    if not conteggi:
        err.print("[dim]La PNLA censisce soprattutto ambulatori, non gli ospedali che operano: "
                  "le strutture in comune sono pochissime. Vedi docs/pnla.md[/dim]")
    fuori = [tuple(r) + conteggi.get(r[i_ist], (None, None)) for r in righe]
    return fuori, colonne + ["pnla_prestazioni", "pnla_prenotazioni"]


@app.command()
def dove(
    prestazione: Annotated[str, typer.Argument(help="La prestazione, a parole: 'protesi anca'")],
    da: Annotated[str, typer.Option("--da", help="Comune di partenza (nome o codice ISTAT)")],
    entro: Annotated[float | None, typer.Option(help="Raggio in km; se omesso parte da 30 e allarga")] = None,
    solo_pubbliche: Annotated[bool, typer.Option("--solo-pubbliche", help="Escludi le private accreditate")] = False,
    limite: Annotated[int, typer.Option("--limit", help="Numero massimo di righe")] = 10,
) -> None:
    """Dove farsi operare: dalla prestazione alle strutture, in un comando solo.

    Sceglie da sé l'indicatore giusto, allarga il raggio se i risultati sono
    pochi, e affianca ai volumi gli esiti con il riferimento nazionale. Esce con
    1 se la prestazione o il comune sono ambigui, elencando le alternative, e se
    la prestazione è misurata solo per ASL di residenza.

    \b
    Esempi:
      opentrovastrutture dove "protesi anca" --da Bologna --limit 3
      opentrovastrutture -o json dove "protesi anca" --da Palermo --entro 60
    """
    con = _con()

    comuni = q.risolvi_comune(con, da)
    if not comuni:
        err.print(f"[red]comune «{da}» non trovato[/red]")
        raise typer.Exit(1)
    if len(comuni) > 1:
        err.print(f"[yellow]«{da}» è ambiguo:[/yellow] " + ", ".join(f"{c[1]} ({c[0]})" for c in comuni[:10]))
        raise typer.Exit(1)
    _, nome_comune, lat, lon = comuni[0]

    scelto, alternative = q.scegli_indicatore(con, prestazione)
    if scelto is None:
        asl, _ = q.cerca_indicatori(con, prestazione, unita="asl")
        if asl:
            err.print(f"[yellow]«{prestazione}» in questi dati è misurata per ASL di residenza, "
                      "non per struttura.[/yellow]")
            err.print(f"[dim]{AVVISO_ASL}[/dim]")
        else:
            err.print(f"[red]nessuna prestazione corrisponde a «{prestazione}»[/red]")
        raise typer.Exit(1)
    if alternative:
        err.print(f"[yellow]«{prestazione}» corrisponde a prestazioni diverse: preciso quale.[/yellow]")
        _emetti([a[:5] for a in alternative[:8]],
                ["cod_indicatore", "descrizione", "tipo", "unita_analisi", "n_strutture"],
                "Prestazioni possibili")
        raise typer.Exit(1)

    cod, descrizione, _, _, _, anno, _, _, fonte, parola = scelto
    err.print(f"[dim]{descrizione} — {fonte}, anno {anno} — origine {nome_comune}[/dim]")

    # raggio: quello chiesto, oppure 30 allargato finché i risultati non bastano
    raggi = [entro] if entro else [30, 40, 50]
    for raggio in raggi:
        righe, colonne = q.strutture_vicine(con, cod, lat, lon, raggio, solo_pubbliche, limite)
        if len(righe) >= 3 or raggio == raggi[-1]:
            break
        err.print(f"[dim]entro {raggio} km solo {len(righe)} strutture: allargo[/dim]")
    if entro is None and raggio != raggi[0]:
        err.print(f"[dim]raggio finale: {raggio} km[/dim]")

    esiti: dict[int, list[dict]] = {}
    for cod_ag, descrizione_esito, valore_esito, riferimento in q.esiti_per_struttura(con, parola, cod):
        esiti.setdefault(cod_ag, []).append({
            "descrizione": descrizione_esito,
            "valore": valore_esito,
            "riferimento": riferimento,
        })
    i_ag = colonne.index("cod_agenas")
    righe = [tuple(r) + (esiti.get(r[i_ag], []),) for r in righe]
    colonne = colonne + ["esiti"]

    _emetti(righe, colonne, descrizione,
            ["nome", "comune", "km", "telefono_prenotazioni", "valore", "esiti"])
    _avvisa_prenotazione()


@app.command()
def struttura(
    cod_agenas: Annotated[int, typer.Argument(help="Codice AGENAS della struttura")],
    prestazioni: Annotated[bool, typer.Option("--prestazioni", help="Elenca le prestazioni erogate")] = False,
) -> None:
    """Scheda della struttura: anagrafica, contatti, CUP, liste di attesa.

    Il cod_agenas si trova nell'output di 'dove', 'vicino' e 'strutture'.

    \b
    Esempi:
      opentrovastrutture struttura 1729
      opentrovastrutture -o json struttura 1729 --prestazioni
    """
    con = _con()
    if prestazioni:
        righe, colonne = q.prestazioni_di_struttura(con, cod_agenas)
        _emetti(righe, colonne, f"Prestazioni della struttura {cod_agenas}",
                ["cod_indicatore", "descrizione", "tipo", "valore", "valore_italia"])
        return
    righe, colonne = q.scheda_struttura(con, cod_agenas)
    if not righe:
        err.print(f"[red]struttura {cod_agenas} inesistente[/red]")
        raise typer.Exit(1)
    if _stato["formato"] == Formato.table:
        t = Table(header_style="bold", show_header=False)
        t.add_column("campo", style="cyan")
        t.add_column("valore", overflow="fold")
        for c, v in zip(colonne, righe[0], strict=True):
            if v is not None and v != "":
                t.add_row(c, str(v))
        out.print(t)
        _avvisa_prenotazione()
    else:
        _emetti(righe, colonne)
        _avvisa_prenotazione()


@app.command()
def distretti(
    comune: Annotated[str | None, typer.Option(help="Filtra per comune o indirizzo")] = None,
    regione: Annotated[str | None, typer.Option(help="Filtra per regione")] = None,
) -> None:
    """Distretti sanitari: la porta d'accesso all'assistenza territoriale.

    \b
    Esempio:
      opentrovastrutture distretti --regione puglia
    """
    con = _con()
    righe, colonne = q.distretti(con, comune, _regione(regione))
    _emetti(righe, colonne, "Distretti sanitari",
            ["regione", "asl", "distretto", "indirizzo", "popolazione"])


@app.command()
def territoriale(
    tipo: Annotated[str | None, typer.Option(help="Tipo struttura, es. 'residenziale', 'hospice'")] = None,
    regione: Annotated[str | None, typer.Option(help="Filtra per regione")] = None,
    comune: Annotated[str | None, typer.Option(help="Filtra per comune")] = None,
    elenca_tipi: Annotated[bool, typer.Option("--tipi", help="Mostra i tipi disponibili")] = False,
    limite: Annotated[int | None, typer.Option("--limit", help="Numero massimo di righe")] = None,
) -> None:
    """Strutture dell'assistenza territoriale: RSA, hospice, consultori, SerD.

    Con --tipi elenca i tipi e ignora gli altri filtri. Senza filtri né --limit
    restituisce oltre 10.000 righe.

    \b
    Esempi:
      opentrovastrutture territoriale --tipi
      opentrovastrutture territoriale --tipo hospice --regione lazio
    """
    con = _con()
    if elenca_tipi:
        righe, colonne = q.tipi_territoriali(con)
        _emetti(righe, colonne, "Tipi di struttura territoriale")
        return
    righe, colonne = q.territoriale(con, tipo, _regione(regione), comune, limite)
    _emetti(righe, colonne, "Assistenza territoriale",
            ["struttura", "assistenza_erogata", "comune", "provincia", "telefono"])



@app.command()
def copertura(
    regione: Annotated[str | None, typer.Option(
        help="Dettaglio per provincia di una regione")] = None,
) -> None:
    """Quota di strutture con telefono, CUP, liste di attesa, coordinate e PEC.

    Senza argomenti, una riga per regione; con --regione, una riga per
    provincia. È la fotografia di quanto varia la pubblicazione dei dati
    di contatto sul territorio nazionale.
    """
    con = _con()
    righe, colonne = q.copertura(con, _regione(regione))
    _emetti(righe, colonne, "Copertura dei dati di contatto",
            ["territorio", "strutture", "pct_telefono", "pct_cup",
             "pct_attese", "pct_coordinate", "pct_pec"])

@app.command()
def regioni() -> None:
    """I nomi di regione riconosciuti, con la grafia usata dalla PNLA.

    I comandi con --regione accettano anche forme abbreviate («emilia»,
    «aosta») e piccoli refusi; questo è l'elenco di riferimento.
    """
    con = _con()
    conteggi = dict(con.execute(
        "select regione, count(*) from strutture where regione is not null group by 1").fetchall())
    righe = []
    for r in reg.CANONICHE:
        nome_pnla = reg.pnla(r)
        righe.append((r, nome_pnla if nome_pnla != r else "", conteggi.get(r, 0)))
    _emetti(righe, ["regione", "nome_pnla", "n_strutture"], "Regioni riconosciute")


def _edizione(con) -> tuple[str, str]:
    """Anno di riferimento e fonte PNE prevalenti, letti dai dati: il PNE esce ogni anno."""
    return con.execute("""
        select anno, fonte from indicatori where fonte like 'PNE%'
        group by 1, 2 order by count(*) desc, anno desc limit 1
    """).fetchone()


VERSIONE_SCHEMA = 6

SOLO_PRIMO_USO = {"rete": "solo al primo uso, per scaricare i dati", "scrive": "solo al primo uso, il database locale"}
NESSUN_EFFETTO = {"rete": "no", "scrive": "no"}

# ciò che la definizione dei comandi non sa dire; un test controlla che ci siano tutti
EFFETTI = {
    **dict.fromkeys(("cerca", "strutture", "dove", "struttura", "distretti", "territoriale",
                     "copertura", "regioni"), SOLO_PRIMO_USO),
    "vicino": {**SOLO_PRIMO_USO, "rete": "al primo uso; con --attese anche il cruscotto PNLA"},
    "agent-context": NESSUN_EFFETTO,
    "attese": {"rete": "sempre, il cruscotto PNLA", "scrive": "no"},
    "esporta": {"rete": "al primo uso, per i dati e per l'estensione spatial di DuckDB",
                "scrive": "CSV, Parquet, GeoJSON e README nella cartella --in, sovrascrivendo"},
    "controlla-fonte": {"rete": "una decina di richieste ad AGENAS", "scrive": "il file --stato"},
    "sync": {"rete": "scarica circa 2 MB; con --da-api circa 1.400 richieste ad AGENAS in mezz'ora",
             "scrive": "sostituisce il database"},
}

CODICI_USCITA = {
    "0": "risposta valida, anche se vuota: nulla corrisponde a quanto chiesto",
    "1": "non posso rispondere come chiesto: prestazione misurata solo a unità ASL, "
         "testo o comune ambigui, comune o indicatore o struttura inesistenti. "
         "Il motivo è sempre su stderr",
    "2": "uso non valido (comando, opzione o valore), oppure guasto: database non disponibile "
         "e non scaricabile, cruscotto PNLA irraggiungibile",
    "10": "solo controlla-fonte: la fonte è cambiata, serve una nuova estrazione",
}


def _parametri(comando) -> list[dict]:
    """Argomenti e opzioni come dati, letti dalla stessa definizione che genera l'help.

    I tipi vengono dalle annotazioni Python: l'attributo di Typer che li
    conteneva è sparito fra la 0.27 e la 0.35.
    """
    annotazioni = get_type_hints(inspect.unwrap(comando.callback))
    fuori = []
    for p in comando.params:
        if p.name == "help":
            continue
        tipo = annotazioni[p.name]
        tipo = next((t for t in get_args(tipo) if t is not type(None)), tipo)  # «X | None» → X
        scelte = [str(v) for v in tipo] if issubclass(tipo, StrEnum) else None
        voce = {
            "nome": p.name if p.param_type_name == "argument" else p.opts[0],
            "genere": "argomento" if p.param_type_name == "argument" else "opzione",
            "tipo": "choice" if scelte else tipo.__name__.lower(),
            "obbligatorio": p.required,
            "descrizione": p.help,
        }
        if len(p.opts) > 1:
            voce["alias"] = p.opts[1:]
        if p.default is not None:
            voce["default"] = p.default if isinstance(p.default, bool | int | float) else str(p.default)
        if scelte:
            voce["valori"] = scelte
        fuori.append(voce)
    return fuori


def _descrivi(nome: str, comando) -> dict:
    return {
        "comando": nome,
        "descrizione": inspect.cleandoc(comando.help).replace("\b\n", ""),
        "parametri": _parametri(comando),
        "effetti": EFFETTI[nome],
    }


@app.command("agent-context")
def agent_context(
    comando: Annotated[str | None, typer.Argument(help="Descrivi solo questo comando")] = None,
    indice: Annotated[bool, typer.Option("--indice", help="Solo nomi e riassunti dei comandi")] = False,
) -> None:
    """Descrizione della CLI e dei dati in JSON, per un agente o un programma.

    Non usa la rete e non scarica nulla: se i dati non ci sono ancora, conteggi e
    anno sono null. L'output è sempre JSON, qualunque sia -o. Con un comando
    sconosciuto esce con 2. Se c'è <comando>, --indice è ignorato.

    \b
    Esempi:
      opentrovastrutture agent-context --indice
      opentrovastrutture agent-context dove
    """
    radice = typer.main.get_command(app)
    testa = {"versione_cli": version("opentrovastrutture"), "versione_schema": VERSIONE_SCHEMA}
    if comando is not None and comando not in radice.commands:
        err.print(f"[red]comando «{comando}» inesistente.[/red] Disponibili: {', '.join(radice.commands)}")
        raise typer.Exit(2)
    if comando is not None:
        contesto = {**testa, "opzioni_globali": _parametri(radice), "codici_uscita": CODICI_USCITA,
                    **_descrivi(comando, radice.commands[comando])}
    elif indice:
        contesto = {**testa, "comandi": {n: c.help.strip().splitlines()[0] for n, c in radice.commands.items()}}
    else:
        contesto = {**testa, "opzioni_globali": _parametri(radice),
                    "comandi": [_descrivi(n, c) for n, c in radice.commands.items()],
                    **_contesto_dati()}
    json.dump(contesto, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


def _contesto_dati() -> dict:
    """Semantica dei dati. Conteggi e anno solo se il database c'è già."""
    conteggi = unita = anno = fonte_pne = None
    try:
        con = q.connetti()
    except FileNotFoundError:
        pass
    else:
        conteggi = {t: con.execute(f"select count(*) from {t}").fetchone()[0]
                    for t in ("strutture", "misure", "indicatori", "distretti", "territoriale", "comuni")}
        unita = dict(con.execute("select unita_analisi, count(*) from indicatori group by 1").fetchall())
        anno, fonte_pne = _edizione(con)
    return {
        "fonte": "API agenas/v1 di https://trovastrutture.agenas.it/",
        "anno_riferimento": f"{anno}, {fonte_pne}" if anno else None,
        "autenticazione": "nessuna",
        "variabili_ambiente": {q.DB_ENV: "percorso del database, facoltativa"},
        "vincoli_fra_opzioni": (
            "nessuna combinazione è rifiutata. Alcune opzioni sono ignorate: con 'territoriale --tipi' "
            "gli altri filtri, con 'agent-context <comando>' --indice, con 'sync --solo-build' --da-api, "
            "con 'sync' da solo --raw e --geo. 'cerca --tipo' rende superfluo --tutti"
        ),
        "ambito": "procedure ospedaliere e assistenza territoriale; NON specialistica ambulatoriale",
        "non_contiene": ["disponibilità di prenotazione", "tempi di attesa (solo link ai portali regionali)"],
        "conteggi": conteggi,
        "indicatori_per_unita": unita,
        "avvertenza_unita_analisi": AVVISO_ASL,
        "flusso_tipico": [
            "cerca <prestazione>  → individua cod_indicatore",
            "vicino <comune> -i <cod_indicatore> --entro 50  → strutture ordinate per distanza",
            "struttura <cod_agenas>  → contatti, CUP, liste di attesa",
        ],
        "codici_uscita": CODICI_USCITA,
        "uscita_uno_non_e_un_errore_vuoto": (
            "un elenco vuoto con uscita 0 significa «nessuna struttura»; con uscita 1 significa "
            "«la prestazione c'è, ma misurata in un modo che non dice dove andare»: sono due "
            "conclusioni opposte. Stdout resta nel formato scelto anche con uscita 1, "
            "quindi una pipeline con jq non si rompe"
        ),
        "campi": {
            "cod_indicatore": "chiave dell'indicatore: da passare a -i (vicino) o a 'strutture'",
            "cod_agenas": "chiave del portale per la struttura: da passare a 'struttura'",
            "cod_istituto": "codice ministeriale della struttura; unico aggancio alla PNLA (--struttura)",
            "nome": "nome della struttura",
            "descrizione": "nome della prestazione o dell'indicatore",
            "tipo": "in 'cerca' e 'struttura --prestazioni' è il tipo di indicatore: "
                    "volume (interventi/anno), tasso (esito), tempo_medio, info_agg "
                    "(non misura nulla). In 'strutture' è invece il tipo di struttura",
            "unita_analisi": "ospedale = misura della struttura che opera; "
                             "asl = ospedalizzazione dei residenti dell'ASL (non dice dove ci si opera)",
            "anno": "anno di riferimento dei dati, vedi anno_riferimento",
            "valore": "misura della struttura per l'indicatore: volume = interventi/anno; tasso = valore dell'esito",
            "valore_italia": "riferimento nazionale della stessa misura, per il confronto",
            "valore_riferimento": "valore di riferimento dell'indicatore",
            "direzione_desiderata": "sotto/sopra: se meglio stare sotto o sopra il riferimento. "
                                    "Vedi regole_lettura: inaffidabile, va verificato col senso dell'indicatore",
            "fonte": "fonte del dato",
            "parola_chiave": "parole che hanno fatto corrispondere la ricerca",
            "n_strutture": "quante strutture erogano la prestazione",
            "km": "distanza in linea d'aria dal comune indicato",
            "esiti": "lista degli esiti della struttura a confronto col riferimento "
                 "nazionale: [{descrizione, valore, riferimento}]. Può contenere più "
                 "voci con la stessa descrizione, una per stabilimento: non vanno mediate",
            "is_pubblico": "true = struttura pubblica; false = privata accreditata (eroga in regime SSN)",
            "indirizzo": "indirizzo della struttura",
            "regione": "regione della struttura",
            "provincia": "provincia della struttura",
            "comune": "comune della struttura",
            "telefono_prenotazioni": "telefono per prenotare",
            "link_cup": "CUP regionale",
            "link_prenotazioni": "link di prenotazione diretto della struttura; "
                                  "spesso diverso dal link_cup, va preferito per 'dove prenoto qui'",
            "pec": "posta elettronica certificata",
            "link_liste_attesa": "pagina regionale di monitoraggio dei tempi",
            "pnla_prestazioni": "prestazioni della struttura nella PNLA (specialistica ambulatoriale); "
                            "vuoto quasi sempre",
            "pnla_prenotazioni": "prenotazioni della struttura in lista d'attesa PNLA",
            "classe_tempo": "classe di giorni di attesa: 0, 1-3, 4-5, ...",
            "prestazione": "in 'attese', la prestazione ambulatoriale prenotata",
            "prenotazioni": "prenotazioni in quella classe di giorni",
            "struttura": "in 'attese' è il codice struttura nella PNLA (spesso codice "
                         "locale, non univoco fra regioni); in 'territoriale' è invece "
                         "il nome della struttura",
            "popolazione": "popolazione del distretto",
            "nome_pnla": "grafia con cui il cruscotto PNLA scrive quella regione, "
                         "quando è diversa da quella del database (comando regioni)",
            "territorio": "regione o provincia, a seconda dell'argomento (comando copertura)",
            "pct_telefono": "percentuale di strutture con telefono di prenotazione (copertura)",
            "pct_cup": "percentuale di strutture con CUP regionale (copertura)",
            "pct_attese": "percentuale di strutture con link alle liste di attesa (copertura)",
            "pct_coordinate": "percentuale di strutture georeferenziate (copertura)",
            "pct_pec": "percentuale di strutture con PEC (copertura)",
        },
        "regole_lettura": [
            "valore è la misura della struttura; valore_italia è il riferimento nazionale, quando esiste",
            "unita_analisi=asl misura l'ospedalizzazione dei residenti dell'ASL, "
            "non dove ci si opera: mai usarlo per consigliare una struttura",
            "direzione_desiderata è inaffidabile: mortalità/riammissioni/revisioni/complicanze "
            "-> più basso meglio; percentuali di interventi tempestivi/appropriati e volumi -> più alto meglio",
            "una sola misura per struttura, dell'anno in anno_riferimento: non c'è serie storica",
            "attese (PNLA) riguarda la specialistica ambulatoriale, non le procedure ospedaliere: "
            "le colonne restano vuote quasi sempre, ed è corretto",
            "--regione accetta forme abbreviate e refusi: è risolto sul vocabolario "
            "delle 21 regioni, e se è ambiguo esce con 1 elencando i candidati invece "
            "di sceglierne uno; 'regioni' restituisce l'elenco",
            "classe_tempo non va sommata a una soglia unica: il Piano nazionale "
            "fissa tempi diversi per priorità (10/30/120 giorni)",
        ],
    }


@app.command()
def attese(
    regione: Annotated[str | None, typer.Option(help="Filtra per regione")] = None,
    prestazione: Annotated[str | None, typer.Option(help="Parte del nome della prestazione")] = None,
    struttura: Annotated[str | None, typer.Option(help="Codice struttura nella PNLA")] = None,
    limite: Annotated[int, typer.Option("--limit", help="Numero massimo di righe")] = 200,
) -> None:
    """[SPERIMENTALE] Tempi di attesa dalla Piattaforma Nazionale Liste di Attesa.

    A differenza degli altri comandi non usa il database locale: interroga il
    cruscotto pubblico della PNLA, perché AGENAS non pubblica quei dati in
    alcun formato scaricabile. Riguarda la specialistica ambulatoriale, non le
    procedure ospedaliere del resto dello strumento. Restituisce prenotazioni per
    classe di giorni, non la prima data libera. --limit è la finestra di righe
    chiesta al cruscotto: se è basso, strutture presenti sembrano assenti.

    \b
    Esempi:
      opentrovastrutture attese --regione lombardia --prestazione ecografica
      opentrovastrutture -o json attese --struttura 190332
    """
    from .pnla import PnlaNonDisponibile, contesto, interroga

    # la PNLA usa grafie sue: «EMILIA ROMAGNA», «VALLE DAOSTA», «PROV. AUTON. TRENTO»
    canonica = _regione(regione)

    err.print("[dim]interrogazione live del cruscotto PNLA[/dim]")
    try:
        ctx = contesto()
        colonne, righe = interroga(ctx, reg.pnla(canonica) if canonica else None,
                                   prestazione, struttura, limite)
    except PnlaNonDisponibile as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from None
    if not righe:
        err.print("[yellow]nessun dato per questi filtri[/yellow]")
    err.print("[dim]fonte: PNLA, AGENAS — distribuzione delle prenotazioni per "
              "classe di giorni di attesa[/dim]")
    _emetti(righe, colonne, "Tempi di attesa (PNLA)")


@app.command()
def esporta(
    cartella: Annotated[Path, typer.Option("--in", help="Cartella di destinazione")] = Path("data/pubblicati"),
) -> None:
    """Esporta le tabelle in CSV e Parquet, più le strutture in GeoJSON.

    Scrive nella cartella indicata con --in e sovrascrive i file omonimi.

    \b
    Esempio:
      opentrovastrutture esporta --in dati
    """
    con = _con()
    cartella.mkdir(parents=True, exist_ok=True)
    from .dati import TABELLE as tabelle
    for t in tabelle:
        for formato, opzioni in (("csv", "(format csv, header true)"), ("parquet", "(format parquet)")):
            con.execute(f"copy {t} to '{cartella / f'{t}.{formato}'}' {opzioni}")
        err.print(f"  {t}")
    # coordinate sempre (lon, lat): da DuckDB 2.0 va dichiarato per esportare con un SRS
    con.execute("install spatial; load spatial; set geometry_always_xy = true;")
    for tabella, nome in (("strutture", "strutture"), ("territoriale", "territoriale"),
                          ("distretti", "distretti")):
        con.execute(f"""
            copy (select * exclude (lat, lon), st_point(lon, lat) as geom
                  from {tabella} where lat is not null and lon is not null)
            to '{cartella / f'{nome}.geojson'}'
            with (format gdal, driver 'GeoJSON', srs 'EPSG:4326')
        """)
        err.print(f"  {nome}.geojson")
    _scrivi_manifesto(con, cartella, tabelle)
    err.print(f"[green]esportato in[/green] {cartella}")


def _scrivi_manifesto(con, cartella: Path, tabelle: list[str]) -> None:
    """Un dato senza provenienza è un dato che qualcuno userà male."""
    from datetime import date

    conteggi = "\n".join(
        f"| `{t}` | {con.execute(f'select count(*) from {t}').fetchone()[0]:,} |".replace(",", ".")
        for t in tabelle
    )
    unita = con.execute(
        "select unita_analisi, count(*) from indicatori group by 1 order by 2 desc").fetchall()
    righe_unita = "\n".join(f"| {u} | {n} |" for u, n in unita)
    anno, fonte_pne = _edizione(con)
    (cartella / "README.md").write_text(f"""# Trova Strutture — dati estratti

Estrazione del {date.today().isoformat()} dall'API `agenas/v1` di <https://trovastrutture.agenas.it/>
(AGENAS, Portale della Trasparenza), documentata in [`docs/api-agenas.md`](../../docs/api-agenas.md).

**Anno di riferimento: {anno}**, fonte {fonte_pne}. L'API non espone serie storiche:
per ogni struttura e indicatore esiste una sola misura, quella dell'anno corrente.

## Contenuto

| Tabella | Righe |
|---|---:|
{conteggi}

Ogni tabella è in CSV e Parquet. `strutture`, `territoriale` e `distretti` anche in GeoJSON (EPSG:4326).

## Avvertenza sull'unità di analisi

Non tutti gli indicatori misurano la stessa cosa, e il portale di origine non lo dichiara:

| `unita_analisi` | Indicatori |
|---|---:|
{righe_unita}

Gli indicatori a unità **ospedale** dicono quanti interventi esegue una struttura e con
quali esiti: servono a scegliere dove andare. Quelli a unità **ASL** misurano
l'ospedalizzazione dei *residenti* di quella ASL e **non** dicono dove si viene operati.
Usare i secondi come se fossero i primi porta a indicare un'azienda territoriale come
luogo dove farsi operare.

## Cosa non c'è

- la specialistica ambulatoriale (qui ci sono procedure ospedaliere);
- la disponibilità di prenotazione e i tempi di attesa. Il campo `link_liste_attesa`
  contiene l'indirizzo della pagina regionale di monitoraggio, non i tempi.

## Licenza

Dati di AGENAS, pubblicati senza licenza esplicita e quindi riusabili ai sensi
dell'art. 52 comma 2 del CAD e del d.lgs. 36/2006. Si prega di citare la fonte.

## Riproduzione

```bash
opentrovastrutture sync      # riscarica dall'API e ricostruisce
opentrovastrutture esporta   # rigenera questi file
```
""")
    err.print("  README.md")


@app.command("controlla-fonte")
def controlla_fonte(
    stato: Annotated[Path, typer.Option(
        help="File con l'impronta dell'ultimo controllo")] = Path("data/impronta-fonte.json"),
) -> None:
    """Controlla con poche richieste se i dati di AGENAS sono cambiati.

    Esce con 0 se nulla è cambiato, con 10 se serve una nuova estrazione:
    è il codice che il workflow mensile usa per decidere. Scrive l'impronta nel
    file indicato con --stato. Serve a chi mantiene i dati, non a chi li usa.
    """
    from .estrazione import impronta_fonte

    attuale = impronta_fonte()
    precedente = json.loads(stato.read_text()) if stato.exists() else None
    stato.parent.mkdir(parents=True, exist_ok=True)
    stato.write_text(json.dumps(attuale, ensure_ascii=False, indent=1, sort_keys=True))
    if precedente is None:
        err.print("[yellow]nessun controllo precedente: serve un'estrazione[/yellow]")
        raise typer.Exit(10)
    if attuale == precedente:
        err.print("[green]la fonte non è cambiata[/green]")
        raise typer.Exit(0)
    for chiave in attuale:
        if attuale[chiave] != precedente.get(chiave):
            err.print(f"[yellow]cambiato:[/yellow] {chiave}")
    raise typer.Exit(10)


@app.command()
def sync(
    db: Annotated[Path | None, typer.Option(
        help="Database da generare; se omesso, quello usato dagli altri comandi "
             "(con --da-api e --solo-build: data/out/trovastrutture.duckdb)")] = None,
    da_api: Annotated[bool, typer.Option("--da-api",
        help="Riestrai dall'API invece di scaricare i dati pubblicati")] = False,
    raw: Annotated[Path, typer.Option(
        help="Cartella dei JSON grezzi (con --da-api e --solo-build)")] = Path("data/raw"),
    geo: Annotated[Path, typer.Option(
        help="Cartella dei centroidi ISTAT (con --da-api e --solo-build)")] = Path("data/geo"),
    solo_build: Annotated[bool, typer.Option("--solo-build",
        help="Non riscaricare, ricostruisci dal grezzo locale")] = False,
) -> None:
    """Scarica gli ultimi dati pubblicati e ricostruisce il database (pochi secondi).

    Riscarica sempre: è il comando per passare a una nuova edizione dei dati.

    Con --da-api rifà l'intera estrazione dall'API di AGENAS: circa mezz'ora e
    un migliaio di richieste al loro server. Serve solo per aggiornare i dati
    pubblicati, non per usare lo strumento. --solo-build prevale su --da-api.
    """
    from .build import costruisci, riepilogo

    if not da_api and not solo_build:
        from .dati import scarica_pubblicati

        cartella = scarica_pubblicati(err.print, forza=True)
        _da_parquet(cartella, db or q.percorso_db())
        return

    db = db or Path("data/out/trovastrutture.duckdb")

    if not solo_build:
        from .estrazione import centroidi_comuni, estrai

        err.print("[dim]estrazione dall'API in corso: richiede circa mezz'ora[/dim]")
        estrai(raw)
        err.print("[dim]centroidi dei comuni dai limiti amministrativi ISTAT[/dim]")
        centroidi_comuni(geo)
    con = costruisci(raw, db, geo)
    for tabella, n in riepilogo(con):
        err.print(f"  {tabella:15} {n:>8,}")
    err.print(f"[green]database pronto:[/green] {db}")


def _da_parquet(cartella: Path, db: Path, riepiloga: bool = True) -> None:
    """Costruisce il database dai Parquet pubblicati."""
    import duckdb

    from .dati import TABELLE

    db.parent.mkdir(parents=True, exist_ok=True)
    if db.exists():
        db.unlink()
    con = duckdb.connect(str(db))
    for t in TABELLE:
        con.execute(f"create table {t} as select * from read_parquet('{cartella / f'{t}.parquet'}')")
        if riepiloga:
            n = con.execute(f"select count(*) from {t}").fetchone()[0]
            err.print(f"  {t:15} {n:>8,}")
    con.close()
    if riepiloga:
        err.print(f"[green]database pronto:[/green] {db}")


# nell'help principale i riassunti lunghi verrebbero troncati con i puntini
for _c in app.registered_commands:
    _c.short_help = _c.callback.__doc__.strip().splitlines()[0]


if __name__ == "__main__":
    app()
