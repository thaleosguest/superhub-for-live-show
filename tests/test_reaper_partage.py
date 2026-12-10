"""Test : PC de REAPER pour une LV1 sur un autre PC (superhub/reaper_partage.py et sa page). Aucune commande réelle :
``net share`` / ``netsh`` remplacés par un faux ; REAPER LV1 simulé dans un dossier temporaire.

    py tests/test_reaper_partage.py
"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
from superhub import reaper_partage as RP  # noqa: E402

ok, pourquoi = True, []


def check(nom, cond, info=""):
    global ok
    print(("ok     " if cond else "ÉCHEC  ") + nom + (("  " + str(info)) if info else ""))
    if not cond:
        pourquoi.append(nom)
    ok = ok and bool(cond)


tmp = tempfile.mkdtemp(prefix="superhub_reaper_")
try:
    reaper = os.path.join(tmp, "REAPER LV1")
    scripts = os.path.join(tmp, "SuperHub", "modules", "xtouch-lv1", "reaper")
    os.makedirs(reaper)
    os.makedirs(scripts)
    with open(os.path.join(reaper, "reaper-kb.ini"), "w", newline="") as f:
        f.write('SCR 4 0 RSabc123 "Custom: lv1_scenes.lua" %s\r\n'
                'SCR 4 0 RSdef456 "Custom: lv1_sync_tracks.lua" %s\r\n'
                % (os.path.join(scripts, "lv1_scenes.lua"), os.path.join(scripts, "lv1_sync_tracks.lua")))
    with open(os.path.join(reaper, "reaper.ini"), "w", newline="") as f:
        f.write('[reaper]\r\ncsurf_cnt=1\r\ncsurf_0=OSC "XTouch-LV1" 3 8000 "127.0.0.1" 9000 1024 10 ""\r\nlang=x\r\n')

    cmds = []

    def faux(cmd, code=0):
        cmds.append(list(cmd))
        return code, ""

    check("adresses : liste propre", RP.adresses("192.168.1.50, 100.64.0.10 192.168.1.50") ==
          ["192.168.1.50", "100.64.0.10"])
    for faux_texte in ("foh-pc-1", "192.168.1.300", "0.0.0.0", "::1"):
        try:
            RP.adresses(faux_texte)
            check("adresse refusée : %s" % faux_texte, False)
        except ValueError:
            check("adresse refusée : %s" % faux_texte, True)
    check("dossier d'échange = exchange des scripts de REAPER",
          RP.dossier_echange(reaper) == os.path.join(scripts, "exchange"), RP.dossier_echange(reaper))
    check("OSC lu", RP.osc_ip(reaper) == "127.0.0.1")

    fait = RP.mettre_en_place("192.168.1.50, 100.64.0.10", qui="REAPER-PC\\showuser", reaper_dir=reaper, run=faux)
    share = [c for c in cmds if c[:2] == ["net", "share"] and len(c) > 2 and "=" in c[2]]
    check("partage du SEUL dossier exchange, modification pour ce compte",
          share == [["net", "share", "REAPER-LV1=" + os.path.join(scripts, "exchange"), "/GRANT:REAPER-PC\\showuser,CHANGE",
                     "/REMARK:LV1 exchange files (no scripts)"]], share)
    check("dossier exchange créé", os.path.isdir(os.path.join(scripts, "exchange")))
    adds = [c for c in cmds if c[:5] == ["netsh", "advfirewall", "firewall", "add", "rule"]]
    check("pare-feu : deux règles, limitées aux adresses du PC de la LV1",
          len(adds) == 2 and all("remoteip=192.168.1.50,100.64.0.10" in c for c in adds)
          and any("protocol=UDP" in c and "localport=8000" in c for c in adds)
          and any("protocol=TCP" in c and "localport=445" in c for c in adds), adds)
    check("règles d'avant retirées d'abord (pas de doublon)",
          [c for c in cmds if c[:5] == ["netsh", "advfirewall", "firewall", "delete", "rule"]] != [])
    check("REAPER renvoie vers la 1re adresse", RP.osc_ip(reaper) == "192.168.1.50", RP.osc_ip(reaper))
    ini = open(os.path.join(reaper, "reaper.ini"), newline="").read()
    check("reaper.ini : reste intact, fins de ligne CRLF", "lang=x\r\n" in ini and "csurf_cnt=1\r\n" in ini
          and '"192.168.1.50" 9000 1024 10 ""' in ini, repr(ini))
    check("compte rendu", len(fait) == 3 and "only REAPER-PC\\showuser" in fait[0], fait)

    try:
        RP.mettre_en_place("192.168.1.50", reaper_dir=reaper, run=lambda c: (2, "System error 5"))
        check("échec du partage : dit", False)
    except RuntimeError as e:
        check("échec du partage : dit", "Share not created" in str(e), e)
    try:
        RP.mettre_en_place("192.168.1.50", reaper_dir=os.path.join(tmp, "rien"), run=faux)
        check("REAPER LV1 absent : dit", False)
    except RuntimeError as e:
        check("REAPER LV1 absent : dit", "no LV1 scripts" in str(e), e)

    cmds.clear()
    RP.retirer(reaper_dir=reaper, run=faux)
    check("Remove : partage et règles retirés, OSC remis", ["net", "share", "REAPER-LV1", "/delete", "/y"] in cmds
          and sum(1 for c in cmds if c[:5] == ["netsh", "advfirewall", "firewall", "delete", "rule"]) == 2
          and RP.osc_ip(reaper) == "127.0.0.1", cmds)

    # côté PC de la LV1
    check("chemin du partage", RP.chemin_partage("192.168.1.60") == r"\\192.168.1.60\REAPER-LV1",
          RP.chemin_partage("192.168.1.60"))
    cmds.clear()
    RP.ouvrir_retour("192.168.1.60", run=faux)
    check("PC de la LV1 : UDP 9000 ouvert au seul PC de REAPER",
          any(c[:5] == ["netsh", "advfirewall", "firewall", "add", "rule"] and "localport=9000" in c
              and "protocol=UDP" in c and "remoteip=192.168.1.60" in c for c in cmds), cmds)
    try:
        RP.ouvrir_retour("192.168.1.60, 10.0.0.1", run=faux)
        check("PC de la LV1 : une seule adresse", False)
    except ValueError:
        check("PC de la LV1 : une seule adresse", True)

    # page des réglages (Qt hors écran), sans commande réelle
    from PySide6.QtWidgets import QApplication
    from superhub import config, modules as M
    from superhub.reglages import PAGES
    app = QApplication([])
    RP.lancer = lambda cmd: (1, "")
    config_charger = config.charger
    config.charger = lambda *a, **k: {"reaper_lv1_pc": "192.168.1.50"}
    try:
        mod = M.Module([d for d in M.definitions() if d["id"] == "reaper"][0], tmp, print)
        page = PAGES["reaper"](mod)
        check("page REAPER LV1 : adresse relue", page.ips.text() == "192.168.1.50")
        vrai_etat = RP.etat
        try:
            RP.etat = lambda *a, **k: {"partage": True, "regles": True, "osc": "100.64.0.10"}
            page._montrer(["Share ...", "Firewall ..."])
            check("page : état en vert quand tout est en place", page.maintenant.text().startswith("✔  SET UP")
                  and "#3ecf6a" in page.maintenant.styleSheet() and not page.etat.isHidden(), page.maintenant.text())
            RP.etat = lambda *a, **k: {"partage": True, "regles": False, "osc": "127.0.0.1"}
            page._montrer()
            check("page : état en orange quand c'est partiel", "PARTLY" in page.maintenant.text()
                  and "#e0a030" in page.maintenant.styleSheet() and page.etat.isHidden(), page.maintenant.text())
            RP.etat = lambda *a, **k: {"partage": False, "regles": False, "osc": "127.0.0.1"}
            page._montrer()
            check("page : rien en place", page.maintenant.text().startswith("Not set up"))
        finally:
            RP.etat = vrai_etat
        page.ips.setText("pas une ip")
        check("page : adresse fausse refusée à l'enregistrement", page.valider() != [])
        page.ips.setText("100.64.0.10")
        reg = {}
        page.appliquer(reg)
        check("page : adresse gardée dans superhub.json", page.valider() == [] and reg == {"reaper_lv1_pc": "100.64.0.10"})
        # page XTouch-LV1 : Connect remplit le dossier d'après l'adresse (dossier injoignable : rien n'est ouvert)
        from superhub import reglages
        ouverts = []
        startfile = getattr(os, "startfile", None)
        os.startfile = ouverts.append
        try:
            px = PAGES["xtouch-lv1"](M.Module([d for d in M.definitions() if d["id"] == "xtouch-lv1"][0], tmp, print))
            px.reaper_loin.setChecked(True)
            px.reaper_ip.setText("192.0.2.7")
            px._connecter()
            check("Connect : dossier rempli et ouvert pour que Windows demande le compte",
                  px.dossier_reaper.text() == r"\\192.0.2.7\REAPER-LV1" and ouverts == [r"\\192.0.2.7\REAPER-LV1"],
                  (px.dossier_reaper.text(), ouverts, px.connexion.text()))
            px.reaper_ip.setText("pas-une-ip")
            ouverts.clear()
            px._connecter()
            check("Connect : adresse fausse, rien ouvert", ouverts == [] and "address" in px.connexion.text())
        finally:
            if startfile:
                os.startfile = startfile
            reglages  # noqa: B018
    finally:
        config.charger = config_charger
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
