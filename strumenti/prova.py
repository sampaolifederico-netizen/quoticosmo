"""Prova generale con contenuti neutri: prepara ma NON pubblica.

Controlla permessi, caricamento del video e lettura delle immagini da parte di
Meta. I contenitori creati qui scadono da soli dopo 24 ore.
"""
import os
import sys

from instagram import ErroreAPI, EsitoIgnoto, Instagram

SERVONO = {
    "instagram_basic": "leggere il profilo",
    "instagram_content_publish": "pubblicare",
    "instagram_manage_comments": "leggere i commenti",
    "instagram_manage_insights": "leggere le statistiche",
    "instagram_manage_engagement": "mettere mi piace ai commenti",
}


def passo(nome, azione):
    try:
        azione()
        print("OK     ", nome)
        return True
    except (ErroreAPI, EsitoIgnoto) as e:
        print("ERRORE ", nome, "-", e)
        return False


def main(video, copertina, *immagini):
    ig = Instagram(os.environ.get("IG_TOKEN", "").strip(), puo_pubblicare=False)
    ig.collega()
    prima = len(ig.recenti())
    print("Post sul profilo prima della prova:", prima)

    def permessi():
        avuti = {p["permission"] for p in ig.leggi("me/permissions").get("data", [])
                 if p.get("status") == "granted"}
        print("Permessi del token:", ", ".join(sorted(avuti)))
        for p, a_cosa in SERVONO.items():
            print("   %-30s %-30s %s" % (p, a_cosa, "si'" if p in avuti else "NO"))

    esiti = [
        passo("lettura permessi", permessi),
        passo("reel preparato", lambda: ig.prepara_reel(
            video, "Prova tecnica", copertina=copertina)),
        passo("carosello preparato", lambda: ig.prepara_carosello(
            immagini, "Prova tecnica", ["Immagine di prova"] * len(immagini))),
    ]
    dopo = len(ig.recenti())
    print("Post sul profilo dopo la prova:", dopo)
    return 0 if all(esiti) and prima == dopo else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
