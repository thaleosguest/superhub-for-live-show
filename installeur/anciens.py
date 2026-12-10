"""Anciennes installations remplacées par SuperHub (étape 5, 2026-12-10, choix de Joseph « a » et « a ») :

- Total Control for LV1 (Programs\\XTouch-LV1, Programs\\X32 Gain Recall, Programs\\Total Control for LV1, menu
  Démarrer, raccourcis du Bureau, Gain Recall lancé avec Windows) : retiré APRÈS la copie des réglages de XTouch-LV1.
  Gardés : les réglages de XTouch-LV1 (dans son dossier, comme « garder les réglages » de Total Control), les données
  de Gain Recall (%APPDATA%\\X32 Gain Recall), la règle de pare-feu TouchOSC (servie par le Gain Recall de SuperHub),
  le dossier REAPER LV1 (sauvegarde : VSC – REAPER en est une copie) et Documents\\REAPER LV1 Projects.
- Push X-Touch Resolume installé seul (Programs\\push-xtouch-resolume, raccourcis, démarrage avec Windows, inscription
  dans Paramètres › Applications) : retiré ; ses réglages (%APPDATA%\\push-xtouch-resolume) restent.
- Modules d'avant la 0.2.0 dans SuperHub (modules\\superbridge, modules\\pxr) : programmes retirés, fichiers de
  réglages (*.json) et journaux gardés.
Rien de tout cela n'est fait si un de ces programmes tourne (l'installeur le dit avant).
"""
import os
import shutil

import systeme

PROGS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")
APPDATA = os.environ.get("APPDATA", "")
TC_XT = os.path.join(PROGS, "XTouch-LV1")
TC_GR = os.path.join(PROGS, "X32 Gain Recall")
TC_SUITE = os.path.join(PROGS, "Total Control for LV1")
TC_REAPER = os.path.join(PROGS, "REAPER LV1")
PXR = os.path.join(PROGS, "push-xtouch-resolume")
XT_PERSO = ["xtouch_courbe_fader.json", "xtouch_ecran.json", "xtouch_couleurs.json", "xtouch_lv1_choix.json",
            "xtouch_rtpmidi.json"]
TC_LIENS = ("XTouch-LV1.lnk", "X32 Gain Recall.lnk", "REAPER LV1.lnk")
PXR_LIEN = "Push X-Touch Resolume.lnk"
PXR_CLE = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\push-xtouch-resolume"
VIEUX_MODULES = ("superbridge", "pxr")


def _dossiers_lnk():
    """(menu Démarrer\\Programmes, Bureau, Démarrage) de l'utilisateur."""
    menu = os.path.join(APPDATA, "Microsoft", "Windows", "Start Menu", "Programs")
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)          # CSIDL_DESKTOPDIRECTORY
        bureau = buf.value
    except (AttributeError, OSError):
        bureau = os.path.join(os.path.expanduser("~"), "Desktop")
    return menu, bureau, os.path.join(menu, "Startup")


def total_control():
    return any(os.path.exists(p) for p in (os.path.join(TC_XT, "XTouch-LV1.exe"),
                                            os.path.join(TC_GR, systeme.GR_EXE), TC_SUITE))


def pxr_seul():
    return os.path.exists(os.path.join(PXR, "PushXTouchResolume.exe"))


def dossiers_a_verifier():
    """Dossiers dont aucun programme ne doit tourner avant le retrait."""
    return [d for d in (TC_XT, TC_GR, PXR) if os.path.isdir(d)]


def _supprimer(p):
    if os.path.isdir(p):
        shutil.rmtree(p)
    elif os.path.exists(p):
        os.remove(p)


def retirer_total_control(journal):
    if os.path.isdir(TC_XT):                               # programme retiré, réglages et journaux gardés
        for nom in os.listdir(TC_XT):
            if nom not in XT_PERSO and not nom.startswith("xtouch_journal_"):
                _supprimer(os.path.join(TC_XT, nom))
        journal("Total Control: XTouch-LV1 removed (its settings stay in %s)" % TC_XT)
    if os.path.isdir(TC_GR):
        systeme.gainrecall_sans_demarrage(TC_GR, journal)
        shutil.rmtree(TC_GR)
        journal("Total Control: X32 Gain Recall removed (scenes and settings stay in %APPDATA%\\X32 Gain Recall)")
    shutil.rmtree(TC_SUITE, ignore_errors=True)
    menu, bureau, _demarrage = _dossiers_lnk()
    shutil.rmtree(os.path.join(menu, "Total Control for LV1"), ignore_errors=True)
    for nom in TC_LIENS:
        try:
            os.remove(os.path.join(bureau, nom))
        except OSError:
            pass
    journal("Total Control for LV1 removed (REAPER LV1 folder kept as a backup)")


def retirer_pxr(journal):
    shutil.rmtree(PXR, ignore_errors=True)
    for d in _dossiers_lnk():
        try:
            os.remove(os.path.join(d, PXR_LIEN))
        except OSError:
            pass
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, PXR_CLE)
    except OSError:
        pass
    journal("Push X-Touch Resolume (separate install) removed (its settings stay in %APPDATA%\\push-xtouch-resolume)")


def nettoyer_vieux_modules(cible, journal):
    """Modules d'avant la 0.2.0 : tout retiré sauf les fichiers de réglages (*.json) et les journaux."""
    for m in VIEUX_MODULES:
        d = os.path.join(cible, "modules", m)
        if not os.path.isdir(d):
            continue
        for nom in os.listdir(d):
            if not nom.lower().endswith(".json") and nom != "journaux":
                _supprimer(os.path.join(d, nom))
        journal("Old module folder cleaned: %s (settings kept)" % d)
