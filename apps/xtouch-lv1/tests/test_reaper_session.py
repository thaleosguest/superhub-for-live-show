"""Test : R4 session automatique (2026-12-10) côté pont : nom de la session LV1 lu dans les titres de fenêtres, envoyé
à REAPER dans lv1_state.txt (« show »). Dossier temporaire, aucune vraie fenêtre ni vrai fichier d'échange."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reaper_scenes as RS  # noqa: E402

ok = True


def check(nom, cond, detail=""):
    global ok
    print("%-6s %s %s" % ("ok" if cond else "ÉCHEC", nom, detail))
    ok = ok and cond


N = RS.lv1_session_name
check("titre avec étoile", N(["Explorateur", "eMotion LV1 : Concert Paris*"]) == "Concert Paris")
check("titre sans étoile", N(["eMotion LV1 : Répétition 12"]) == "Répétition 12")
check("LV1 sans session", N(["eMotion LV1"]) == "")
check("pas de LV1", N(["REAPER", "SuperHub"]) == "")
check("tabulation retirée", N(["eMotion LV1 : A\tB"]) == "A B")

d = tempfile.mkdtemp()
try:
    sb = RS.SceneBridge(folder=d, poll=0.05)
    sb.write_state(False, 0, sel=-1, show="Concert Paris")
    txt = open(os.path.join(d, RS.STATE_FILE), encoding="utf-8").read()
    check("lv1_state.txt porte « show »", "show\tConcert Paris\n" in txt and txt.split("\n")[-2].startswith("t\t"),
          repr(txt))
    check("autre session : réécrit aussitôt", sb.write_state(False, 0, sel=-1, show="Autre") is True)
    sb.write_state(False, 0, sel=-1, show="")
    txt = open(os.path.join(d, RS.STATE_FILE), encoding="utf-8").read()
    check("session inconnue : pas de ligne « show »", "show" not in txt, repr(txt))
    sb.stop_flag = True
finally:
    shutil.rmtree(d, ignore_errors=True)

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
