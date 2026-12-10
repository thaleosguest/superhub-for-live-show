#!/usr/bin/env python3
"""Compilation de SuperHub for LV1/QLC+/ARENA : dist\\SuperHub_Setup_<version>.exe (un seul exe qui installe tout).

    py build.py                      # tout
    py build.py --sans-pusharena     # garder Push – Arena déjà compilé (build\\out\\push-arena)…  (idem --sans-<module>)
    py build.py --sans-hub … --sans-installeur   # un module seul, pour l'essayer sans réinstaller SuperHub

Sources des modules : dans ce dépôt, apps\\<app> (chemins modifiables) :
  --switch      apps\\switch            (0.6.0, ex super bridge)
  --xtouch      apps\\xtouch-lv1        (0.9.9, X-Touch – LV1)
  --xtouchqlc   apps\\xtouch-qlcplus    (0.1.0)
  --gainrecall  apps\\x32-gain-recall   (3.3.0)
  --pusharena   apps\\push-arena        (0.2.4, ex pxr ; venv Python 3.12 à lui : apps\\push-arena\\.venv, voir
                                        apps\\push-arena\\requirements-lock.txt)

Pourquoi plusieurs exes et pas un seul : X-Touch – LV1 et Gain Recall ont chacun un paquet « lv1 » différent, et
Push – Arena exige son Python 3.12 (python-rtmidi). Chaque module est donc compilé comme il l'est seul ; l'installeur les pose tous
dans un dossier (SuperHub.exe + modules\\…) et le hub les lance : une installation, une icône.
Hub, Switch, X-Touch – LV1, X-Touch – QLC+ et Gain Recall : Python du lanceur « py » (PyInstaller + PySide6 requis).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(ICI, "build")
COMMUN = os.path.join(ICI, "commun")          # code partagé par le hub et les apps (rtpmidi, netmidi, tray…)
OUT = os.path.join(BUILD, "out")
DIST = os.path.join(ICI, "dist")
sys.path.insert(0, ICI)


def version():
    with open(os.path.join(ICI, "superhub", "__init__.py"), encoding="utf-8") as f:
        v = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M).group(1)
    with open(os.path.join(ICI, "installeur", "installeur.py"), encoding="utf-8") as f:
        if 'VERSION = "%s"' % v not in f.read():
            raise SystemExit("installeur.py : VERSION différente de superhub (%s)" % v)
    return v


def pyinstaller(args, cwd, python=None):
    cmd = [python or sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--workpath", os.path.join(BUILD, "work"), "--specpath", os.path.join(BUILD, "spec")] + args
    print("   ", " ".join(a if " " not in a else '"%s"' % a for a in cmd[3:]))
    r = subprocess.run(cmd, cwd=cwd)
    if r.returncode:
        raise SystemExit("ÉCHEC de PyInstaller (code %d)" % r.returncode)


def icone():
    """Icône du hub (la même que dans sa fenêtre), dessinée par Qt."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # sans écran, Qt ne voit pas les polices de Windows (texte dessiné en carrés vides : icônes jusqu'à la 0.1.9)
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    from PySide6.QtWidgets import QApplication
    from superhub.fenetre import icone as dessiner, GLOBAL
    app = QApplication.instance() or QApplication([])
    chemin = os.path.join(BUILD, "superhub.ico")
    dessiner(GLOBAL["vert"], 256).pixmap(256, 256).save(chemin, "ICO")
    del app
    return chemin


def git_etat(dossier):
    r = subprocess.run(["git", "-c", "safe.directory=*", "-C", dossier, "describe", "--always", "--dirty", "--tags"],
                       capture_output=True, text=True)
    b = subprocess.run(["git", "-c", "safe.directory=*", "-C", dossier, "rev-parse", "--abbrev-ref", "HEAD"],
                       capture_output=True, text=True)
    return "%s (%s)" % (r.stdout.strip() or "?", b.stdout.strip() or "?")


def hub(ico):
    pyinstaller(["--noconsole", "--uac-admin", "--name", "SuperHub", "--icon", ico, "--distpath", OUT,
                 "--paths", ICI, "--paths", COMMUN, "--hidden-import", "superhub_client",
                 "--hidden-import", "superhub.reglages", "--hidden-import", "superhub.profils",
                 os.path.join(ICI, "hub.py")], ICI)


