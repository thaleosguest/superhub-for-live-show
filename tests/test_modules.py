"""Test du gestionnaire de modules avec des faux modules (superhub.factice) : aucun vrai programme n'est touché.

    py tests/test_modules.py
"""
import os
import subprocess
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
from superhub import modules as M, winproc  # noqa: E402

ok, pourquoi = True, []
journal = []


def check(nom, cond):
    global ok
    if not cond:
        pourquoi.append(nom)
    ok = ok and cond


def faux(mid, propre=False, plante=0):
    v = "Local\\SuperHubTest_%s_%d" % (mid, os.getpid())
    cmd = [sys.executable, "-m", "superhub.factice", v]
    d = {"id": mid, "nom": mid, "cwd": ICI, "exe": "", "detect": {"mutex": v}, "arret": {}, "journal": [],
         "actif": True}
    if propre:
        cmd.append(v + "_quit")
        d["arret"] = {"evenement": v + "_quit"}
    if plante:
        cmd += ["--plante-apres", str(plante)]
    d["cmd"] = cmd
    return d


def attendre(cond, delai=8.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.1)
    return False


sorties = tempfile.mkdtemp(prefix="superhub_test_")
g = M.Gestionnaire([faux("a", propre=True), faux("b"), faux("c", plante=1.5)], sorties, journal.append)
a, b, c = g.modules

# 1. démarrage d'un module : en marche une fois son verrou vu
check("a démarre", a.demarrer())
check("a en marche", a.attendre_demarrage(8) == M.MARCHE)
check("a pas deux fois", not a.demarrer())
check("sortie écrite", os.path.exists(os.path.join(sorties, "a_sortie.txt")))

# 2. arrêt propre par événement : le processus sort de lui-même (code 0)
p = a.proc
a.arreter()
check("a arrêté", a.etat == M.ARRETE and not M.detecte(a.d))
check("a arrêt propre (code 0)", p.returncode == 0)
check("journal arrêt propre", any("arrêt propre demandé" in l for l in journal))

# 3. sans arrêt propre : arrêt forcé
b.demarrer()
b.attendre_demarrage(8)
b.arreter()
check("b arrêté de force", b.etat == M.ARRETE and any("b : arrêt forcé" in l for l in journal))

# 4. plantage : état « crashed » avec le code de sortie
c.demarrer()
check("c plante", attendre(lambda: (c.rafraichir(), c.etat)[1] == M.PLANTE))
check("c code 3", "3" in c.detail)
check("global rouge", g.etat_global() == "rouge")

# 5. module lancé hors du hub : vu comme « external », arrêtable (par son événement)
ext = subprocess.Popen(a.d["cmd"], cwd=ICI, creationflags=winproc.CREATE_NO_WINDOW)
check("externe vu", attendre(lambda: (a.rafraichir(), a.etat)[1] == M.EXTERNE))
check("externe : démarrer refusé", not a.demarrer())
a.arreter()
check("externe arrêté", a.etat == M.ARRETE and ext.wait(5) == 0)

# 6. tout démarrer (modules actifs seulement, dans l'ordre), puis tout arrêter
c.d["actif"] = False
c.etat = M.ARRETE
journal.clear()
g.demarrer_tous(delai=8)
check("tout démarrer", attendre(lambda: not g.occupe(), 20) and a.etat == M.MARCHE and b.etat == M.MARCHE)
check("c inactif pas lancé", c.proc is None)
check("ordre", [l.split(" :")[0] for l in journal if "lancé" in l] == ["a", "b"])
check("global vert", g.etat_global() == "vert")
g.arreter_tous()
check("tout arrêter", attendre(lambda: not g.occupe(), 20) and a.etat == M.ARRETE and b.etat == M.ARRETE)
check("global gris", g.etat_global() == "gris")

# 6 bis. Switch (2026-12-10) : démarré avec la 1re app X-Touch, gardé tant qu'une tourne, arrêté après la dernière ;
# sans carte, pas lancé seul par « Start all »
dx, dq, dsw = faux("x1", propre=True), faux("x2", propre=True), faux("sw", propre=True)
dx["switch"] = dq["switch"] = "sw"
dsw["cache"] = True
g2 = M.Gestionnaire([dx, dq, dsw], sorties, journal.append)
x1, x2, sw = g2.modules
fini = lambda: attendre(lambda: not g2.occupe(), 20)  # noqa: E731
g2.demarrer("x1")
check("Switch démarré avec la 1re app", fini() and attendre(lambda: (g2.rafraichir(), sw.en_marche())[1])
      and x1.attendre_demarrage(8) == M.MARCHE)
g2.demarrer("x2")
check("2e app : Switch pas relancé", fini() and x2.attendre_demarrage(8) == M.MARCHE
      and sum("sw : lancé" in l for l in journal) == 1)
