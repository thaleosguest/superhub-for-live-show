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
    sauve = (I.contenu, I.hub_tourne, I.SB_PERSO)
    I.contenu, I.hub_tourne, I.SB_PERSO = (lambda: src), (lambda: False), perso
    try:
        r = I.installer(cible, bureau=False, copier_xtouch=False, copier_sb=True, journal=lambda *_: None,
                        systeme=False)
    finally:
        I.contenu, I.hub_tourne, I.SB_PERSO = sauve
    sw = os.path.join(cible, "modules", "switch", "switch.json")
    check("0.2.0 : installé", r is None and os.path.exists(os.path.join(cible, "modules", "switch", "Switch.exe")))
    check("0.2.0 : réglages installés repris pour Switch", lire(sw) == '{"mode_depart": "lv1"}')
    check("0.2.0 : ancien fichier gardé", lire(ancien) == '{"mode_depart": "lv1"}')

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
