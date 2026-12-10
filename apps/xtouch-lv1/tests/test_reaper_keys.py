"""Test : touches WRITE / READ / TRIM -> REAPER LV1 (demande de Joseph du 2026-12-09). Dossier d'échange temporaire,
REAPER simulé par l'écriture de reaper_state.txt (le côté Lua est essayé à part dans un faux REAPER).
    py tests/test_reaper_keys.py <dossier des sources>"""
import os
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, sys.argv[1])
import reaper_scenes as RS
from bridge.reaper import ReaperKeys
from surface.notes import NOTE_READ_OFF, NOTE_TRIM, NOTE_WRITE

OK = True


def check(name, cond, info=""):
    global OK
    print(("ok     " if cond else "ÉCHEC  ") + name + (("  " + str(info)) if info else ""))
    OK = OK and bool(cond)


def wait(cond, secs=2.0):
    t0 = time.time()
    while time.time() - t0 < secs:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.on_b = False


class Surf:
    master_unit = 1


d = tempfile.mkdtemp()
try:
    def reaper_writes(arm, mon, n, msg, t):
        with open(os.path.join(d, RS.RS_FILE), "w", encoding="utf-8", newline="\n") as f:
            f.write("arm\t%d\nmon\t%d\nmsg\t%d\t%s\nt\t%d\n" % (arm, mon, n, msg, t))

    def last_cmd():
        try:
            return open(os.path.join(d, RS.XT_CMD_FILE), encoding="utf-8").read()
        except OSError:
            return ""

    reaper_writes(0, 0, 5, "ARM ALL ON (3 tracks)", 1)            # vieille réponse : jamais réaffichée
    sb = RS.SceneBridge(folder=d, poll=0.02)
    said = []
    st = State()
    keys = ReaperKeys(st, sb, said.append)
    press = lambda note, unit=1: keys.on_midi(unit, 0x90, note, 127, 0, [], Surf())

    time.sleep(0.2)
    keys.tick()
    check("vieille réponse de REAPER au démarrage : pas affichée", said == [], said)
    check("REAPER vu vivant", sb.reaper_fresh())

    check("autre unité (Extender) : pas pour nous", press(NOTE_WRITE, unit=2) is False and last_cmd() == "")
    check("WRITE : « arm » envoyé", press(NOTE_WRITE) and last_cmd().endswith("\tarm\n"), repr(last_cmd()))
    check("en attente : WRITE clignote", "arm" in keys.pending)
    reaper_writes(1, 0, 6, "ARM ALL ON (3 tracks)", 2)
    check("réponse de REAPER affichée", wait(lambda: (keys.tick() or True) and said == ["ARM ALL ON (3 tracks)"]), said)
    check("voyant WRITE allumé (toutes armées), READ éteint",
          keys.leds()[NOTE_WRITE] is True and keys.leds()[NOTE_READ_OFF] is False and not keys.pending, keys.leds())

    press(NOTE_READ_OFF)
    check("READ : « mon » envoyé", last_cmd().endswith("\tmon\n"), repr(last_cmd()))
    press(NOTE_TRIM)
    check("TRIM : « sync » envoyé", last_cmd().endswith("\tsync\n"), repr(last_cmd()))
    keys.pending.clear()

    st.on_b = True
    before = last_cmd()
    press(NOTE_WRITE)
    press(NOTE_READ_OFF)
    check("en B : WRITE et READ refusés ici, rien envoyé", last_cmd() == before and said[-2:] == [
        "ARM ALL: refused in B (virtual soundcheck)", "MONITOR: refused in B (virtual soundcheck)"], said[-2:])
    press(NOTE_TRIM)
    check("en B : TRIM (synchro) envoyé", last_cmd() != before and last_cmd().endswith("\tsync\n"))
    st.on_b = False

    keys.pending["sync"] = time.monotonic() - 10                  # REAPER muet
    keys.tick()
    check("pas de réponse en 3 s : dit", said[-1].startswith("SYNC: no answer from REAPER"), said[-1])

    time.sleep(RS.RS_MAX_AGE + 0.3)                                # REAPER fermé : fichier figé
    check("REAPER fermé : voyants éteints", not sb.reaper_fresh() and keys.leds()[NOTE_WRITE] is False, keys.leds())

    nokeys = ReaperKeys(st, None, said.append)                     # XTouch-LV1 sans REAPER LV1
    nokeys.on_midi(1, 0x90, NOTE_TRIM, 127, 0, [], Surf())
    check("sans REAPER : dit, rien de cassé", said[-1] == "SYNC: no REAPER", said[-1])
    sb.stop_flag = True
finally:
    time.sleep(0.1)
    shutil.rmtree(d, ignore_errors=True)
print("OK" if OK else "ÉCHEC")
sys.exit(0 if OK else 1)