g2.arreter("x1")
check("une app reste : Switch gardé", fini() and x1.etat == M.ARRETE and sw.en_marche())
g2.arreter("x2")
check("plus d'app : Switch arrêté", fini() and x2.etat == M.ARRETE and sw.etat == M.ARRETE)
x2.d["actif"] = False
g2.demarrer_tous(delai=8)
check("Start all : Switch avec l'app, pas seul", fini() and x1.etat == M.MARCHE and sw.en_marche() and x2.proc is None)
g2.arreter_tous()
check("Stop all : Switch arrêté aussi", fini() and sw.etat == M.ARRETE and x1.etat == M.ARRETE)

# 7. lancement impossible : état « error » avec la raison
d = faux("d")
d["cmd"] = [os.path.join(sorties, "absent.exe")]
m = M.Module(d, sorties, journal.append)
check("exe absent", not m.demarrer() and m.etat == M.ERREUR and m.detail)

# 8. définitions : variables d'environnement développées, remplacements de superhub.json
defs = M.definitions({"modules": {"xtouch-lv1": {"actif": False, "cmd": ["x.exe", "--attendre"]}}})
x = next(d for d in defs if d["id"] == "xtouch-lv1")
check("remplacement", x["cmd"] == ["x.exe", "--attendre"] and x["actif"] is False)
check("%LOCALAPPDATA% développé", "%" not in defs[0]["cmd"][0] and defs[0]["cmd"][0].endswith("XM32_Gain_Recall_LV1.exe"))
check("ordre de démarrage", [d["id"] for d in defs] == ["gainrecall", "reaper", "xtouch-lv1", "xtouch-qlcplus",
                                                       "switch", "push-arena"])
check("Switch : sans carte, prête la X-Touch aux deux apps",
      [d["id"] for d in defs if d.get("cache")] == ["switch"]
      and [d["id"] for d in defs if d.get("switch") == "switch"] == ["xtouch-lv1", "xtouch-qlcplus"])

# 9. fermeture « comme la croix » (REAPER LV1) : WM_CLOSE à la fenêtre ; sans « forcer », jamais d'arrêt forcé
FENETRE = ("import tkinter as tk, sys\n"
           "r = tk.Tk(); r.title('faux REAPER')\n"
           "if len(sys.argv) > 1: r.protocol('WM_DELETE_WINDOW', lambda: None)   # question de sauvegarde en attente\n"
           "r.mainloop()\n")
script = os.path.join(sorties, "fenetre.py")
with open(script, "w", encoding="utf-8") as f:
    f.write(FENETRE)
for refuse in (False, True):
    p = subprocess.Popen([sys.executable, script] + (["refuse"] if refuse else []))
    time.sleep(1.5)
    d = {"id": "r", "nom": "r", "cmd": [], "exe": "", "detect": {}, "journal": [],
         "arret": {"fenetres": True, "delai": 3, "forcer": False}}
    m = M.Module(d, sorties, journal.append)
    m.proc, m.etat = p, M.MARCHE
    m._tourne = lambda p=p: p.poll() is None
    m.arreter()
    if refuse:
        check("refus : pas tué", p.poll() is None and m.etat == M.MARCHE and "did not close" in m.detail)
        p.kill()
    else:
        check("fermé par sa croix", p.poll() is not None and m.etat == M.ARRETE)

# 9 bis. application compagnon (QLC+, LV1…) : ouverte si absente, jamais deux fois ; PING.EXE joue le rôle
PING = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "PING.EXE")
if os.path.exists(PING) and not winproc.pids_nom(PING):
    d = faux("comp")
    d["compagnon"] = {"nom": "Ping", "actif": True, "exe": PING, "args": ["-n", "4", "127.0.0.1"]}
    mc = M.Module(d, sorties, journal.append)
    check("compagnon ouvert", mc.ouvrir_compagnon() and attendre(lambda: bool(winproc.pids_nom(PING)), 3))
    check("compagnon pas deux fois", not mc.ouvrir_compagnon())
    d["compagnon"]["actif"] = False
    check("compagnon désactivé", not mc.ouvrir_compagnon())
    d["compagnon"].update(actif=True, exe=os.path.join(sorties, "absent.exe"))
    check("compagnon introuvable", not mc.ouvrir_compagnon() and any("introuvable" in l for l in journal))
    for pid in winproc.pids_nom(PING):
        winproc.tuer_arbre(pid)
demo = {x["id"]: x for x in M.definitions_demo(sys.executable, ICI)}
check("démo : aucune vraie application", all(not x.get("compagnon") for x in demo.values()))
par_id = {x["id"]: x for x in M.definitions()}
check("compagnons par défaut", par_id["xtouch-qlcplus"]["compagnon"]["args"][0] == "-w"
      and par_id["push-arena"]["compagnon"]["actif"] is False and "compagnon" not in par_id["switch"])

# 10. SuperHub installé : modules dans <racine>\modules\…, XTouch-LV1 en relais
inst = {d["id"]: d for d in M.defauts_installes(r"C:\SH")}
check("installé : xtouch", inst["xtouch-lv1"]["cmd"][0] == r"C:\SH\modules\xtouch-lv1\XTouch-LV1.exe"
      and "--sans-usb" in inst["xtouch-lv1"]["cmd"] and inst["xtouch-lv1"]["exe"] == inst["xtouch-lv1"]["cmd"][0])
