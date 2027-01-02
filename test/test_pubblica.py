"""Scenari di pubblicazione con un Instagram finto e un git vero."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "strumenti"))
from aggiungi import aggiungi, sostituisci  # noqa: E402
from archivio import ROMA, Archivio  # noqa: E402
from instagram import ErroreAPI, EsitoIgnoto, Instagram  # noqa: E402
from pubblica import Git, Redazione  # noqa: E402
import sveglia  # noqa: E402

ORA = datetime(2026, 12, 1, 12, 10, tzinfo=ROMA)


class Finto(Instagram):
    """Sostituisce solo le chiamate di rete."""

    def __init__(self):
        super().__init__("segreto", puo_pubblicare=True)
        self.online, self.contenitori, self.prepara_err, self.pubblica_err = [], {}, None, None
        self.pubblica_comunque = False

    def collega(self):
        self.id = "1"

    def recenti(self):
        return self.online

    def _nuovo(self, testo):
        if self.prepara_err:
            raise self.prepara_err
        c = "c%d" % (len(self.contenitori) + 1)
        self.contenitori[c] = ["FINISHED", testo]
        return c

    def prepara_reel(self, video, didascalia, *a):
        return self._nuovo(didascalia)

    def prepara_carosello(self, indirizzi, didascalia, *a):
        self.indirizzi = indirizzi
        return self._nuovo(didascalia)

    def stato(self, c):
        return self.contenitori[c][0]

    def leggi(self, percorso, **k):
        return next(m for m in self.online if m["id"] == percorso)

    def pubblica(self, c):
        if not self.pubblica_err or self.pubblica_comunque:
            assert self.contenitori[c][0] == "FINISHED"
            self.contenitori[c][0] = "PUBLISHED"
            self.online.append({"id": "m" + c, "caption": self.contenitori[c][1],
                                "permalink": "https://instagram.com/p/" + c})
        if self.pubblica_err:
            raise self.pubblica_err
        return "m" + c


class Scenari(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.remoto, self.r = self.tmp / "remoto.git", self.tmp / "copia"
        self.git("init", "-q", "--bare", "-b", "main", str(self.remoto), cwd=self.tmp)
        self.git("init", "-q", "-b", "main", str(self.r), cwd=self.tmp)
        self.git("remote", "add", "origin", str(self.remoto))
        (self.r / "registro").mkdir()
        for cid, tipo, media in (("uno", "reel", ["video.mp4"]),
                                 ("due", "carosello", ["immagine-1.jpg", "immagine-2.jpg"])):
            d = self.r / "contenuti" / cid
            d.mkdir(parents=True)
            for m in media:
                shutil.copy(RADICE / "prove" / m, d)
            (d / "post.json").write_text(json.dumps(
                {"tipo": tipo, "media": media, "didascalia": "Testo " + cid}))
        self.calendario()
        self.git("add", ".")
        self.commit("inizio")
        self.git("push", "-q", "origin", "main")
        self.ig = Finto()

    def git(self, *a, cwd=None):
        return subprocess.run(["git", *a], cwd=cwd or self.r, check=True,
                              capture_output=True, text=True).stdout

    def commit(self, m):
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", m)

    def calendario(self, attiva=True, approvato=True):
        (self.r / "calendario.json").write_text(json.dumps({
            "attiva": attiva, "distanza_minima_minuti": 90, "uscite": [
                {"quando": "2026-12-01T12:00", "contenuto": "uno", "approvato": approvato},
                {"quando": "2026-12-01T12:05", "contenuto": "due", "approvato": approvato}]}))

    def vai(self, ora=ORA):
        with redirect_stdout(io.StringIO()) as out:
            r = Redazione(Archivio(self.r), self.ig, Git(self.r), "a/b", ora, lambda s: None).esegui()
        self.testo = out.getvalue()
        return r

    def remoto_voce(self, cid):
        return json.loads(self.git("show", "main:registro/%s.json" % cid, cwd=self.remoto))

    def voce(self, cid="uno"):
        return Archivio(self.r).voce(cid)

    def test_spenta_o_non_approvato_o_presto(self):
        self.calendario(attiva=False)
        self.vai()
        self.calendario(approvato=False)
        self.vai()
        self.calendario()
        self.vai(ORA - timedelta(hours=1))
        self.assertEqual(self.ig.contenitori, {})

    def test_uno_alla_volta_e_mai_due_volte(self):
        self.assertEqual(self.vai(), 0)
        self.assertEqual(self.remoto_voce("uno")["stato"], "pubblicato")
        vera = datetime.fromisoformat(self.voce()["pubblicato_il"])
        self.vai(vera + timedelta(minutes=30))
        self.assertEqual(len(self.ig.online), 1)  # distanza minima
        self.vai(vera + timedelta(minutes=95))
        self.assertEqual([m["caption"] for m in self.ig.online], ["Testo uno", "Testo due"])
        self.assertIn("/contenuti/due/immagine-1.jpg", self.ig.indirizzi[0])
        self.vai(vera + timedelta(days=2))
        self.assertEqual(len(self.ig.online), 2)

    def test_esito_incerto_ma_pubblicato(self):
        self.ig.pubblica_err, self.ig.pubblica_comunque = EsitoIgnoto("rete"), True
        self.assertEqual(self.vai(), 0)
        self.assertEqual(self.voce()["stato"], "pubblicato")
        self.assertEqual(len(self.ig.online), 1)

    def test_invio_fallito_riusa_lo_stesso_contenitore(self):
        self.ig.pubblica_err = EsitoIgnoto("rete")
        self.assertEqual(self.vai(), 1)
        self.assertEqual(self.remoto_voce("uno")["stato"], "invio")
        self.ig.pubblica_err = None
        self.assertEqual(self.vai(), 0)
        self.assertEqual((len(self.ig.contenitori), len(self.ig.online)), (1, 1))

    def test_invio_sempre_fallito_si_ferma(self):
        self.ig.pubblica_err = ErroreAPI("x", 400, 9007)
        for _ in range(3):
            self.assertEqual(self.vai(), 1)
        self.vai()
        self.assertEqual(self.voce()["stato"], "da_controllare")
        self.assertEqual(self.ig.online, [])

    def test_registro_non_salvato_niente_pubblicazione(self):
        self.git("remote", "set-url", "origin", str(self.tmp / "manca"))
        with mock.patch("pubblica.time.sleep"), self.assertRaises(SystemExit):
            self.vai()
        self.assertEqual(self.ig.online, [])

    def test_registro_perso_ma_post_gia_online(self):
        self.ig.online.append({"id": "m9", "caption": "Testo  uno", "permalink": "l",
                               "timestamp": "2027-01-05T11:00:00+0000"})
        self.vai()
        self.assertEqual(self.voce()["media_id"], "m9")
        self.assertEqual(self.ig.contenitori, {})

    def test_preparazione_fallita_poi_riesce(self):
        self.ig.prepara_err = EsitoIgnoto("rete")
        self.assertEqual(self.vai(), 1)
        self.assertEqual(self.voce()["stato"], "riprova")
        self.ig.prepara_err = None
        self.assertEqual(self.vai(), 0)
        self.assertEqual(len(self.ig.online), 1)

    def test_blocco_mette_in_pausa_tutto(self):
        self.ig.prepara_err = ErroreAPI("x", 400, 190)
        self.assertEqual(self.vai(), 1)
        self.assertIn("registro/PAUSA.txt", self.git("ls-tree", "-r", "--name-only", "main", cwd=self.remoto))
        self.ig.prepara_err = None
        self.assertEqual(self.vai(), 0)
        self.assertEqual(self.ig.online, [])

    def test_main_avanzato_nel_frattempo(self):
        altra = self.tmp / "altra"
        self.git("clone", "-q", str(self.remoto), str(altra), cwd=self.tmp)
        (altra / "nuovo.txt").write_text("x")
        self.git("add", ".", cwd=altra)
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "n", cwd=altra)
        self.git("push", "-q", "origin", "main", cwd=altra)
        self.assertEqual(self.vai(), 0)
        self.assertEqual(self.remoto_voce("uno")["stato"], "pubblicato")

    def test_aggiungi_approva_la_sua_uscita(self):
        origine = self.tmp / "tre"
        shutil.copytree(self.r / "contenuti/uno", origine)
        p = json.loads((origine / "post.json").read_text())
        (origine / "post.json").write_text(json.dumps(dict(p, didascalia="Testo tre")))
        cal = json.loads((self.r / "calendario.json").read_text())
        cal["uscite"].append({"quando": "2026-12-02T12:00", "contenuto": None, "approvato": False})
        (self.r / "calendario.json").write_text(json.dumps(cal))
        self.assertEqual(aggiungi(self.r, origine, ORA), "2026-12-02T12:00")
        self.assertEqual(Archivio(self.r).controlla(), ([], []))
        with self.assertRaises(SystemExit):
            aggiungi(self.r, origine, ORA)

    def test_sostituisci_solo_prima_dell_uscita(self):
        nuovo = self.tmp / "due"
        shutil.copytree(self.r / "contenuti/due", nuovo)
        shutil.copy(nuovo / "immagine-2.jpg", nuovo / "immagine-1.jpg")
        sostituisci(self.r, nuovo)
        self.assertEqual((self.r / "contenuti/due/immagine-1.jpg").read_bytes(),
                         (nuovo / "immagine-2.jpg").read_bytes())
        Archivio(self.r).scrivi("due", stato="invio")
        with self.assertRaises(SystemExit):
            sostituisci(self.r, nuovo)

    def test_sveglia(self):
        a = lambda: Archivio(self.r)  # noqa: E731
        slot = datetime(2026, 12, 1, 12, 0, tzinfo=ROMA)
        self.assertEqual(sveglia.piano(a(), slot - timedelta(hours=2)), (True, None))
        self.assertEqual(sveglia.piano(a(), slot - timedelta(minutes=20)), (True, slot))
        self.assertEqual(sveglia.piano(a(), ORA), (True, ORA))
        for c in ("uno", "due"):
            a().scrivi(c, stato="pubblicato")
        self.assertEqual(sveglia.piano(a(), ORA), (True, None))
        self.calendario(attiva=False)
        self.assertEqual(sveglia.piano(a(), ORA), (False, None))

    def test_sveglia_senza_timer_non_gira_a_vuoto(self):
        adesso = datetime.now(ROMA)
        for minuti, giri, esito in ((0, 0, 1), (30, 1, 0)):
            creata = (adesso - timedelta(minutes=minuti)).isoformat()
            with mock.patch.dict("os.environ", CREATA=creata), \
                    mock.patch.object(sveglia, "piano", return_value=(True, None)), \
                    mock.patch.object(sveglia, "avvia") as avvia, redirect_stdout(io.StringIO()):
                self.assertEqual(sveglia.main(), esito)
            self.assertEqual(avvia.call_count, giri)

    def test_controlli_sul_contenuto(self):
        self.assertEqual(Archivio(self.r).controlla(), ([], []))
        (self.r / "contenuti/due/immagine-2.jpg").unlink()
        self.assertEqual(len(Archivio(self.r).controlla()[0]), 1)
        self.calendario(approvato=False)
        err, avv = Archivio(self.r).controlla()
        self.assertEqual((err, len(avv)), ([], 1))


class Riservatezza(unittest.TestCase):
    def test_token_mai_negli_errori_e_blocco_in_prova(self):
        ig = Instagram("segreto")
        with self.assertRaises(RuntimeError):
            ig.pubblica("c")
        corpo = io.BytesIO(json.dumps({"error": {"code": 190, "message": "token segreto"}}).encode())
        with mock.patch.object(ig._rete, "open", side_effect=urllib.error.HTTPError(
                "https://x/?access_token=segreto", 400, "segreto", {}, corpo)):
            with self.assertRaises(ErroreAPI) as c:
                ig.leggi("me")
        self.assertNotIn("segreto", str(c.exception))
        self.assertTrue(c.exception.blocco)


if __name__ == "__main__":
    unittest.main()