def switch(src):
    pyinstaller(["--noconsole", "--name", "Switch", "--distpath", OUT, "--paths", src, "--paths", COMMUN,
                 "--hidden-import", "sb.reglages", "--hidden-import", "tray", "--hidden-import", "winmidi",
                 "--hidden-import", "fenetres_win",
                 os.path.join(src, "switch.py")], src)
    sb = os.path.join(OUT, "Switch", "sb")            # lus par la page de réglages du hub (même code)
    os.makedirs(sb, exist_ok=True)
    for f in ("config.py", "cartes.py"):
        shutil.copy2(os.path.join(src, "sb", f), os.path.join(sb, f))


def xtouchqlc(src):
    pyinstaller(["--noconsole", "--name", "XTouch-QLCplus", "--distpath", OUT, "--paths", src, "--paths", COMMUN,
                 "--hidden-import", "tray", "--hidden-import", "fenetres_win", "--hidden-import", "xq.bandeau",
                 os.path.join(src, "xtouch_qlcplus.py")], src)
    xq = os.path.join(OUT, "XTouch-QLCplus", "xq")         # lu par la page de réglages du hub (même code)
    os.makedirs(xq, exist_ok=True)
    shutil.copy2(os.path.join(src, "xq", "config.py"), os.path.join(xq, "config.py"))


def xtouch(src):
    pyinstaller(["--noconsole", "--uac-admin", "--icon", os.path.join(src, "assets", "icon.ico"),
                 "--name", "XTouch-LV1", "--distpath", OUT, "--paths", src, "--paths", COMMUN,
                 "--hidden-import", "xtouch_overlay_qt", "--hidden-import", "lv1_finder", "--hidden-import", "netmidi",
                 "--hidden-import", "rtpmidi", "--hidden-import", "xtouch_discover", "--hidden-import", "superhub_client",
                 os.path.join(src, "xtouch_lv1_display.py")], src)
    d = os.path.join(OUT, "XTouch-LV1")
    shutil.copytree(os.path.join(src, "assets"), os.path.join(d, "assets"), dirs_exist_ok=True)
    os.makedirs(os.path.join(d, "reaper"), exist_ok=True)
    for f in os.listdir(os.path.join(src, "reaper")):
        if f.endswith(".lua"):
            shutil.copy2(os.path.join(src, "reaper", f), os.path.join(d, "reaper", f))
    for f in ("LISEZMOI.md", "MODE_EMPLOI.html", "xtouch_couleurs.exemple.json"):
        shutil.copy2(os.path.join(src, f), os.path.join(d, f))


def gainrecall(src):
    """Mêmes options que Compiler_en_exe.bat de Gain Recall (un seul fichier, admin, sans console)."""
    pyinstaller(["--onefile", "--noconsole", "--uac-admin", "--hidden-import", "tkinter",
                 "--hidden-import", "x32_qt_float", "--hidden-import", "x32_qt_panels", "--hidden-import", "x32_qt_stage",
                 "--hidden-import", "lv1.remote", "--hidden-import", "lv1.colorclick", "--hidden-import", "touchosc.bridge",
                 "--hidden-import", "touchosc.mdns", "--hidden-import", "touchosc.build_tosc", "--hidden-import", "lv1.model",
                 "--hidden-import", "lv1.showsession",
                 "--add-data", "%s;touchosc\\template" % os.path.join(src, "touchosc", "template"),
                 "--hidden-import", "PySide6.QtWidgets",
                 "--hidden-import", "PySide6.QtSvg", "--icon", os.path.join(src, "assets", "icon.ico"),
                 "--name", "XM32_Gain_Recall_LV1", "--distpath", os.path.join(OUT, "gain-recall"), "--paths", src, "--paths", COMMUN,
                 "--hidden-import", "tray",
                 os.path.join(src, "x32_gain_recall.py")], src)
    for f in ("MODE_EMPLOI.md",):
        if os.path.exists(os.path.join(src, f)):
            shutil.copy2(os.path.join(src, f), os.path.join(OUT, "gain-recall", f))
    # modèle de la tablette TouchOSC (étape 5 : comme la release de Gain Recall et Total Control ; raccourci de
    # l'installeur « TouchOSC template (X32 Gain Recall) »)
    tosc = os.path.join(OUT, "gain-recall", "TouchOSC", "XM32_Gain_Recall_LV1.tosc")
    os.makedirs(os.path.dirname(tosc), exist_ok=True)
    r = subprocess.run([sys.executable, "-m", "touchosc.build_tosc", tosc], cwd=src)
    if r.returncode or not os.path.exists(tosc):
        raise SystemExit("ÉCHEC du modèle TouchOSC de Gain Recall (code %d)" % r.returncode)


