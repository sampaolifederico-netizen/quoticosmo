"""Calendario, contenuti e registro: lettura e controlli."""
import json
import shutil
import struct
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
STATI = ("riprova", "invio", "pubblicato", "da_controllare")


def adesso():
    return datetime.now(timezone.utc)


def quando(slot):
    return datetime.strptime(slot["quando"], "%Y-%m-%dT%H:%M").replace(tzinfo=ROMA)


def normale(testo):
    return " ".join((testo or "").split())


def jpeg(percorso):
    """(larghezza, altezza) di un JPEG, oppure None."""
    b = percorso.read_bytes()
    if b[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(b) and b[i] == 0xFF:
        m, n = b[i + 1], struct.unpack(">H", b[i + 2:i + 4])[0]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            return w, h
        i += 2 + n
    return None


class Archivio:
    def __init__(self, radice):
        self.radice = Path(radice)
        self.calendario = self._json("calendario.json")
        self.slot = self.calendario["uscite"]

    def _json(self, nome):
        return json.loads((self.radice / nome).read_text(encoding="utf-8"))

    def cartella(self, cid):
        return self.radice / "contenuti" / cid

    def post(self, cid):
        return self._json("contenuti/%s/post.json" % cid)

    # --- registro: un file per contenuto, cosi' non ci sono conflitti in git ---

    def voce(self, cid):
        p = self.radice / "registro" / (cid + ".json")
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def voci(self):
        return {p.stem: json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((self.radice / "registro").glob("*.json"))}

    def scrivi(self, cid, **dati):
        v = dict(self.voce(cid) or {}, **dati)
        v["aggiornato"] = adesso().isoformat(timespec="seconds")
        p = self.radice / "registro" / (cid + ".json")
        p.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @property
    def file_pausa(self):
        return self.radice / "registro" / "PAUSA.txt"

    # --- controlli ---

    def problemi_contenuto(self, cid):
        dir_ = self.cartella(cid)
        if not (dir_ / "post.json").exists():
            return ["manca contenuti/%s/post.json" % cid]
        try:
            p = self.post(cid)
        except ValueError:
            return ["%s: post.json non valido" % cid]
        err = []
        testo, media, tipo = p.get("didascalia", ""), p.get("media", []), p.get("tipo")
        if not testo.strip():
            err.append("didascalia vuota")
        if "da aggiungere" in testo.lower():
            err.append("la didascalia contiene una nota di lavoro")
        # Instagram conta i caratteri in UTF-16: un'emoji ne vale due.
        if len(testo.encode("utf-16-le")) // 2 > 2200:
            err.append("didascalia oltre 2200 caratteri")
        if testo.count("#") > 30:
            err.append("piu' di 30 hashtag")
        cop = p.get("copertina")
        for m in media + ([cop] if cop else []):
            if "/" in m or not (dir_ / m).is_file():
                err.append("manca il file " + m)
        if not err and tipo == "reel":
            if len(media) != 1 or not media[0].endswith(".mp4"):
                err.append("un reel vuole un solo file .mp4")
            else:
                err += self._video(dir_ / media[0])
                if cop and (not jpeg(dir_ / cop) or (dir_ / cop).stat().st_size > 8_000_000):
                    err.append("la copertina deve essere un JPEG sotto gli 8 MB")
        elif not err and tipo == "carosello":
            if not 2 <= len(media) <= 10:
                err.append("un carosello vuole da 2 a 10 immagini")
            for m in media:
                dim = jpeg(dir_ / m)
                if not dim:
                    err.append(m + " non e' un JPEG")
                elif not (320 <= dim[0] <= 1440 and 0.8 <= dim[0] / dim[1] <= 1.91):
                    err.append("%s: dimensioni %dx%d non accettate" % (m, *dim))
                if (dir_ / m).stat().st_size > 8_000_000:
                    err.append(m + " supera 8 MB")
            if any(len(a) > 1000 for a in p.get("testi_alternativi", [])):
                err.append("testo alternativo oltre 1000 caratteri")
        elif tipo not in ("reel", "carosello"):
            err.append("tipo sconosciuto: %s" % tipo)
        return ["%s: %s" % (cid, e) for e in err]

    @staticmethod
    def _video(f):
        if f.stat().st_size > 95_000_000:
            return ["video oltre 95 MB: GitHub non lo accetta"]
        if not shutil.which("ffprobe"):
            return []
        out = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(f)],
            capture_output=True, check=True).stdout)
        codec = {s["codec_type"]: s["codec_name"] for s in out["streams"]}
        err = []
        if codec.get("video") not in ("h264", "hevc"):
            err.append("video non H.264/HEVC")
        if codec.get("audio", "aac") != "aac":
            err.append("audio non AAC")
        if not 3 <= float(out["format"]["duration"]) <= 900:
            err.append("durata fuori dai limiti (3 s - 15 min)")
        return err

    def controlla(self):
        """Restituisce (errori, avvisi). Un contenuto non approvato da' solo avvisi."""
        err, avv, visti, testi, prima = [], [], set(), {}, None
        if not isinstance(self.calendario.get("attiva"), bool):
            err.append("calendario: 'attiva' deve essere true o false")
        for s in self.slot:
            try:
                t = quando(s)
            except (ValueError, KeyError, TypeError):
                err.append("data non valida: %s" % s.get("quando"))
                continue
            if prima and t <= prima:
                err.append("uscite non in ordine: %s" % s["quando"])
            prima = t
            cid = s.get("contenuto")
            if not isinstance(s.get("approvato", False), bool):
                err.append("%s: 'approvato' deve essere true o false" % s["quando"])
            if not cid:
                if s.get("approvato"):
                    err.append("%s: approvato ma senza contenuto" % s["quando"])
                continue
            if cid in visti:
                err.append("%s compare due volte nel calendario" % cid)
            visti.add(cid)
            guai = self.problemi_contenuto(cid)
            (err if s.get("approvato") else avv).extend(guai)
            if not guai:
                n = normale(self.post(cid)["didascalia"])
                if n in testi:
                    err.append("%s e %s hanno la stessa didascalia" % (cid, testi[n]))
                testi[n] = cid
        for cid, v in self.voci().items():
            if v.get("stato") not in STATI:
                err.append("registro: stato sconosciuto per " + cid)
        return err, avv