check("installé : Switch exe", inst["switch"]["cmd"] == [r"C:\SH\modules\switch\Switch.exe"]
      and inst["switch"]["journal"] == [r"C:\SH\modules\switch\journaux\*.txt"])
check("installé : Push – Arena exe", inst["push-arena"]["cmd"] == [r"C:\SH\modules\push-arena\Push-Arena.exe"])
# étape 4 : superhub.json et profils d'avant (anciens ids, anciens dossiers de modules installés)
vieux = {"modules": {"superbridge": {"cwd": r"C:\SH\modules\superbridge"}, "pxr": {"actif": False},
                     "xtouch": {"cmd": [r"C:\SH\modules\xtouch-lv1\XTouch-LV1.exe", "--reaper", "x"]}},
         "profils": {"Studio": {"actifs": {"pxr": False, "xtouch": True}, "modules": {"superbridge": {}},
                                "superbridge": {"mode_depart": "lv1"}, "pxr": {"host": "h"}}}}
check("migration : changé", M.migrer(vieux))
check("migration : modules", vieux["modules"] == {"switch": {"cwd": r"C:\SH\modules\switch"},
      "push-arena": {"actif": False}, "xtouch-lv1": {"cmd": [r"C:\SH\modules\xtouch-lv1\XTouch-LV1.exe", "--reaper", "x"]}})
pv = vieux["profils"]["Studio"]
check("migration : profil", pv["actifs"] == {"push-arena": False, "xtouch-lv1": True} and pv["modules"] == {"switch": {}}
      and pv["switch"] == {"mode_depart": "lv1"} and pv["push-arena"] == {"host": "h"})
check("migration : une fois", not M.migrer(vieux))
check("installé : X-Touch – QLC+ exe",
      inst["xtouch-qlcplus"]["cmd"] == [r"C:\SH\modules\xtouch-qlcplus\XTouch-QLCplus.exe"]
      and inst["xtouch-qlcplus"]["cwd"] == r"C:\SH\modules\xtouch-qlcplus")
check("installé : sans VSC – REAPER de SuperHub, celui de Total Control",
      inst["reaper"]["cmd"][0].endswith(r"REAPER LV1\reaper.exe"))
check("installé : apps absentes du disque marquées", inst["switch"]["absent"] and inst["gainrecall"]["absent"])

# 10 bis. étape 5 : VSC – REAPER dans modules\vsc-reaper ; apps pas installées sans carte
with tempfile.TemporaryDirectory() as racine:
    for rel in (r"vsc-reaper\reaper.exe", r"gain-recall\XM32_Gain_Recall_LV1.exe", r"switch\Switch.exe"):
        p = os.path.join(racine, "modules", rel)
        os.makedirs(os.path.dirname(p))
        open(p, "w").close()
    inst = {d["id"]: d for d in M.defauts_installes(racine)}
    check("étape 5 : VSC – REAPER de SuperHub", inst["reaper"]["cmd"] == [os.path.join(racine, "modules", "vsc-reaper",
                                                                                         "reaper.exe")]
          and not inst["reaper"]["absent"] and inst["reaper"]["cwd"] == os.path.join(racine, "modules", "vsc-reaper"))
    garde = [d["id"] for d in M.installes(list(inst.values()))]
    check("étape 5 : seulement les apps installées", garde == ["gainrecall", "reaper", "switch"])
check("étape 5 : hors installation, toutes les apps", M.installes(M.definitions()) == M.definitions())

# 11. programmes lancés par le hub compilé : PATH sans ses dossiers, variables de PyInstaller retirées (2026-12-09)
from superhub import winproc  # noqa: E402
sys._MEIPASS = r"C:\SH\_internal"
try:
    e = winproc.env_propre({"PATH": r"C:\SH\_internal;C:\SH\_internal\PySide6;C:\Windows;C:\SH\_internal2",
                            "_PYI_APPLICATION_HOME_DIR": r"C:\SH\_internal", "_MEIPASS2": "x", "AUTRE": "1",
                            "QT_PLUGIN_PATH": r"C:\SH\_internal\PySide6\plugins", "QML2_IMPORT_PATH": r"D:\qml"})
finally:
    del sys._MEIPASS
check("env propre : PATH sans le hub", e["PATH"] == r"C:\Windows;C:\SH\_internal2")
check("env propre : variables PyInstaller retirées", "_PYI_APPLICATION_HOME_DIR" not in e and "_MEIPASS2" not in e
      and e["AUTRE"] == "1")
check("env propre : Qt du hub retiré, autre Qt gardé", "QT_PLUGIN_PATH" not in e and e["QML2_IMPORT_PATH"] == r"D:\qml")
with winproc.sans_dll_hub():                              # hors exe compilé : sans effet, sans erreur
    pass

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
