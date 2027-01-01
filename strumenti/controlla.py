"""Controlla calendario e contenuti. Non usa la rete ne' il token."""
import re
import sys
from pathlib import Path

from archivio import Archivio

RADICE = Path(__file__).resolve().parent.parent
a = Archivio(RADICE)
errori, avvisi = a.controlla()
flusso = (RADICE / ".github/workflows/pubblica.yml").read_text(encoding="utf-8")
if bool(re.search(r"^  schedule:", flusso, re.M)) != a.calendario["attiva"]:
    errori.append("'attiva' nel calendario e 'schedule' in pubblica.yml non concordano")
for s in a.slot:
    v = a.voce(s["contenuto"]) if s.get("contenuto") else None
    print("%s  %-32s %s" % (s["quando"], s.get("contenuto") or "(libero)",
                            v["stato"] if v else "approvato" if s.get("approvato") else "-"))
print("\nPubblicazione", "ATTIVA" if a.calendario["attiva"] else "disattivata")
for x in avvisi:
    print("avviso:", x)
for x in errori:
    print("ERRORE:", x)
sys.exit(bool(errori))
