"""Un giro della sveglia: aspetta l'uscita vicina, avvia pubblica.yml, prenota il giro dopo.

GitHub avvia le pianificazioni con ore di ritardo. Qui l'attesa la fa il timer
dell'ambiente "attesa" (30 minuti, senza occupare macchine); se un'uscita cade
prima del giro successivo, si attendono in macchina gli ultimi minuti.
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from archivio import Archivio, adesso, quando

ORIZZONTE = timedelta(minutes=35)
ATTESA_MINIMA = timedelta(minutes=10)


def piano(a, ora):
    """(continuare la catena?, quando avviare la pubblicazione oppure None)."""
    if a.calendario.get("attiva") is not True:
        return False, None
    if a.file_pausa.exists():
        return True, None
    voci = a.voci()
    for s in a.slot:
        if s.get("approvato") is True and quando(s) <= ora + ORIZZONTE:
            if (voci.get(s["contenuto"]) or {}).get("stato") in (None, "riprova", "invio"):
                return True, max(ora, quando(s))
    return True, None


def avvia(flusso):
    subprocess.run(["gh", "workflow", "run", flusso, "--ref", "main"], check=True)


def main():
    a = Archivio(Path(__file__).resolve().parent.parent)
    ora = adesso()
    creata = datetime.fromisoformat(os.environ["CREATA"].replace("Z", "+00:00"))
    continua, momento = piano(a, ora)
    # Senza il timer la catena girerebbe a vuoto senza sosta: meglio fermarla.
    timer = ora - creata >= ATTESA_MINIMA
    try:
        if momento:
            print("Prossimo avvio alle", momento.astimezone().isoformat(timespec="minutes"))
            time.sleep(max(0, (momento - adesso()).total_seconds()))
            avvia("pubblica.yml")
        else:
            print("Nessuna uscita vicina.")
    finally:
        if continua and timer:
            avvia("sveglia.yml")
    if continua and not timer:
        print("ERRORE: il timer dell'ambiente 'attesa' non ha funzionato. Catena fermata.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
