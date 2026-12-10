"""Gains liés à la session LV1 (3.3), de bout en bout sur le simulateur X32 de l'appli (dans ce processus) :
enregistrement avec la session (gains, 48V, routing lus sur la console), console déréglée, session rechargée,
question, rappel vérifié sur le simulateur. APPDATA temporaire, port 10123 : rien chez Joseph n'est touché, aucune
fenêtre LV1 lue (titre simulé).
    py tests/test_lv1_sessions_sim.py
"""
import os
import shutil
import sys
import tempfile
import time

TMP = tempfile.mkdtemp()
os.environ["APPDATA"] = TMP                       # avant l'import : réglages et scènes dans le dossier de test
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x32_gain_recall as G                      # noqa: E402
from lv1 import showsession as S                 # noqa: E402

PORT = 10123
ok, pourquoi = True, []


def check(nom, cond, detail=""):
    global ok
    if not cond:
        pourquoi.append("%s %s" % (nom, detail))
    ok = ok and bool(cond)


def attendre(cond, s=5.0):
    t0 = time.time()
    while time.time() - t0 < s:
        if cond():
            return True
        time.sleep(0.05)
    return False


try:
    sim = G.X32Sim(PORT)
    sim.start()
    G.STORE = G.PresetStore(os.path.join(TMP, "x32_presets.json"))
    G.CLIENT.connect("127.0.0.1", PORT)
    check("console lue", attendre(lambda: all(g is not None for g in G.CLIENT.snapshot()["gains"]))
          and attendre(lambda: all(p is not None for p in G.CLIENT.snapshot()["phantom"])))
    title, mt, clock = ["eMotion LV1 : Concert*"], {}, [1000.0]
    L = G.LV1SHOW = S.SessionLink(S.Store(os.path.join(TMP, S.SESSIONS_FILE)), lambda: title[0], mt.get,
                                  G.lv1show_capture, G.lv1show_current, G.lv1show_recall, log=print,
                                  clock=lambda: clock[0], auto=False)
    L.tick()
    g0, p6, in0 = sim.gain[0], sim.phantom[6], sim.nodes["/config/routing/IN"]
    mt["Concert"] = clock[0] = 2000.0
    title[0] = "eMotion LV1 : Concert"                    # Ctrl+S dans la LV1
    L.tick()
    e = L.store.get("Concert")
    check("gardé avec la session", e and e["gains"]["0"] == g0 and e["phantom"]["6"] == p6
          and e["routing"][0]["nodes"]["/config/routing/IN"] == in0, e and e["routing"])
    # la console est déréglée (autre groupe), puis on recharge « Concert » dans la LV1
    G.CLIENT.set_gain(0, 50.0)
    G.CLIENT.set_phantom(6, 0)
    G.CLIENT.apply_routing({"/config/routing/IN": "A1-8 A9-16 A17-24 A25-32 AN1-6"}, "test")
    check("console déréglée", attendre(lambda: sim.gain[0] == 50.0 and sim.phantom[6] == 0
                                       and sim.nodes["/config/routing/IN"].startswith("A1-8")))
    title[0] = "eMotion LV1 : Autre"
    clock[0] = 3000.0
    L.tick()
    title[0] = "eMotion LV1 : Concert"
    clock[0] = 4000.0
    L.tick()
    o = L.status()["offer"]
    check("question", o and o["diff"]["gains"] == [0] and o["diff"]["phantom_off"] == []
          and o["diff"]["phantom_on"] == [6] and len(o["diff"]["routing"]) == 1, o)
    r = L.answer(o["id"], True)
    check("rappel envoyé", r["ok"] and r["result"]["sent_gain"] == 1 and r["result"]["sent_phantom"] == 1
          and r["result"]["routing"] and r["result"]["routing"][0]["sent"] == 1, r)
    check("console remise (simulateur)", attendre(lambda: sim.gain[0] == g0 and sim.phantom[6] == p6
                                                  and sim.nodes["/config/routing/IN"] == in0),
          (sim.gain[0], g0, sim.phantom[6], sim.nodes["/config/routing/IN"]))
    check("rappel vérifié", attendre(lambda: (G.CLIENT.last_recall or {}).get("verified") is True, 4))
    # sans 48 V : la 48 V n'est pas touchée
    G.CLIENT.set_phantom(6, 0)
    G.CLIENT.set_gain(0, 44.0)
    attendre(lambda: sim.phantom[6] == 0 and sim.gain[0] == 44.0)
    title[0] = "eMotion LV1 : Autre"
    L.tick()
    title[0] = "eMotion LV1 : Concert"
    L.tick()
    o = L.status()["offer"]
    r = L.answer(o["id"], True, phantom=False, routing=False) if o else {}
    check("rappel sans 48 V", attendre(lambda: sim.gain[0] == g0) and sim.phantom[6] == 0, r)
    # 3.3.0-a5 : rappel automatique au chargement (sans question), sauf le 48 V qui s'allumerait
    L.auto = True
    G.CLIENT.set_gain(0, 44.0)
    G.CLIENT.apply_routing({"/config/routing/IN": "A1-8 A9-16 A17-24 A25-32 AN1-6"}, "test")
    attendre(lambda: sim.gain[0] == 44.0 and sim.nodes["/config/routing/IN"].startswith("A1-8"))
    title[0] = "eMotion LV1 : Autre"
    L.tick()
    title[0] = "eMotion LV1 : Concert"
    L.tick()
    st = L.status()
    check("auto : gains et routing remis sans question", attendre(lambda: sim.gain[0] == g0
                                                                  and sim.nodes["/config/routing/IN"] == in0)
          and st["notice"] and st["notice"]["gains"] == 1 and st["notice"]["phantom_pending"] == 1, st["notice"])
    check("auto : 48 V pas allumé sans question", sim.phantom[6] == 0 and st["offer"]
          and st["offer"]["diff"]["phantom_on"] == [6] and st["offer"]["diff"]["gains"] == [], st["offer"])
    r = L.answer(st["offer"]["id"], True)
    check("auto : 48 V allumé après confirmation", attendre(lambda: sim.phantom[6] == p6), r)
    G.CLIENT.disconnect()
    sim.stop = True
finally:
    time.sleep(0.2)
    shutil.rmtree(TMP, ignore_errors=True)

print("OK" if ok else "ÉCHEC : " + " | ".join(pourquoi))
sys.exit(0 if ok else 1)
