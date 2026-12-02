"""Test de la fenêtre « Settings » (sans écran : Qt offscreen) : onglet Program et page du super bridge.
Rien n'est écrit chez Joseph : réglages du hub et superbridge.json dans un dossier temporaire.

    py tests/test_reglages.py
"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
from PySide6.QtWidgets import QApplication  # noqa: E402
from superhub import config, modules as M, winproc  # noqa: E402
from superhub.reglages import PageProgramme, PageSuperBridge  # noqa: E402

ok, pourquoi = True, []


def check(nom, cond):
    global ok
    if not cond:
        pourquoi.append(nom)
    ok = ok and cond


app = QApplication([])
tmp = tempfile.mkdtemp(prefix="superhub_reglages_")

# 1. découpage des arguments comme Windows
check("arguments", winproc.decouper_ligne('--a "b c" d') == ["--a", "b c", "d"])
check("arguments vides", winproc.decouper_ligne("  ") == [])

# 2. onglet Program : seuls les écarts au défaut vont dans superhub.json
reg = config.defaut()
mod = M.Module([d for d in M.definitions() if d["id"] == "xtouch"][0], tmp, print)
p = PageProgramme(mod)
p.appliquer(reg)
check("défaut : rien d'écrit", reg["modules"]["xtouch"] == {})
p.exe.setText(r"C:\test\XTouch-LV1.exe")
p.args.setText('--attendre --dossier "C:\\a b"')
p.appliquer(reg)
o = reg["modules"]["xtouch"]
check("cmd écrite", o.get("cmd") == [r"C:\test\XTouch-LV1.exe", "--attendre", "--dossier", r"C:\a b"])
check("exe suivi", o.get("exe") == r"C:\test\XTouch-LV1.exe" and mod.d["exe"] == r"C:\test\XTouch-LV1.exe")
p._defaut()
p.appliquer(reg)
check("retour au défaut", reg["modules"]["xtouch"] == {} and mod.d["cmd"] == M.definitions()[2]["cmd"])

# 3. page du super bridge : code du super bridge, superbridge.json dans un dossier temporaire
SB = r"C:\superbridge"
if os.path.isdir(os.path.join(SB, "sb")):
    dossier = os.path.join(tmp, "sb_copie")
    shutil.copytree(os.path.join(SB, "sb"), os.path.join(dossier, "sb"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    d = dict([x for x in M.definitions() if x["id"] == "superbridge"][0], cwd=dossier)
    page = PageSuperBridge(M.Module(d, tmp, print))
    check("sb : lu (défauts)", page.cfg is not None and page.valider() == [])
    on, ip, port, _ = page.ch["dev1"]
    ip.setText("10.0.0.27")
    port.setValue(5010)
    on.setChecked(False)
    page.depart.setCurrentIndex(1)
    page.pairs.setText("100.64.0.10, 100.64.0.20")
    page.appliquer(reg)
    cfg = json.load(open(os.path.join(dossier, "superbridge.json"), encoding="utf-8"))
    ext = cfg["xtouch"]["devices"][1]
    check("sb : écrit", ext["ip"] == "10.0.0.27" and ext["port"] == 5010 and ext["actif"] is False
          and cfg["mode_depart"] == "lv1" and cfg["verrou"]["pairs"] == ["100.64.0.10", "100.64.0.20"])
    ip.setText("10.0.0.300")
    check("sb : IP refusée", any("10.0.0.300" in e for e in page.valider()))
else:
    print("(super bridge absent : partie 3 sautée)")

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
