"""Test du contrat « mode hub » : états reçus par le hub, arrêt propre par événement.

1. superhub_client -> Recepteur (UDP local), fraîcheur, aucun envoi sans hub ;
2. faux module lancé par le hub : son état arrive (variables SUPERHUB_ETAT / SUPERHUB_ID transmises) ;
3. [si C:\\superbridge existe] le VRAI super bridge, avec des réglages de test qui ne visent aucun appareil
   (127.0.0.1, ports fermés, annonces sur un autre port) : état « orange, 0/2 surfaces », puis arrêt propre (code 0).
   Sauté si un super bridge tourne déjà sur ce PC (on ne touche jamais au vrai).

    py tests/test_contrat.py
"""
import json
import os
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
import superhub_client  # noqa: E402
from superhub import modules as M  # noqa: E402
from superhub.recepteur import Recepteur  # noqa: E402

ok, pourquoi = True, []
journal = []


def check(nom, cond):
    global ok
    if not cond:
        pourquoi.append(nom)
    ok = ok and cond


def attendre(cond, delai=10.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.1)
    return False


rec = Recepteur(0, log=journal.append)

# 1. client -> récepteur
r = superhub_client.Rapporteur("essai", adresse=rec.adresse)
check("envoi", r.envoyer("orange", "Hello", [("A", 1)]))
check("reçu", attendre(lambda: rec.dernier("essai") is not None, 3))
m = rec.dernier("essai") or {}
check("contenu", m.get("niveau") == "orange" and m.get("texte") == "Hello" and m.get("details") == [["A", "1"]]
      and m.get("pid") == os.getpid())
check("sans hub : rien", not superhub_client.Rapporteur("x", adresse="").actif)
os.environ.pop("SUPERHUB_ETAT", None)
check("sans variable : rien", not superhub_client.Rapporteur("x").actif)
rec.derniers["vieux"] = (time.monotonic() - 10, {"id": "vieux"})
check("état périmé ignoré", rec.dernier("vieux") is None)

# 2. faux module lancé par le hub : son état arrive
sorties = tempfile.mkdtemp(prefix="superhub_contrat_")
d = M.definitions_demo(sys.executable, ICI)[0]
d["detect"]["mutex"] += "_%d" % os.getpid()
d["cmd"][3] = d["detect"]["mutex"]
mod = M.Module(dict(d, id="faux"), sorties, journal.append, rec)
mod.demarrer()
mod.attendre_demarrage(8)
check("faux : état reçu", attendre(lambda: (mod.rafraichir(), mod.rapport())[1] is not None, 5))
check("faux : texte", (mod.rapport() or {}).get("texte") == "Fake module OK")
mod.arreter()
check("faux : arrêté, état oublié", mod.etat == M.ARRETE and rec.dernier("faux") is None)

# 3. le vrai super bridge, réglages de test
SB = r"C:\superbridge\superbridge.py"
if not os.path.exists(SB):
    print("(super bridge absent : partie 3 sautée)")
elif M.detecte({"detect": {"mutex": "Local\\pavjs_superbridge_coeur"}}):
    print("(un super bridge tourne déjà sur ce PC : partie 3 sautée, on n'y touche pas)")
else:
    cfg = {"mode_depart": "lumiere",
           "xtouch": {"carte": "auto", "ext_a_gauche": True, "devices": [
               {"kind": "main", "name": "X-TOUCH", "ip": "127.0.0.1", "port": 1, "actif": True},
               {"kind": "ext", "name": "X-TOUCH-EXT", "ip": "127.0.0.1", "port": 3, "actif": True}]},
           "lv1": {"ip": "127.0.0.1", "port": 5}, "qlc": {"ip": "127.0.0.1", "port": 7},
           "verrou": {"port": 9399, "pairs": []}}
    fcfg = os.path.join(sorties, "superbridge_test.json")
    with open(fcfg, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    sb = [x for x in M.definitions() if x["id"] == "superbridge"][0]
    sb["cmd"] = [sys.executable, "-I", SB, "--config", fcfg, "--sans-icone"]
    mod = M.Module(sb, sorties, journal.append, rec)
    check("sb lancé", mod.demarrer())
    check("sb en marche", mod.attendre_demarrage(15) == M.MARCHE)
    check("sb état reçu", attendre(lambda: (mod.rafraichir(), mod.rapport())[1] is not None, 10))
    rp = mod.rapport() or {}
    print("  état du super bridge :", rp.get("niveau"), "|", rp.get("texte"), "|", rp.get("details"))
    check("sb orange 0/2", rp.get("niveau") == "orange" and "0/2 surfaces" in rp.get("texte", ""))
    p = mod.proc
    mod.arreter()
    check("sb arrêt propre", any("Super Bridge : arrêt propre demandé" in l for l in journal)
          and not any("Super Bridge : arrêt forcé" in l for l in journal))
    check("sb code 0", p.returncode == 0 and mod.etat == M.ARRETE)

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
