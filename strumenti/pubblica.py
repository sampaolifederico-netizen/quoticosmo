"""Pubblica al massimo UN contenuto per esecuzione, se e' arrivata la sua ora.

Contro i doppioni:
  1. prima di pubblicare si scrive "invio" nel registro e lo si carica su GitHub;
     se il caricamento fallisce, non si pubblica;
  2. un invio dall'esito incerto non viene mai rifatto da capo: si guarda lo stato
     del contenitore, che Instagram accetta una volta sola;
  3. si confronta la didascalia con i post gia' presenti sul profilo.
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from archivio import Archivio, adesso, normale, quando
from instagram import ErroreAPI, EsitoIgnoto, Instagram

TENTATIVI = 3        # invii dello stesso contenitore
PREPARAZIONI = 5     # preparazioni fallite prima di chiedere un controllo
RADICE = Path(__file__).resolve().parent.parent


class Git:
    """Carica il registro su GitHub."""

    def __init__(self, radice):
        self.radice = radice

    def _git(self, *a):
        return subprocess.run(["git", *a], cwd=self.radice, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        return self._git("rev-parse", "HEAD")

    def salva(self, messaggio):
        self._git("add", "registro")
        if not self._git("status", "--porcelain", "--", "registro"):
            return
        self._git("-c", "user.name=github-actions[bot]",
                  "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                  "commit", "-m", messaggio)
        for i in range(4):
            try:
                self._git("-c", "user.name=github-actions[bot]",
                          "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                          "pull", "--rebase", "origin", "main")
                self._git("push", "origin", "HEAD:main")
                return
            except subprocess.CalledProcessError:
                if i == 3:
                    raise SystemExit("ERRORE: registro non salvato su GitHub. Mi fermo.") from None
                time.sleep(5 * (i + 1))


class Redazione:
    def __init__(self, archivio, ig, git, repo, ora=None, pausa=time.sleep):
        self.a, self.ig, self.git, self.repo = archivio, ig, git, repo
        self.ora = ora or adesso()
        self.dormi = pausa

    def prossimo(self):
        """Il primo contenuto approvato, scaduto e non ancora gestito."""
        for s in self.a.slot:
            cid = s.get("contenuto")
            if not cid or s.get("approvato") is not True or quando(s) > self.ora:
                continue
            if (self.a.voce(cid) or {}).get("stato") in (None, "riprova"):
                return cid
        return None

    def troppo_presto(self):
        minimo = timedelta(minutes=self.a.calendario.get("distanza_minima_minuti", 90))
        date = [datetime.fromisoformat(v["pubblicato_il"])
                for v in self.a.voci().values() if v.get("pubblicato_il")]
        return bool(date) and self.ora - max(date) < minimo

    def gia_online(self, cid):
        testo = normale(self.a.post(cid)["didascalia"])
        return next((m for m in self.ig.recenti() if normale(m.get("caption")) == testo), None)

    def segna_pubblicato(self, cid, media=None, mid=None):
        media = media or {}
        if mid:
            try:
                media = self.ig.leggi(mid, fields="id,permalink")
            except (ErroreAPI, EsitoIgnoto):
                media = {"id": mid}
        # L'ora vera del post se Instagram la fornisce, altrimenti adesso.
        ts = media.get("timestamp")
        il = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z") if ts else adesso()
        self.a.scrivi(cid, stato="pubblicato", media_id=media.get("id"),
                      link=media.get("permalink"), pubblicato_il=il.isoformat(timespec="seconds"),
                      errore=None)
        self.git.salva("Registro: pubblicato " + cid)
        print("Pubblicato:", cid, media.get("permalink") or "")

    def ferma_tutto(self, errore):
        self.a.file_pausa.write_text(
            "Pubblicazione in pausa dal %s.\n%s\nRisolvere la causa e poi cancellare questo file.\n"
            % (adesso().isoformat(timespec="seconds"), errore), encoding="utf-8")

    def fallito(self, cid, errore, stato, **extra):
        """Annota l'errore (solo codici: il registro e' pubblico) e segnala il guasto."""
        if isinstance(errore, ErroreAPI) and errore.blocco:
            self.ferma_tutto(errore)
        self.a.scrivi(cid, stato=stato, errore=str(errore), **extra)
        self.git.salva("Registro: problema con " + cid)
        print("ERRORE con %s: %s. Stato: %s." % (cid, errore, stato))
        return 1

    def invia(self, cid, contenitore):
        """Pubblica un contenitore gia' registrato come 'invio'."""
        try:
            mid = self.ig.pubblica(contenitore)
        except ErroreAPI as e:
            return self.fallito(cid, e, "invio")
        except EsitoIgnoto as e:
            self.dormi(60)
            try:
                if self.ig.stato(contenitore) == "PUBLISHED":
                    self.segna_pubblicato(cid, media=self.gia_online(cid))
                    return 0
            except (ErroreAPI, EsitoIgnoto):
                pass
            return self.fallito(cid, e, "invio")
        self.segna_pubblicato(cid, mid=mid)
        return 0

    def riprendi(self, cid, voce):
        """Chiude un invio rimasto a meta' in un'esecuzione precedente."""
        post = self.gia_online(cid)
        try:
            stato = self.ig.stato(voce["contenitore"])
        except ErroreAPI as e:
            if e.blocco:
                raise
            stato = "non trovato"
        if post or stato == "PUBLISHED":
            self.segna_pubblicato(cid, media=post)
            return 0
        n = voce.get("invii", 1)
        if stato != "FINISHED" or n >= TENTATIVI:
            return self.fallito(
                cid, "invio non riuscito, contenitore %s, tentativi %d" % (stato, n),
                "da_controllare")
        self.a.scrivi(cid, invii=n + 1)
        self.git.salva("Registro: nuovo tentativo per " + cid)
        return self.invia(cid, voce["contenitore"])

    def esegui(self):
        if self.a.calendario.get("attiva") is not True:
            print("Pubblicazione disattivata: non faccio nulla.")
            return 0
        if self.a.file_pausa.exists():
            print("In pausa per un problema: vedi registro/PAUSA.txt.")
            return 0
        in_corso = [(c, v) for c, v in self.a.voci().items() if v["stato"] == "invio"]
        cid = None if in_corso else self.prossimo()
        if not in_corso and (not cid or self.troppo_presto()):
            print("Niente da pubblicare adesso.")
            return 0
        try:
            self.ig.collega()
            if in_corso:
                return self.riprendi(*in_corso[0])
        except ErroreAPI as e:
            if e.blocco:
                self.ferma_tutto(e)
                self.git.salva("Registro: pubblicazione in pausa")
            print("ERRORE:", e)
            return 1
        except EsitoIgnoto as e:
            print("ERRORE temporaneo:", e)
            return 1

        guai = self.a.problemi_contenuto(cid)
        if guai:
            return self.fallito(cid, "; ".join(guai), "da_controllare")
        n = (self.a.voce(cid) or {}).get("preparazioni", 0) + 1
        try:
            post = self.gia_online(cid)
            if post:
                self.segna_pubblicato(cid, media=post)
                return 0
            contenitore = self.prepara(cid)
        except (ErroreAPI, EsitoIgnoto) as e:
            # Nulla e' online: si puo' riprovare alla prossima esecuzione.
            return self.fallito(cid, e, "riprova" if n < PREPARAZIONI else "da_controllare",
                                preparazioni=n)
        self.a.scrivi(cid, stato="invio", contenitore=contenitore, invii=1, preparazioni=n)
        self.git.salva("Registro: invio di " + cid)
        return self.invia(cid, contenitore)

    def prepara(self, cid):
        p, dir_ = self.a.post(cid), self.a.cartella(cid)
        ia = p.get("generato_con_ia", False)
        base = "https://raw.githubusercontent.com/%s/%s/contenuti/%s/" % (
            self.repo, self.git.commit(), cid)
        if p["tipo"] == "reel":
            cop = p.get("copertina")
            return self.ig.prepara_reel(dir_ / p["media"][0], p["didascalia"],
                                        p.get("copertina_ms", 0), ia, base + cop if cop else None)
        return self.ig.prepara_carosello([base + m for m in p["media"]], p["didascalia"],
                                         p.get("testi_alternativi", []), ia)


def main():
    a = Archivio(RADICE)
    if a.calendario.get("attiva") is True and os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Si pubblica solo dal ramo main.")
    ig = Instagram(os.environ.get("IG_TOKEN", "").strip(), puo_pubblicare=True)
    return Redazione(a, ig, Git(RADICE), os.environ["GITHUB_REPOSITORY"]).esegui()


if __name__ == "__main__":
    sys.exit(main())
