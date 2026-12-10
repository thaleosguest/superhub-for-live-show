"""Test de la fenêtre « Settings » (sans écran : Qt offscreen) : onglet Program et page du super bridge.
Rien n'est écrit chez Joseph : réglages du hub et switch.json dans un dossier temporaire.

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
VRAI_SB = r"C:\superbridge\superbridge.json"           # garde-fou : le test ne doit JAMAIS écrire chez Joseph
vrai_avant = os.path.getmtime(VRAI_SB) if os.path.exists(VRAI_SB) else None
tmp = tempfile.mkdtemp(prefix="superhub_reglages_")

# 1. découpage des arguments comme Windows
check("arguments", winproc.decouper_ligne('--a "b c" d') == ["--a", "b c", "d"])
check("arguments vides", winproc.decouper_ligne("  ") == [])

# 2. onglet Program : seuls les écarts au défaut vont dans superhub.json
reg = config.defaut()
mod = M.Module([d for d in M.definitions() if d["id"] == "xtouch-lv1"][0], tmp, print)
p = PageProgramme(mod)
p.appliquer(reg)
check("défaut : rien d'écrit", reg["modules"]["xtouch-lv1"] == {})
p.exe.setText(r"C:\test\XTouch-LV1.exe")
p.args.setText('--attendre --dossier "C:\\a b"')
p.appliquer(reg)
o = reg["modules"]["xtouch-lv1"]
check("cmd écrite", o.get("cmd") == [r"C:\test\XTouch-LV1.exe", "--attendre", "--dossier", r"C:\a b"])
check("exe suivi", o.get("exe") == r"C:\test\XTouch-LV1.exe" and mod.d["exe"] == r"C:\test\XTouch-LV1.exe")
p._defaut()
p.appliquer(reg)
check("retour au défaut", reg["modules"]["xtouch-lv1"] == {} and mod.d["cmd"] == M.definitions()[2]["cmd"])

# 3. page du super bridge : code du super bridge, superbridge.json dans un dossier temporaire
SB = M.SB_SOURCES
if os.path.isdir(os.path.join(SB, "sb")):
    dossier = os.path.join(tmp, "sb_copie")
    shutil.copytree(os.path.join(SB, "sb"), os.path.join(dossier, "sb"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    d = dict([x for x in M.definitions() if x["id"] == "switch"][0], cwd=dossier)
    page = PageSuperBridge(M.Module(d, tmp, print))
    check("sb : lu (défauts)", page.cfg is not None and page.valider() == [])
    on, ip, port, _ = page.ch["dev1"]
    ip.setText("10.0.0.27")
    port.setValue(5010)
    on.setChecked(False)
    page.depart.setCurrentIndex(1)
    page.pairs.setText("100.64.0.10, 100.64.0.20")
    page.appliquer(reg)
    cfg = json.load(open(os.path.join(dossier, "switch.json"), encoding="utf-8"))
    ext = cfg["xtouch"]["devices"][1]
    check("sb : écrit", ext["ip"] == "10.0.0.27" and ext["port"] == 5010 and ext["actif"] is False
          and cfg["mode_depart"] == "lv1" and cfg["verrou"]["pairs"] == ["100.64.0.10", "100.64.0.20"])
    page.fd.setChecked(False)
    page.fd_exe["lumiere"].setText("autre.exe")
    page.appliquer(reg)
    fd = json.load(open(os.path.join(dossier, "switch.json"), encoding="utf-8"))["fenetre_devant"]
    check("sb : fenêtre devant", fd == {"actif": False, "lv1": "eMotion LV1.exe", "lumiere": "autre.exe"})
    ip.setText("10.0.0.300")
    check("sb : IP refusée", any("10.0.0.300" in e for e in page.valider()))
    if page.liaisons:                                    # super bridge 0.4.0 et plus : réseau ou USB par surface
        page.liaisons[1].setCurrentIndex(1)
        check("sb : USB -> IP / port grisés, IP plus vérifiée", not ip.isEnabled() and not port.isEnabled()
              and page.valider() == [] and "USB" in page.ch["dev1"][3].text())
        page.appliquer(reg)
        ext = json.load(open(os.path.join(dossier, "switch.json"), encoding="utf-8"))["xtouch"]["devices"][1]
        check("sb : USB écrit", ext["liaison"] == "usb" and ext["usb_port"] == "" and ext["ip"] == "10.0.0.300")
        page2 = PageSuperBridge(M.Module(d, tmp, print))
        check("sb : USB relu", page2.liaisons[1].currentData() == "usb" and page2.liaisons[0].currentData() == "reseau"
              and not page2.ch["dev1"][1].isEnabled())
        page.liaisons[1].setCurrentIndex(0)
        check("sb : retour réseau -> IP revérifiée", any("10.0.0.300" in e for e in page.valider()))
    # super bridge d'avant la 0.4.0 (sans « liaison ») : pas de colonne Connection, rien d'ajouté
    vieux = os.path.join(tmp, "sb_vieux")
    shutil.copytree(os.path.join(dossier, "sb"), os.path.join(vieux, "sb"))
    cp = os.path.join(vieux, "sb", "config.py")
    t = open(cp, encoding="utf-8").read()
    t = t.replace(',\n             "liaison": "reseau", "usb_port": ""}', "}")
    open(cp, "w", encoding="utf-8").write(t)
    pv = PageSuperBridge(M.Module(dict(d, cwd=vieux), tmp, print))
    pv.ch["dev0"][2].setValue(5012)
    pv.appliquer(reg)
    vd = json.load(open(os.path.join(vieux, "switch.json"), encoding="utf-8"))["xtouch"]["devices"]
    check("sb 0.3.x : pas de colonne Connection, pas de clé liaison", '"usb_port": ""}' not in t and not pv.liaisons
          and all("liaison" not in x for x in vd))
else:
    print("(super bridge absent : partie 3 sautée)")

# 3 bis. X-Touch – QLC+ (2026-12-10) : page QLC+ (xtouch_qlcplus.json), reprise de superbridge.json à côté
from superhub.reglages import PageQlc  # noqa: E402
xq_dossier = os.path.join(tmp, "installe", "xtouch-qlcplus")
shutil.copytree(os.path.join(M.XQ_SOURCES, "xq"), os.path.join(xq_dossier, "xq"),
                ignore=shutil.ignore_patterns("__pycache__"))
os.makedirs(os.path.join(tmp, "installe", "superbridge"))
with open(os.path.join(tmp, "installe", "superbridge", "superbridge.json"), "w", encoding="utf-8") as f:
    json.dump({"qlc": {"ip": "10.0.0.5", "port": 9998}, "bandeau_ecran": False}, f)
dq = dict([x for x in M.definitions() if x["id"] == "xtouch-qlcplus"][0], cwd=xq_dossier)
pq = PageQlc(M.Module(dq, tmp, print))
check("qlc : repris du super bridge", pq.cfg is not None and pq.ip.text() == "10.0.0.5" and pq.port.value() == 9998
      and not pq.bandeau.isChecked())
pq.ip.setText("10.0.0.6")
pq.appliquer(reg)
cq = json.load(open(os.path.join(xq_dossier, "xtouch_qlcplus.json"), encoding="utf-8"))
check("qlc : écrit", cq["qlc"] == {"ip": "10.0.0.6", "port": 9998} and cq["bandeau_ecran"] is False
      and cq["relais"]["port"] == 9311)
pq.ip.setText("10.0.0.300")
check("qlc : IP refusée", any("10.0.0.300" in e for e in pq.valider()))

# 4. page pxr : config.yaml dans un faux %APPDATA%, commentaires gardés, adresses récentes
from superhub import profils, yamlligne as Y  # noqa: E402
from superhub.reglages import PagePxr, PageXTouch  # noqa: E402
YAML = ("arena:\n  host: 100.64.0.10          # arena-pc par Tailscale\n  port: 8080\n"
        "push2:\n  enabled: true\n  display: true\n"
        "mcu:\n  - name: xtouch\n    enabled: false            # super bridge\n    transport: usb\n"
        "log_level: INFO\n")
appdata = os.path.join(tmp, "appdata")
os.makedirs(os.path.join(appdata, "push-xtouch-resolume"))
vieux_cy = os.path.join(appdata, "push-xtouch-resolume", "config.yaml")     # nom d'avant l'étape 4
open(vieux_cy, "w", encoding="utf-8", newline="").write(YAML)
os.environ["APPDATA"] = appdata
pp = PagePxr(M.Module([d for d in M.definitions() if d["id"] == "push-arena"][0], tmp, print))
cy = os.path.join(appdata, "push-arena", "config.yaml")
check("pxr : lu", pp.host.currentText() == "100.64.0.10" and pp.port.value() == 8080 and not pp.xtouch.isChecked())
check("pxr : réglages copiés dans push-arena", open(cy, encoding="utf-8", newline="").read() == YAML)
pp.host.setEditText("127.0.0.1:8081")
pp.ecran.setChecked(False)
pp.appliquer(reg)
t = open(cy, encoding="utf-8", newline="").read()
check("pxr : écrit", Y.lire(t, ("arena", "host")) == "127.0.0.1" and Y.lire(t, ("arena", "port")) == 8081
      and Y.lire(t, ("push2", "display")) is False)
check("pxr : commentaires gardés", "# arena-pc par Tailscale" in t and "# super bridge" in t)
check("pxr : récentes", json.load(open(os.path.join(appdata, "push-arena", "recent_hosts.json")))[0]
      == "127.0.0.1:8081")
check("pxr : ancien config.yaml jamais touché", open(vieux_cy, encoding="utf-8", newline="").read() == YAML)

# 5. page XTouch-LV1 : options -> arguments de l'onglet Program
mx = M.Module(dict(M.defauts_installes(tmp)[2]), tmp, print)
px = PageXTouch(mx)
prog = PageProgramme(mx)
px.lier(prog)
check("xtouch : relais lu", px.mode.currentData() == "relay" and px.clic.isChecked() and px.hub_lance.isChecked())
px.mode.setCurrentIndex(2)                                 # USB
px.gr.setChecked(False)
args = winproc.decouper_ligne(prog.args.text())
check("xtouch : USB", "--sans-usb" not in args and args[args.index("--rtpmidi") + 1] == "aucun")
check("xtouch : sans Gain Recall", args[args.index("--x32") + 1] == "aucun")
check("xtouch : REAPER local par défaut", not px.reaper_loin.isChecked() and "--reaper" not in args
      and px.valider() == [])
px.reaper_loin.setChecked(True)
check("xtouch : REAPER distant incomplet refusé", len(px.valider()) == 3)
px.reaper_ip.setText("192.0.2.30")
px.pilote.setText("TracksLive-FL")
px.dossier_reaper.setText(r"\\REAPER-PC\lv1-reaper")
args = winproc.decouper_ligne(prog.args.text())
check("xtouch : REAPER distant", px.valider() == [] and args[args.index("--reaper") + 1] == "192.0.2.30:8000:9000"
      and args[args.index("--pilote") + 1] == "TracksLive-FL"
      and args[args.index("--dossier-reaper") + 1] == r"\\REAPER-PC\lv1-reaper" and "--sans-reaper-lv1" in args)
mx2 = M.Module(dict(M.defauts_installes(tmp)[2]), tmp, print)
mx2.d["cmd"] = [mx2.d["cmd"][0]] + args
px2 = PageXTouch(mx2)
check("xtouch : REAPER distant relu", px2.reaper_loin.isChecked() and px2.reaper_ip.text() == "192.0.2.30"
      and px2.pilote.text() == "TracksLive-FL" and px2.arguments().count("--sans-reaper-lv1") == 1)
px2.reaper_loin.setChecked(False)
a2 = px2.arguments()
check("xtouch : retour en local", "--reaper" not in a2 and "--pilote" not in a2 and "--dossier-reaper" not in a2)

# 6. profils : instantané puis rappel (modules actifs, super bridge, Arena)
if os.path.isdir(os.path.join(SB, "sb")):
    reg2 = config.defaut()                         # le dossier de test passe par les réglages du hub, comme en vrai
    reg2["modules"] = {"switch": {"cwd": dossier}, "xtouch-qlcplus": {"cwd": xq_dossier}}
    g = M.Gestionnaire(M.definitions(reg2), tmp, print)
    p1 = profils.capturer(reg2, g)
    check("profil : capturé", p1["push-arena"]["host"] == "127.0.0.1" and p1["switch"]["mode_depart"] == "lv1"
          and p1["actifs"]["push-arena"] is True)
    p2 = json.loads(json.dumps(p1))
    p2["actifs"]["push-arena"] = False
    p2["push-arena"]["host"] = "100.64.0.10"
    p2["switch"]["mode_depart"] = "lumiere"
    changes = profils.appliquer(p2, reg2, g)
    t = open(cy, encoding="utf-8", newline="").read()
    cfg = json.load(open(os.path.join(dossier, "switch.json"), encoding="utf-8"))
    check("profil : rappelé", Y.lire(t, ("arena", "host")) == "100.64.0.10" and cfg["mode_depart"] == "lumiere"
          and g.par_id["push-arena"].actif is False and reg2["modules"]["push-arena"]["actif"] is False)
    check("profil : changés", changes == ["push-arena", "switch"])
    check("profil : rien à refaire", profils.appliquer(p2, reg2, g) == [])
    check("profil : QLC+ capturé", p1["xtouch-qlcplus"]["qlc"]["ip"] == "10.0.0.6")
    # profil d'avant X-Touch – QLC+ : QLC+ dans « superbridge », pas de clé « lumiere »
    p3 = json.loads(json.dumps(p2))
    del p3["xtouch-qlcplus"]
    p3["switch"]["qlc"] = {"ip": "10.0.0.7", "port": 9999}
    p3["switch"].pop("lumiere")
    p3["switch"]["mode_depart"] = "lv1"
    changes = profils.appliquer(p3, reg2, g)
    cq = json.load(open(os.path.join(xq_dossier, "xtouch_qlcplus.json"), encoding="utf-8"))
    cfg = json.load(open(os.path.join(dossier, "switch.json"), encoding="utf-8"))
    check("profil ancien : QLC+ repris", cq["qlc"] == {"ip": "10.0.0.7", "port": 9999} and cfg["mode_depart"] == "lv1"
          and cfg["lumiere"]["port"] == 9311 and "qlc" not in cfg)
    check("profil ancien : changés", changes == ["switch", "xtouch-qlcplus"])

# 7. actions (contrat v2) : le libellé part avec l'état, le signal du hub appelle la fonction
import superhub_client  # noqa: E402
import threading  # noqa: E402
fait = threading.Event()
rp = superhub_client.Rapporteur("essai_actions", adresse="")
superhub_client.ecouter_actions("essai_actions_%d" % os.getpid(), {"go": ("Go!", fait.set)}, rp)
check("actions : libellés", rp.actions == [["go", "Go!"]])
check("actions : signal", winproc.signaler(superhub_client.nom_action("essai_actions_%d" % os.getpid(), "go"))
      and fait.wait(2))

check("superbridge.json de Joseph intact",
      (os.path.getmtime(VRAI_SB) if os.path.exists(VRAI_SB) else None) == vrai_avant)

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
