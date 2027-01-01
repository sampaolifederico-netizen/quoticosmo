"""Client minimo per l'API di Instagram. Solo libreria standard.

Il token viaggia solo nelle intestazioni. Le risposte di Meta non vengono mai
stampate (i link di paginazione contengono il token): si mostrano solo codici.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH = "https://graph.facebook.com/v27.0/"
UPLOAD = "https://rupload.facebook.com/ig-api-upload/v27.0/"
ACCOUNT = "quoticosmo"


class ErroreAPI(Exception):
    """Meta ha risposto con un errore: la richiesta e' stata rifiutata."""

    def __init__(self, dove, http, codice=None, sotto=None):
        self.http, self.codice, self.sotto = http, codice, sotto
        super().__init__("%s: HTTP %s, codice %s, sottocodice %s" % (dove, http, codice, sotto))

    @property
    def blocco(self):
        """Token, permessi o restrizioni: insistere puo' solo peggiorare."""
        c = self.codice or 0
        return c in (10, 102, 190, 368) or 200 <= c <= 299 or self.sotto in (2207050, 2207051)


class EsitoIgnoto(Exception):
    """Rete caduta o errore del server: non si sa se la richiesta e' passata."""


class _NienteRedirect(urllib.request.HTTPRedirectHandler):
    # urllib inoltrerebbe l'intestazione col token anche a un altro host.
    def redirect_request(self, *a, **k):
        return None


class Instagram:
    def __init__(self, token, puo_pubblicare=False):
        if not token:
            raise SystemExit("ERRORE: il secret IG_TOKEN manca o e' vuoto.")
        self._token = token
        self.puo_pubblicare = puo_pubblicare
        self._rete = urllib.request.build_opener(_NienteRedirect)
        self.id = None

    def _invia(self, dove, req, timeout=60):
        try:
            with self._rete.open(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                corpo = json.load(e)
                err = corpo.get("error", {})
            except (ValueError, AttributeError, OSError):
                corpo, err = {}, {}
            if not isinstance(err, dict):
                err = {}
            if not err and isinstance(corpo.get("debug_info"), dict):
                # Il caricamento video risponde in un formato suo.
                d = corpo["debug_info"]
                testo = ("%s: %s" % (d.get("type"), d.get("message"))).replace(self._token, "***")
                dove += " (%s)" % testo[:200]
            if e.code >= 500 or not err.get("code"):
                raise EsitoIgnoto("%s: HTTP %s, codice %s, sottocodice %s" % (
                    dove, e.code, err.get("code"), err.get("error_subcode"))) from None
            raise ErroreAPI(dove, e.code, err["code"], err.get("error_subcode")) from None
        except (OSError, ValueError) as e:
            raise EsitoIgnoto("%s: %s" % (dove, type(e).__name__)) from None

    def leggi(self, percorso, **campi):
        url = GRAPH + percorso + ("?" + urllib.parse.urlencode(campi) if campi else "")
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + self._token})
        return self._invia("lettura " + percorso.split("/")[-1], req)

    def _scrivi(self, percorso, **campi):
        req = urllib.request.Request(
            GRAPH + percorso, data=urllib.parse.urlencode(campi).encode(),
            headers={"Authorization": "Bearer " + self._token}, method="POST")
        return self._invia("invio " + percorso.split("/")[-1], req)

    def collega(self):
        """Trova quoticosmo; si ferma se il token vede un altro account."""
        dati = self.leggi("me/assigned_instagram_accounts", fields="id,username").get("data", [])
        if [a.get("username") for a in dati] != [ACCOUNT]:
            raise SystemExit("ERRORE: il token non vede soltanto quoticosmo. Mi fermo.")
        self.id = dati[0]["id"]

    def recenti(self):
        return self.leggi(self.id + "/media", fields="id,caption,permalink,timestamp",
                          limit=50).get("data", [])

    # --- contenitori: preparano il contenuto, NON lo mettono online ---

    def prepara_reel(self, video, didascalia, copertina_ms=0, ia=False, copertina=None):
        campi = dict(media_type="REELS", upload_type="resumable", caption=didascalia,
                     share_to_feed="true", thumb_offset=copertina_ms)
        if copertina:
            campi["cover_url"] = copertina
        if ia:
            campi["is_ai_generated"] = "true"
        cont = self._scrivi(self.id + "/media", **campi)["id"]
        with open(video, "rb") as f:
            req = urllib.request.Request(UPLOAD + cont, data=f, method="POST", headers={
                "Authorization": "OAuth " + self._token, "offset": "0",
                "file_size": str(os.path.getsize(video)),
                "Content-Length": str(os.path.getsize(video)),
                "Content-Type": "application/octet-stream"})
            if not self._invia("caricamento video", req, timeout=300).get("success"):
                raise EsitoIgnoto("caricamento video: esito negativo")
        self.attendi(cont)
        return cont

    def prepara_carosello(self, indirizzi, didascalia, alt=(), ia=False):
        figli = []
        for i, url in enumerate(indirizzi):
            campi = dict(image_url=url, is_carousel_item="true")
            if i < len(alt):
                campi["alt_text"] = alt[i]
            figli.append(self._scrivi(self.id + "/media", **campi)["id"])
        for f in figli:
            self.attendi(f)
        campi = dict(media_type="CAROUSEL", children=",".join(figli), caption=didascalia)
        if ia:
            campi["is_ai_generated"] = "true"
        cont = self._scrivi(self.id + "/media", **campi)["id"]
        self.attendi(cont)
        return cont

    def stato(self, contenitore):
        return self.leggi(contenitore, fields="status_code").get("status_code")

    def attendi(self, contenitore, minuti=10):
        fine = time.monotonic() + minuti * 60
        while True:
            s = self.stato(contenitore)
            if s == "FINISHED":
                return
            if s in ("ERROR", "EXPIRED"):
                raise EsitoIgnoto("preparazione del contenuto: stato " + s)
            if time.monotonic() > fine:
                raise EsitoIgnoto("preparazione del contenuto: tempo scaduto")
            time.sleep(15)

    # --- unico punto di tutto il progetto che mette qualcosa online ---

    def pubblica(self, contenitore):
        if not self.puo_pubblicare:
            raise RuntimeError("pubblicazione non consentita in questa modalita'")
        return self._scrivi(self.id + "/media_publish", creation_id=contenitore)["id"]