def pusharena(src):
    """Le script de Push – Arena lui-même (son venv Python 3.12) : on reprend son application compilée (build\\stage\\payload)."""
    py = os.path.join(src, ".venv", "Scripts", "python.exe")
    r = subprocess.run([py, os.path.join(src, "packaging", "build.py")], cwd=src)
    if r.returncode:
        raise SystemExit("ÉCHEC de la compilation de Push – Arena (code %d)" % r.returncode)
    d = os.path.join(OUT, "push-arena")
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(src, "build", "stage", "payload"), d)


def assembler(ver):
    stage = os.path.join(BUILD, "stage", "SuperHub")
    shutil.rmtree(os.path.join(BUILD, "stage"), ignore_errors=True)
    shutil.copytree(os.path.join(OUT, "SuperHub"), stage)
    m = os.path.join(stage, "modules")
    for src, dst in (("Switch", "switch"), ("XTouch-LV1", "xtouch-lv1"), ("XTouch-QLCplus", "xtouch-qlcplus"),
                     ("gain-recall", "gain-recall"), ("push-arena", "push-arena")):
        shutil.copytree(os.path.join(OUT, src), os.path.join(m, dst),     # jamais de journal ni de réglage d'essai
                        ignore=shutil.ignore_patterns("journaux", "*_journal_*", "superbridge.json", "switch.json",
                                                      "xtouch_qlcplus.json", "*console*.txt"))
    with open(os.path.join(stage, "VERSION.txt"), "w", encoding="utf-8") as f:
        f.write("SuperHub for LV1/QLC+/ARENA %s\n" % ver)
    return stage


def installeur(ver, ico, stage):
    nom = "SuperHub_Setup_%s" % ver
    pyinstaller(["--onefile", "--windowed", "--name", nom, "--icon", ico, "--distpath", DIST,
                 "--add-data", "%s;SuperHub" % stage, os.path.join(ICI, "installeur", "installeur.py")], ICI)
    exe = os.path.join(DIST, nom + ".exe")
    print("OK : %s (%.0f Mo)" % (exe, os.path.getsize(exe) / 1e6))
    return exe


def main():
    apps = os.path.join(ICI, "apps")
    ap = argparse.ArgumentParser(description="Compilation de SuperHub for LV1/QLC+/ARENA")
    ap.add_argument("--switch", default=os.path.join(apps, "switch"))
    ap.add_argument("--xtouch", default=os.path.join(apps, "xtouch-lv1"))
    ap.add_argument("--xtouchqlc", default=os.path.join(apps, "xtouch-qlcplus"))
    ap.add_argument("--gainrecall", default=os.path.join(apps, "x32-gain-recall"))
    ap.add_argument("--pusharena", default=os.path.join(apps, "push-arena"))
    for m in ("hub", "switch", "xtouch", "xtouchqlc", "gainrecall", "pusharena"):
        ap.add_argument("--sans-" + m, action="store_true", help="garder la compilation précédente de " + m)
    ap.add_argument("--sans-installeur", action="store_true",
                    help="modules seulement, dans build\\out (essai d'une petite modif sans réinstaller SuperHub)")
    a = ap.parse_args()
    ver = version()
    os.makedirs(OUT, exist_ok=True)
    print("SuperHub %s — sources :" % ver)
    for nom in ("switch", "xtouch", "xtouchqlc", "gainrecall", "pusharena"):
        print("  %-12s %s  %s" % (nom, getattr(a, nom), git_etat(getattr(a, nom))))
    ico = icone()
    etapes = (("hub", lambda: hub(ico)), ("switch", lambda: switch(a.switch)),
              ("xtouch", lambda: xtouch(a.xtouch)), ("xtouchqlc", lambda: xtouchqlc(a.xtouchqlc)),
              ("gainrecall", lambda: gainrecall(a.gainrecall)),
              ("pusharena", lambda: pusharena(a.pusharena)))
    for nom, faire in etapes:
        if getattr(a, "sans_" + nom):
            print("== %s : compilation précédente gardée" % nom)
            continue
        print("== %s" % nom)
        faire()
    if a.sans_installeur:
        print("Pas d'installeur (--sans-installeur) : modules dans %s" % OUT)
        return 0
    installeur(ver, ico, assembler(ver))
    return 0


if __name__ == "__main__":
    sys.exit(main())
