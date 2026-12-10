"""Installeur 0.1.5 : REAPER LV1 rebranché sur le XTouch-LV1 de SuperHub (panne du 2026-12-02 : pistes et scènes plus
synchronisées, XTouch-LV1 écrivant dans modules\\xtouch-lv1\\reaper et REAPER lisant Programs\\XTouch-LV1\\reaper).

Tout se passe dans un dossier temporaire : jamais dans le vrai REAPER LV1 ni dans le vrai XTouch-LV1.

  py tests/test_installeur.py
"""
import json
import os
import sys
import tempfile

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ICI, "installeur"))

import installeur as I  # noqa: E402

ok = True


def check(nom, cond):
    global ok
    print(("ok   " if cond else "ÉCHEC ") + nom)
    ok = ok and bool(cond)


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        f.write(texte)


def lire(chemin):
    with open(chemin, encoding="utf-8", newline="") as f:
        return f.read()


with tempfile.TemporaryDirectory() as tmp:
    reaper = os.path.join(tmp, "REAPER LV1")
    tc = os.path.join(tmp, "XTouch-LV1", "reaper")
    hub = os.path.join(tmp, "SuperHub", "modules", "xtouch-lv1", "reaper")
    vrais = (I.REAPER_LV1, I.XTOUCH_TC)
    for d in (tc, hub):
        for s in ("lv1_scenes.lua", "lv1_sync_tracks.lua", "lv1_meter_bridge.lua", "lv1_firstrun.lua"):
            ecrire(os.path.join(d, s), "-- %s\n" % s)
    kb = ("SCR 4 0 RS4987ae9a3d443a49bf4bb8a0de528574b3c82522 \"Custom: lv1_scenes.lua\" %s\\lv1_scenes.lua\r\n"
          "SCR 4 0 RS09aa71450c2d57d313935174868aa064ca77cef1 \"Custom: lv1_sync_tracks.lua\" %s\\lv1_sync_tracks.lua\r\n"
          "KEY 1 65 _RS09aa71450c2d57d313935174868aa064ca77cef1 0\r\n"
          "SCR 4 0 RS1111111111111111111111111111111111111111 \"Custom: autre.lua\" C:\\autre.lua\r\n"
          "SCR 4 0 RS214fbd3e1ac98650931e44459a132da1bc864616 \"Custom: lv1_meter_bridge.lua\" %s\\lv1_meter_bridge.lua\r\n"
          % (tc, tc, tc))
    ecrire(os.path.join(reaper, "reaper-kb.ini"), kb)
    demarrage = ("-- à moi\r\n" + I.DEBUT_BLOC + "\r\ndofile([[%s\\lv1_firstrun.lua]])\r\n" % tc
                 + "do local c = reaper.NamedCommandLookup(\"_RS4987ae9a3d443a49bf4bb8a0de528574b3c82522\") end\r\n"
                 + I.FIN_BLOC + "\r\n")
    ecrire(os.path.join(reaper, "Scripts", "__startup.lua"), demarrage)

    check("branché sur Total Control", I.scripts_branches(reaper) == {os.path.normcase(tc)})
    check("à rebrancher vers SuperHub", I.a_rebrancher(reaper, hub))
    check("rien à faire vers Total Control", not I.a_rebrancher(reaper, tc))
    n = I.rebrancher_reaper(reaper, hub, journal=lambda t: None)
    nouveau = lire(os.path.join(reaper, "reaper-kb.ini"))
    check("3 scripts + dofile rebranchés", n == 4)
    check("chemins de SuperHub", nouveau.count(hub) == 3 and tc not in nouveau)
    check("identifiants gardés (boutons, raccourcis)", "RS4987ae9a3d443a49bf4bb8a0de528574b3c82522 \"Custom: lv1_scenes"
          in nouveau and "KEY 1 65 _RS09aa71450c2d57d313935174868aa064ca77cef1 0" in nouveau)
    check("autres scripts intacts", "\"Custom: autre.lua\" C:\\autre.lua" in nouveau)
    check("CRLF gardé", "\r\n" in nouveau and "\n\n" not in nouveau.replace("\r\n", "\n"))
    d = lire(os.path.join(reaper, "Scripts", "__startup.lua"))
    check("__startup.lua : dofile rebranché, le reste gardé",
          "dofile([[%s\\lv1_firstrun.lua]])" % hub in d and d.startswith("-- à moi") and "_RS4987ae" in d)
    check("sauvegardes .avant-superhub", lire(os.path.join(reaper, "reaper-kb.ini") + I.SAUVEGARDE) == kb
          and lire(os.path.join(reaper, "Scripts", "__startup.lua") + I.SAUVEGARDE) == demarrage)
    check("plus rien à rebrancher", not I.a_rebrancher(reaper, hub) and I.rebrancher_reaper(reaper, hub) == 0)

    # retour sur Total Control (désinstallation) : sauvegarde d'origine gardée
    check("retour vers Total Control", I.rebrancher_reaper(reaper, tc, journal=lambda t: None) == 4
          and I.scripts_branches(reaper) == {os.path.normcase(tc)})
    check("sauvegarde d'origine pas écrasée", lire(os.path.join(reaper, "reaper-kb.ini") + I.SAUVEGARDE) == kb)

    # script absent dans le nouveau dossier : ligne laissée telle quelle
    os.remove(os.path.join(hub, "lv1_meter_bridge.lua"))
    I.rebrancher_reaper(reaper, hub, journal=lambda t: None)
    check("script absent : ligne gardée", "%s\\lv1_meter_bridge.lua" % tc in lire(os.path.join(reaper, "reaper-kb.ini")))

    # suite.json : chemin de REAPER LV1 noté une fois, rien sans reaper.exe
    xt = os.path.dirname(hub)
    check("suite.json : pas de reaper.exe -> rien", not I.suite_json(xt, reaper))
    ecrire(os.path.join(reaper, "reaper.exe"), "")
    check("suite.json écrit", I.suite_json(xt, reaper)
          and json.load(open(os.path.join(xt, "suite.json"), encoding="utf-8"))["reaper"] == os.path.join(reaper, "reaper.exe"))
    check("suite.json pas réécrit", not I.suite_json(xt, reaper))

    # REAPER sans scripts LV1 : rien
    vide = os.path.join(tmp, "vide")
    os.makedirs(vide)
    check("REAPER sans scripts LV1 : rien", not I.a_rebrancher(vide, hub) and I.rebrancher_reaper(vide, hub) == 0)
    check("vrais dossiers jamais touchés", (I.REAPER_LV1, I.XTOUCH_TC) == vrais and tmp not in I.REAPER_LV1)

    # 0.2.0 (étape 4) : mise à jour d'un SuperHub d'avant -> réglages du super bridge installé COPIÉS pour Switch
    src = os.path.join(tmp, "paquet")
    ecrire(os.path.join(src, "SuperHub.exe"), "")
    ecrire(os.path.join(src, "modules", "switch", "Switch.exe"), "")
    cible = os.path.join(tmp, "installe")
    ecrire(os.path.join(cible, "SuperHub.exe"), "")
    ancien = os.path.join(cible, "modules", "superbridge", "superbridge.json")
    ecrire(ancien, '{"mode_depart": "lv1"}')
    perso = os.path.join(tmp, "perso_superbridge.json")
    ecrire(perso, '{"mode_depart": "lumiere"}')
    sauve = (I.contenu, I.hub_tourne, I.SB_PERSO, I.exes_occupes)
    # jamais les vrais programmes de ce PC (2026-12-10 : le Switch de Joseph, ouvert, faisait refuser l'essai)
    I.contenu, I.hub_tourne, I.SB_PERSO, I.exes_occupes = (lambda: src), (lambda: False), perso, (lambda *a: [])
    try:
        r = I.installer(cible, apps=["xtouch-qlcplus"], bureau=False, copier_xtouch=False, copier_sb=True,
                        journal=lambda *_: None, systeme=False)
    finally:
        I.contenu, I.hub_tourne, I.SB_PERSO, I.exes_occupes = sauve
    sw = os.path.join(cible, "modules", "switch", "switch.json")
    check("0.2.0 : installé", r is None and os.path.exists(os.path.join(cible, "modules", "switch", "Switch.exe")))
    check("0.2.0 : réglages installés repris pour Switch", lire(sw) == '{"mode_depart": "lv1"}')
    check("0.2.0 : ancien fichier gardé", lire(ancien) == '{"mode_depart": "lv1"}')

    # ---- 0.3.0 (étape 5) : une case par app -------------------------------------------------------------------
    check("VSC – REAPER entraîne X-Touch – LV1", I.completer(["reaper", "push-arena"]) == ["reaper", "xtouch-lv1",
                                                                                          "push-arena"])
    check("dossiers des apps X-Touch : avec Switch", I.dossiers_de(["xtouch-qlcplus"]) == {"xtouch-qlcplus", "switch"})
    src2 = os.path.join(tmp, "paquet2")
    for rel in ("SuperHub.exe", r"modules\gain-recall\XM32_Gain_Recall_LV1.exe", r"modules\switch\Switch.exe",
                r"modules\xtouch-lv1\XTouch-LV1.exe", r"modules\push-arena\Push-Arena.exe"):
        ecrire(os.path.join(src2, rel), "")
    cible2 = os.path.join(tmp, "installe2")
    sauve = (I.contenu, I.hub_tourne, I.exes_occupes)
    I.contenu, I.hub_tourne, I.exes_occupes = (lambda: src2), (lambda: False), (lambda *a: [])
    try:
        check("1re installation : toutes les apps cochées", I.choix_par_defaut(cible2, os.path.join(tmp, "rien"))
              == I.IDS)
        r = I.installer(cible2, apps=["push-arena"], bureau=False, copier_xtouch=False, copier_sb=False,
                        journal=lambda *_: None, systeme=False)
    finally:
        I.contenu, I.hub_tourne, I.exes_occupes = sauve
    check("seulement l'app choisie", r is None and sorted(os.listdir(os.path.join(cible2, "modules"))) == ["push-arena"]
          and os.path.exists(os.path.join(cible2, "SuperHub.exe")))
    check("mise à jour : apps déjà là cochées", I.choix_par_defaut(cible2, os.path.join(tmp, "rien")) == ["push-arena"])

    # ---- VSC – REAPER : copie du REAPER LV1 de Total Control ------------------------------------------------------
    tc_reaper = os.path.join(tmp, "Programs", "REAPER LV1")
    ecrire(os.path.join(tc_reaper, "reaper.exe"), "exe")
    ecrire(os.path.join(tc_reaper, "reaper-license.rk"), "licence")
    ini = ("[REAPER]\r\nnewprojtmpl=%s\\ProjectTemplates\\LV1 Multitrack.RPP\r\nvstpath64=%s\\NoPlugins\r\n"
           "defsavepath=C:\\Docs\\REAPER LV1 Projects\r\nrecent=%s\\REAPER Media\\prise.wav\r\n"
           "defrecpath=%s\\REAPER Media\r\n" % (tc_reaper, tc_reaper.upper(), tc_reaper, tc_reaper))
    ecrire(os.path.join(tc_reaper, "reaper.ini"), ini)
    ecrire(os.path.join(tc_reaper, "REAPER Media", "prise.wav"), "audio")       # enregistrements : pas copiés
    ecrire(os.path.join(tc_reaper, "Data", "REAPER Media", "x.txt"), "x")      # même nom plus bas : copié
    ecrire(os.path.join(tc_reaper, "reaper-kb.ini"), kb)              # scripts LV1 de Total Control (tc)
    ecrire(os.path.join(tc_reaper, "Scripts", "__startup.lua"), demarrage)
    cible3 = os.path.join(tmp, "installe3")
    scripts3 = os.path.join(cible3, "modules", "xtouch-lv1", "reaper")
    for s in ("lv1_scenes.lua", "lv1_sync_tracks.lua", "lv1_meter_bridge.lua", "lv1_firstrun.lua"):
        ecrire(os.path.join(scripts3, s), "-- %s\n" % s)
    check("REAPER : copie prévue", I.reaper_a_faire(cible3, tc_reaper) == "copier")
    quoi = I.installer_reaper(cible3, lambda *_: None, reaper_ancien=tc_reaper)
    vsc = os.path.join(cible3, "modules", "vsc-reaper")
    check("REAPER copié (licence comprise)", quoi == "copier" and lire(os.path.join(vsc, "reaper-license.rk")) == "licence")
    ini3 = lire(os.path.join(vsc, "reaper.ini"))
    check("REAPER : chemins vers le nouveau dossier", "newprojtmpl=%s\\ProjectTemplates" % vsc in ini3
          and "vstpath64=%s\\NoPlugins" % vsc in ini3 and "defsavepath=C:\\Docs\\REAPER LV1 Projects" in ini3)
    check("REAPER : enregistrements pas copiés, chemins gardés vers l'ancien dossier",
          not os.path.exists(os.path.join(vsc, "REAPER Media"))
          and os.path.exists(os.path.join(vsc, "Data", "REAPER Media", "x.txt"))
          and "recent=%s\\REAPER Media\\prise.wav" % tc_reaper in ini3
          and "defrecpath=%s\\REAPER Media\r\n" % tc_reaper in ini3)
    kb3 = lire(os.path.join(vsc, "reaper-kb.ini"))
    check("REAPER : scripts LV1 de SuperHub, identifiants gardés", kb3.count(scripts3) == 3 and tc not in kb3
          and "RS4987ae9a3d443a49bf4bb8a0de528574b3c82522" in kb3)
    check("REAPER : ancien dossier intact", lire(os.path.join(tc_reaper, "reaper.ini")) == ini
          and lire(os.path.join(tc_reaper, "reaper-kb.ini")) == kb)
    check("REAPER : suite.json vers VSC – REAPER",
          json.load(open(os.path.join(cible3, "modules", "xtouch-lv1", "suite.json"), encoding="utf-8"))["reaper"]
          == os.path.join(vsc, "reaper.exe"))
    check("REAPER : ensuite gardé tel quel", I.reaper_a_faire(cible3, tc_reaper) == "garder")
    xt_old = os.path.join(tmp, "xt_old")
    ecrire(os.path.join(xt_old, "suite.json"), json.dumps({"reaper": os.path.join(tc_reaper, "reaper.exe")}))
    check("suite.json : ancien chemin remplacé", I.suite_json(xt_old, vsc))

    # ---- VSC – REAPER neuf : réglage façon Tracks Live (sans téléchargement) -------------------------------------
    import vsc_reaper as VR  # noqa: E402
    neuf = os.path.join(tmp, "reaper_neuf")
    ecrire(os.path.join(neuf, "reaper.ini"), "[REAPER]\r\n")
    habituel = os.path.join(tmp, "AppData_REAPER")
    ecrire(os.path.join(habituel, "REAPER.ini"), "[REAPER]\r\nx=1\r\n[audioconfig]\r\nmode=3\r\n")
    ecrire(os.path.join(habituel, "reaper-vstplugins64.ini"), "plugins")
    projets = os.path.join(tmp, "Projets")
    VR.regler(neuf, scripts3, habituel, lambda *_: None, projets=projets)
    kbn = lire(os.path.join(neuf, "reaper-kb.ini"))
    check("neuf : 3 actions LV1", kbn.count('"Custom: lv1_') == 3
          and VR.command_id(os.path.join(scripts3, "lv1_scenes.lua")) in kbn)
    st = lire(os.path.join(neuf, "Scripts", "__startup.lua"))
    check("neuf : démarrage (firstrun + scènes + vumètres)", VR.BEGIN in st and "lv1_firstrun.lua" in st
          and "lv1_meter_bridge.lua" in st)
    inin = lire(os.path.join(neuf, "reaper.ini"))
    check("neuf : OSC, projets, carte son", 'OSC "XTouch-LV1" 3 8000' in inin and "defsavepath=%s" % projets in inin
          and "mode=3" in inin and os.path.isdir(projets))
    check("neuf : liste des plugins reprise", lire(os.path.join(neuf, "reaper-vstplugins64.ini")) == "plugins")
    faux = os.path.join(tmp, "faux_setup.exe")
    ecrire(faux, "pas REAPER")
    try:
        VR.telecharger(tmp, lambda *_: None, setup=faux)
        check("installeur de REAPER faux : refusé", False)
    except RuntimeError as e:
        check("installeur de REAPER faux : refusé", "checksum" in str(e))

    # ---- anciennes installations ----------------------------------------------------------------------------------
    import anciens as A  # noqa: E402
    vieux = os.path.join(tmp, "installe4")
    ecrire(os.path.join(vieux, "modules", "pxr", "PushXTouchResolume.exe"), "")
    ecrire(os.path.join(vieux, "modules", "pxr", "_internal", "x.dll"), "")
    ecrire(os.path.join(vieux, "modules", "superbridge", "superbridge.json"), "{}")
    ecrire(os.path.join(vieux, "modules", "superbridge", "journaux", "j.txt"), "")
    ecrire(os.path.join(vieux, "modules", "superbridge", "SuperBridge.exe"), "")
    A.nettoyer_vieux_modules(vieux, lambda *_: None)
    check("vieux modules : programmes retirés, réglages gardés",
          os.listdir(os.path.join(vieux, "modules", "pxr")) == []
          and sorted(os.listdir(os.path.join(vieux, "modules", "superbridge"))) == ["journaux", "superbridge.json"])
    progs = os.path.join(tmp, "Progs")
    menu = os.path.join(tmp, "Menu")
    bureau = os.path.join(tmp, "Bureau")
    ecrire(os.path.join(progs, "XTouch-LV1", "XTouch-LV1.exe"), "")
    ecrire(os.path.join(progs, "XTouch-LV1", "_internal", "a.dll"), "")
    ecrire(os.path.join(progs, "XTouch-LV1", "xtouch_ecran.json"), "{}")
    ecrire(os.path.join(progs, "XTouch-LV1", "xtouch_journal_1.txt"), "")
    ecrire(os.path.join(progs, "X32 Gain Recall", "XM32_Gain_Recall_LV1.exe"), "")
    ecrire(os.path.join(progs, "Total Control for LV1", "installed.json"), "{}")
    ecrire(os.path.join(menu, "Total Control for LV1", "XTouch-LV1.lnk"), "")
    ecrire(os.path.join(bureau, "XTouch-LV1.lnk"), "")
    ecrire(os.path.join(bureau, "Autre.lnk"), "")
    sauve = (A.TC_XT, A.TC_GR, A.TC_SUITE, A._dossiers_lnk, A.systeme.gainrecall_sans_demarrage)
    A.TC_XT, A.TC_GR = os.path.join(progs, "XTouch-LV1"), os.path.join(progs, "X32 Gain Recall")
    A.TC_SUITE = os.path.join(progs, "Total Control for LV1")
    A._dossiers_lnk = lambda: (menu, bureau, os.path.join(menu, "Startup"))
    A.systeme.gainrecall_sans_demarrage = lambda d, j: None
    try:
        check("Total Control vu", A.total_control())
        A.retirer_total_control(lambda *_: None)
    finally:
        A.TC_XT, A.TC_GR, A.TC_SUITE, A._dossiers_lnk, A.systeme.gainrecall_sans_demarrage = sauve
    check("Total Control retiré, réglages XTouch-LV1 gardés",
          sorted(os.listdir(os.path.join(progs, "XTouch-LV1"))) == ["xtouch_ecran.json", "xtouch_journal_1.txt"]
          and not os.path.exists(os.path.join(progs, "X32 Gain Recall"))
          and not os.path.exists(os.path.join(progs, "Total Control for LV1"))
          and not os.path.exists(os.path.join(menu, "Total Control for LV1")))
    check("raccourcis de Total Control seulement", os.listdir(bureau) == ["Autre.lnk"])
    check("vrais dossiers d'anciens jamais touchés", tmp not in A.TC_XT and tmp not in A.TC_GR and tmp not in A.PXR)

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
