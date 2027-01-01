"""Copia un contenuto APPROVATO da Federico e gli assegna un'uscita.

Uso: python3 strumenti/aggiungi.py <cartella> [<cartella> ...]
     python3 strumenti/aggiungi.py --sostituisci <cartella>
       cambia solo media e copertina di un contenuto in calendario non ancora uscito.
Se il calendario prevede gia' il contenuto usa quell'uscita, altrimenti la prima libera.
"""
import json
import shutil
import sys
from pathlib import Path

from archivio import Archivio, adesso, quando


def salva_calendario(radice, cal):
    """Una uscita per riga, per differenze leggibili."""
    testa = {k: v for k, v in cal.items() if k != "uscite"}
    righe = ",\n".join("    " + json.dumps(u, ensure_ascii=False) for u in cal["uscite"])
    (Path(radice) / "calendario.json").write_text(
        json.dumps(testa, ensure_ascii=False, indent=2)[:-2]
        + ',\n  "uscite": [\n' + righe + "\n  ]\n}\n", encoding="utf-8")


def aggiungi(radice, origine, ora=None):
    a, origine, ora = Archivio(radice), Path(origine), ora or adesso()
    cid = origine.name
    if a.voce(cid) or any(s.get("contenuto") == cid and s.get("approvato") for s in a.slot):
        raise SystemExit(cid + " e' gia' in calendario o gia' uscito")
    slot = next((s for s in a.slot if s.get("contenuto") == cid), None) or next(
        (s for s in a.slot if not s.get("contenuto") and quando(s) > ora), None)
    if not slot:
        raise SystemExit("nessuna uscita libera: aggiungere date al calendario")
    post = json.loads((origine / "post.json").read_text(encoding="utf-8"))
    dest = a.cartella(cid)
    dest.mkdir(parents=True, exist_ok=True)
    copertina = [post["copertina"]] if post.get("copertina") else []
    for f in post["media"] + copertina + ["post.json"]:
        shutil.copyfile(origine / f, dest / f)
    guai = a.problemi_contenuto(cid)
    if guai:
        raise SystemExit("\n".join(guai))
    slot["contenuto"], slot["approvato"] = cid, True
    salva_calendario(radice, a.calendario)
    return slot["quando"]


def sostituisci(radice, origine):
    a, origine = Archivio(radice), Path(origine)
    cid = origine.name
    slot = next((s for s in a.slot if s.get("contenuto") == cid and s.get("approvato")), None)
    if not slot or a.voce(cid):
        raise SystemExit(cid + " non e' in calendario o e' gia' stato inviato")
    post = a.post(cid)
    for f in post["media"] + ([post["copertina"]] if post.get("copertina") else []):
        shutil.copyfile(origine / f, a.cartella(cid) / f)
    guai = a.problemi_contenuto(cid)
    if guai:
        raise SystemExit("\n".join(guai))
    return slot["quando"]


if __name__ == "__main__":
    args = sys.argv[1:]
    azione = sostituisci if args[:1] == ["--sostituisci"] else aggiungi
    for cartella in args[azione is sostituisci:]:
        print(cartella, "->", azione(Path(__file__).resolve().parent.parent, cartella))
