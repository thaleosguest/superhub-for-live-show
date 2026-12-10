"""Test : R3 sélection croisée LV1 <-> REAPER (2026-12-10). Sélection du pont -> « sel » dans lv1_state.txt ; piste
cliquée dans REAPER (« sel » de reaper_state.txt) -> sélection du pont, sans prendre l'écho de notre propre envoi.
REAPER simulé par l'écriture de reaper_state.txt, dans un dossier temporaire (jamais le vrai dossier d'échange)."""
import os
import queue
import shutil
import sys
import tempfile
import time

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reaper_scenes as RS  # noqa: E402

ok = True


def check(nom, cond, detail=""):
    global ok
    print("%-6s %s %s" % ("ok" if cond else "ÉCHEC", nom, detail))
    ok = ok and cond


d = tempfile.mkdtemp()
n = [0]


def reaper_writes(sel):
    n[0] += 1
    with open(os.path.join(d, RS.RS_FILE), "w", encoding="utf-8", newline="\n") as f:
        f.write("arm\t0\nmon\t0\nmsg\t1\t\nsel\t%d\nt\t%d\n" % (sel, n[0]))


def recues(attente=0.25):
    time.sleep(attente)
    out = []
    while True:
        try:
            out.append(sb.selections.get_nowait())
        except queue.Empty:
            return out


try:
    reaper_writes(4)                                       # sélection déjà là au démarrage : simple référence
    sb = RS.SceneBridge(folder=d, poll=0.02)
    check("sélection de REAPER au démarrage : ignorée", recues() == [])

    sb.write_state(False, 0, sel=7)
    txt = open(os.path.join(d, RS.STATE_FILE), encoding="utf-8").read()
    check("lv1_state.txt porte « sel 7 »", "sel\t7\n" in txt and txt.endswith("\n") and txt.split("\n")[-2].startswith("t\t"),
          repr(txt))
    check("même état : pas réécrit", sb.write_state(False, 0, sel=7) is False)
    check("autre sélection : réécrit aussitôt", sb.write_state(False, 0, sel=8) is True)
    check("sélection hors entrées : -1", sb.write_state(False, 0, sel=-1) and "sel\t-1\n" in
          open(os.path.join(d, RS.STATE_FILE), encoding="utf-8").read())

    reaper_writes(8)                                       # REAPER renvoie ce qu'on vient d'envoyer : écho
    check("écho de notre envoi : ignoré", recues() == [])
    reaper_writes(11)                                      # clic dans REAPER sur la piste de l'entrée 12
    check("clic dans REAPER : sélection reçue", recues() == [11])
    reaper_writes(11)
    check("même sélection : pas redite", recues() == [])
    reaper_writes(-1)                                      # piste qui n'est pas de la LV1
    check("piste hors LV1 : rien", recues() == [])
    sb.sel_sent.clear()
    reaper_writes(8)
    check("après le délai d'écho : reçue", recues() == [8])
finally:
    try:
        sb.stop_flag = True
    except NameError:
        pass
    time.sleep(0.05)
    shutil.rmtree(d, ignore_errors=True)

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
