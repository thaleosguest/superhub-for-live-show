"""Installeur de SuperHub for LV1/QLC+/ARENA : UN exe qui installe le hub et les apps choisies (compilé par build.py).

- Dossier : %LOCALAPPDATA%\\Programs\\SuperHub (sans droits administrateur pour installer ; SuperHub, lui, demande
  l'admin à chaque lancement : X-Touch – LV1 et Gain Recall en ont besoin).
- Étape 5 (2026-12-10, 0.3.0) : installeur UNIQUE, il remplace celui de Total Control for LV1 et celui de Push X-Touch
  Resolume. Une case par app : X32 Gain Recall, VSC – REAPER, X-Touch – LV1, X-Touch – QLC+ (Switch vient avec les
  apps X-Touch), Push – Arena. App décochée : ni installée ni mise à jour (déjà là : laissée telle quelle). Dans
  SuperHub, une app absente du disque n'a pas de carte.
  * VSC – REAPER (vsc_reaper.py) : REAPER portable dans modules\\vsc-reaper ; copie du REAPER LV1 de Total Control
    s'il existe (réglages, boutons, licence ; l'ancien dossier reste en sauvegarde), sinon REAPER téléchargé sur
    reaper.fm (empreinte + signature Cockos vérifiées) et réglé façon Tracks Live. Il a besoin des scripts LV1 de
    X-Touch – LV1 (modules\\xtouch-lv1\\reaper) : cocher VSC – REAPER coche X-Touch – LV1.
  * X32 Gain Recall : règle de pare-feu de la tablette TouchOSC (UDP 9300, réseaux privés ; une demande Windows si
    elle manque) ; modèle TouchOSC dans modules\\gain-recall\\TouchOSC.
  * Anciennes installations (anciens.py) : Total Control for LV1 et Push X-Touch Resolume installé seul retirés si on
    le veut (réglages gardés) ; modules d'avant la 0.2.0 (modules\\superbridge, modules\\pxr) nettoyés (réglages gardés).
- Réglages personnels : jamais écrasés. À la 1re installation, COPIE (les originaux ne bougent pas) des réglages de
  XTouch-LV1 installé par Total Control (calibration des faders, écran, choix de la LV1…) et de
  C:\\superbridge\\superbridge.json (copié en modules\\switch\\switch.json), si on le veut.
- REAPER ↔ X-Touch – LV1 (0.1.5, panne du 2026-12-02) : X-Touch – LV1 échange ses fichiers avec les scripts LV1 de
  REAPER dans le dossier ``reaper`` À CÔTÉ DE SON EXE ; REAPER est donc (re)branché sur modules\\xtouch-lv1\\reaper
  (lignes « Custom: lv1_*.lua » de reaper-kb.ini, mêmes identifiants de commande : boutons et raccourcis gardés ;
  ``dofile`` du bloc XTouch-LV1 de Scripts\\__startup.lua), REAPER fermé, avec une sauvegarde ``.avant-superhub`` ;
  ``suite.json`` à côté de X-Touch – LV1 donne le chemin de REAPER.
- Raccourcis : menu Démarrer + bureau. Désinstallation : Paramètres Windows › Applications.

    SuperHub_Setup_<version>.exe               fenêtre d'installation
    SuperHub_Setup_<version>.exe --silencieux [--dossier D] [--apps a,b]   sans fenêtre (essais ; jamais de REAPER
                                                 téléchargé ni d'ancienne installation retirée)
    « Uninstall SuperHub.exe » --desinstaller  (copie de l'installeur dans le dossier installé)
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading

import anciens
import systeme as win
import vsc_reaper as vr

APP = "SuperHub for LV1/QLC+/ARENA"
RACCOURCI = "SuperHub for LV1-QLC+-ARENA.lnk"     # « / » interdit dans un nom de fichier
ANCIENS_RACCOURCIS = ("SuperHub for Live Show.lnk",)
ANCIENS_EXES = {"SuperBridge", "PushXTouchResolume"}    # modules d'avant la 0.2.0
VERSION = "0.3.4"
CLE_DESINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SuperHubLiveShow"
CIBLE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", "SuperHub")
DESINSTALLEUR = "Uninstall SuperHub.exe"
NO_WINDOW = 0x08000000
XTOUCH_TC = anciens.TC_XT
XTOUCH_PERSO = anciens.XT_PERSO
SB_PERSO = r"C:\superbridge\superbridge.json"
REAPER_LV1 = anciens.TC_REAPER                      # REAPER LV1 de Total Control (copié pour VSC – REAPER)
REAPER_HABITUEL = os.path.join(os.environ.get("APPDATA", ""), "REAPER")    # carte son et plugins repris (lecture)
LIGNE_SCR = re.compile(r'^(SCR \d+ \d+ RS[0-9a-fA-F]+ "Custom: (lv1_[a-z_]+\.lua)") (.+)$')
DEBUT_BLOC, FIN_BLOC = vr.BEGIN, vr.END             # bloc de X-Touch – LV1 dans __startup.lua
SAUVEGARDE = ".avant-superhub"
TOUCHOSC = "TouchOSC template (X32 Gain Recall).lnk"

# (id, nom, version, dossiers de modules, exe qui dit qu'elle est installée)
APPS = [
    ("gainrecall", "X32 Gain Recall", "3.3.0-a7", ("gain-recall",), r"gain-recall\XM32_Gain_Recall_LV1.exe"),
    ("reaper", "VSC – REAPER", "REAPER " + vr.REAPER_VERSION, ("vsc-reaper",), r"vsc-reaper\reaper.exe"),
    ("xtouch-lv1", "X-Touch – LV1", "0.9.6", ("xtouch-lv1", "switch"), r"xtouch-lv1\XTouch-LV1.exe"),
    ("xtouch-qlcplus", "X-Touch – QLC+", "0.1.0", ("xtouch-qlcplus", "switch"), r"xtouch-qlcplus\XTouch-QLCplus.exe"),
    ("push-arena", "Push – Arena", "0.2.4", ("push-arena",), r"push-arena\Push-Arena.exe"),
]
IDS = [a[0] for a in APPS]


def completer(apps):
    """VSC – REAPER a besoin des scripts LV1 de X-Touch – LV1 : il l'entraîne."""
    apps = [a for a in IDS if a in set(apps)]
    if "reaper" in apps and "xtouch-lv1" not in apps:
        apps.insert(apps.index("reaper") + 1, "xtouch-lv1")
    return apps


def dossiers_de(apps):
    return {d for a in APPS if a[0] in apps for d in a[3]}


def apps_installees(cible):
    return [a[0] for a in APPS if os.path.exists(os.path.join(cible, "modules", a[4]))]


def choix_par_defaut(cible, reaper_ancien=REAPER_LV1):
    """1re installation : toutes. Mise à jour : celles déjà là (+ VSC – REAPER si Total Control en a un)."""
    if not os.path.exists(os.path.join(cible, "SuperHub.exe")):
        return list(IDS)
    out = apps_installees(cible)
    if os.path.exists(os.path.join(reaper_ancien, "reaper.exe")):
        out.append("reaper")
    return completer(out)


# -- REAPER : scripts LV1 branchés sur le X-Touch – LV1 installé (voir l'en-tête) ----------------------------------
def _lire(chemin):
    with open(chemin, encoding="utf-8", errors="replace", newline="") as f:
        return f.read().replace("\r\n", "\n").split("\n")


def _ecrire(chemin, lignes):
    """Comme REAPER et l'installeur de XTouch-LV1 : fin de ligne CRLF, une seule ligne vide à la fin."""
    while lignes and lignes[-1] == "":
        lignes = lignes[:-1]
    if not os.path.exists(chemin + SAUVEGARDE):
        shutil.copy2(chemin, chemin + SAUVEGARDE)        # la toute première version (avant SuperHub) est gardée
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lignes) + "\r\n")


def _chemin_scr(texte):
    texte = texte.strip()
    return texte[1:-1] if len(texte) > 1 and texte[0] == texte[-1] == '"' else texte


def scripts_branches(reaper_dir):
    """Dossiers où REAPER va chercher les scripts LV1 (lignes « Custom: lv1_*.lua » de reaper-kb.ini)."""
    kb = os.path.join(reaper_dir, "reaper-kb.ini")
    if not os.path.exists(kb):
        return set()
    return {os.path.normcase(os.path.dirname(_chemin_scr(m.group(3))))
            for m in (LIGNE_SCR.match(l) for l in _lire(kb)) if m}


def a_rebrancher(reaper_dir, scripts_dir):
    """True si REAPER a des scripts LV1 qui ne sont pas dans ``scripts_dir``."""
    dossiers = scripts_branches(reaper_dir)
    return bool(dossiers) and dossiers != {os.path.normcase(os.path.normpath(scripts_dir))}


def rebrancher_reaper(reaper_dir, scripts_dir, journal=print):
    """Lignes « Custom: lv1_*.lua » de reaper-kb.ini et ``dofile`` du bloc XTouch-LV1 de __startup.lua -> scripts de
    ``scripts_dir`` (identifiants de commande gardés). Seulement les scripts qui existent dans ``scripts_dir``.
    REAPER doit être fermé (il réécrit reaper-kb.ini en quittant). Renvoie le nombre de lignes changées."""
    kb = os.path.join(reaper_dir, "reaper-kb.ini")
    if not os.path.exists(kb):
        return 0
    lignes, n = _lire(kb), 0
    for i, l in enumerate(lignes):
        m = LIGNE_SCR.match(l)
        if not m:
            continue
        neuf = os.path.join(scripts_dir, m.group(2))
        if os.path.exists(neuf) and os.path.normcase(_chemin_scr(m.group(3))) != os.path.normcase(neuf):
            lignes[i] = "%s %s" % (m.group(1), ('"%s"' % neuf) if " " in neuf else neuf)
            n += 1
    if n:
        _ecrire(kb, lignes)
    demarrage = os.path.join(reaper_dir, "Scripts", "__startup.lua")
    premier = os.path.join(scripts_dir, "lv1_firstrun.lua")
    if os.path.exists(demarrage) and os.path.exists(premier):
        lignes, dedans, change = _lire(demarrage), False, False
        for i, l in enumerate(lignes):
            if l == DEBUT_BLOC:
                dedans = True
            elif l == FIN_BLOC:
                dedans = False
            elif dedans and l.startswith("dofile([[") and l.rstrip().endswith("lv1_firstrun.lua]])"):
                neuf = "dofile([[%s]])" % premier
                if l != neuf:
                    lignes[i], change, n = neuf, True, n + 1
        if change:
            _ecrire(demarrage, lignes)
    if n:
        journal("VSC – REAPER: LV1 scripts connected to %s" % scripts_dir)
    return n


def suite_json(xt_dir, reaper_dir):
    """suite.json de X-Touch – LV1 : chemin de REAPER (sa LED DISPLAY, REAPER devant), noté ou mis à jour (étape 5 :
    il passe du REAPER LV1 de Total Control à modules\\vsc-reaper). True s'il a changé."""
    exe = os.path.join(reaper_dir, "reaper.exe")
    chemin = os.path.join(xt_dir, "suite.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not os.path.exists(exe) or os.path.normcase(data.get("reaper") or "") == os.path.normcase(exe):
        return False
    data["reaper"] = exe
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return True


def reaper_ouvert(reaper_dir):
    """REAPER de ce dossier ouvert ? Un reaper.exe lancé en administrateur (par le hub) n'a pas de chemin lisible
    d'ici : compté comme ouvert (prudence : il réécrirait reaper-kb.ini en quittant)."""
    exe = os.path.join(reaper_dir, "reaper.exe").replace("'", "''")
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "@(Get-Process reaper -ErrorAction SilentlyContinue | Where-Object { -not $_.Path -or "
                        "$_.Path -eq '%s' }).Count" % exe], capture_output=True, text=True, creationflags=NO_WINDOW)
    return r.stdout.strip() not in ("", "0")


def reaper_a_faire(cible, reaper_ancien=REAPER_LV1):
    """Ce que l'installeur fera pour VSC – REAPER : "garder" (déjà là), "copier" (REAPER LV1 de Total Control) ou
    "telecharger"."""
    if os.path.exists(os.path.join(cible, "modules", "vsc-reaper", "reaper.exe")):
        return "garder"
    if os.path.exists(os.path.join(reaper_ancien, "reaper.exe")):
        return "copier"
    return "telecharger"


def installer_reaper(cible, journal, reaper_ancien=REAPER_LV1, setup=None, habituel=REAPER_HABITUEL, projets=None):
    """VSC – REAPER dans modules\\vsc-reaper, branché sur les scripts LV1 de X-Touch – LV1 (déjà copiés)."""
    rdir = os.path.join(cible, "modules", "vsc-reaper")
    xt = os.path.join(cible, "modules", "xtouch-lv1")
    scripts = os.path.join(xt, "reaper")
    quoi = reaper_a_faire(cible, reaper_ancien)
    if quoi == "copier":
        vr.copier_ancien(reaper_ancien, rdir, journal)
    elif quoi == "telecharger":
        vr.installer_binaires(rdir, journal, setup)
        vr.regler(rdir, scripts, habituel, journal, icone=os.path.join(xt, "assets", vr.ICONE), projets=projets)
    if a_rebrancher(rdir, scripts):
        rebrancher_reaper(rdir, scripts, journal)
    if suite_json(xt, rdir):
        journal("X-Touch – LV1: VSC – REAPER path noted (suite.json)")
    return quoi


# -- copie, raccourcis, Windows ---------------------------------------------------------------------------------
def contenu():
    """Dossier embarqué (PyInstaller --add-data) : le SuperHub prêt à copier."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "SuperHub")


def hub_tourne():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.restype = ctypes.c_void_p
    h = k32.OpenMutexW(0x00100000, False, "Local\\SuperHub_LiveShow")
    if h:
        k32.CloseHandle(ctypes.c_void_p(h))
        return True
    return ctypes.get_last_error() == 5                    # accès refusé : il tourne (en admin)


def noms_exes(src):
    """Noms (sans .exe) des programmes de SuperHub : SuperHub, XTouch-LV1, Switch…"""
    noms = set()
    for _r, _d, fichiers in os.walk(src):
        noms.update(os.path.splitext(f)[0] for f in fichiers if f.lower().endswith(".exe"))
    return noms


def exes_occupes(cible, noms=()):
    """Exes du dossier installé encore lancés (modules lancés par le hub ou à la main). Un module lancé en
    administrateur par le hub n'a pas de chemin lisible d'ici : reconnu par son nom (0.1.6 : XTouch-LV1 resté ouvert
    après « Quit » du hub, copie arrêtée net sur ses fichiers verrouillés, le 2026-12-08)."""
    liste = ",".join("'%s'" % n.replace("'", "''") for n in sorted(noms)) or "''"
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-Process | Where-Object { $_.Path -like '%s\\*' -or (-not $_.Path -and @(%s) -contains "
                        "$_.Name) } | ForEach-Object { $_.Name }" % (cible.replace("'", "''"), liste)],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    return sorted(set(r.stdout.split()))


def copier(src, dst, journal, dossiers=None):
    """Copie fichier par fichier, en remplaçant le programme, sans rien effacer (réglages et journaux gardés).
    ``dossiers`` : modules à copier (les autres, ceux des apps pas choisies, sont sautés) ; None = tous."""
    n = 0
    for racine, dirs, fichiers in os.walk(src):
        rel = os.path.relpath(racine, src)
        if dossiers is not None and rel == "modules":
            dirs[:] = [d for d in dirs if d in dossiers]
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in fichiers:
            cible = os.path.join(dst, rel, f)
            try:
                shutil.copy2(os.path.join(racine, f), cible)
            except OSError as e:                     # fichier gardé ouvert : le dire (2026-12-09 : LV1 et QLC+ ouverts
                # par SuperHub 0.1.7 gardaient SuperHub\_internal\VCRUNTIME140.dll)
                raise OSError(e.errno, "%s\n%s\nA program still uses it: close the LV1, QLC+ and the other "
                                       "programs SuperHub opened" % (e.strerror or e, cible)) from e
            n += 1
    journal("%d files copied." % n)


def raccourci(chemin_lnk, cible, dossier, description):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');$s.TargetPath='%s';$s.WorkingDirectory='%s';"
          "$s.Description='%s';$s.Save()" % tuple(x.replace("'", "''") for x in (chemin_lnk, cible, dossier, description)))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=NO_WINDOW)


def rafraichir_icones(journal=print):
    """Explorer garde en cache l'icône d'un exe d'après son chemin : après une mise à jour, bureau, menu Démarrer et
    barre des tâches montraient encore l'icône d'avant la 0.1.9 (carré sombre et pastille, vu le 2026-12-10)."""
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)      # SHCNE_ASSOCCHANGED
    except Exception:  # noqa: BLE001
        pass
    exe = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "ie4uinit.exe")
    if os.path.exists(exe):
        try:
            subprocess.run([exe, "-show"], capture_output=True, creationflags=NO_WINDOW, timeout=30)
            journal("Windows icon cache refreshed.")
        except (OSError, subprocess.SubprocessError) as e:
            journal("Windows icon cache not refreshed: %s" % e)


def dossiers_raccourcis():
    menu = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")
    bureau = os.path.join(os.environ["USERPROFILE"], "Desktop")
    return menu, bureau


def inscrire_desinstallation(cible):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLE_DESINSTALL) as k:
        for nom, val in (("DisplayName", APP), ("DisplayVersion", VERSION), ("Publisher", "Joseph Savigny"),
                         ("InstallLocation", cible), ("DisplayIcon", os.path.join(cible, "SuperHub.exe")),
                         ("UninstallString", '"%s" --desinstaller' % os.path.join(cible, DESINSTALLEUR))):
            winreg.SetValueEx(k, nom, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


# -- installation -----------------------------------------------------------------------------------------------
def verifier(cible, apps, retirer_anciens, src, reaper_ancien=REAPER_LV1):
    """Message d'erreur si quelque chose empêche l'installation (programmes ouverts), sinon None."""
    if hub_tourne():
        return "SuperHub is running: quit it first (icon near the clock → Quit SuperHub)."
    occ = exes_occupes(cible, (noms_exes(src) | ANCIENS_EXES) - {"SuperHub"}) if os.path.isdir(cible) else []
    if occ:
        return "These programs from SuperHub are still running: %s.\nStop them in SuperHub, quit it, " \
               "then install again (or end them in the Task Manager)." % ", ".join(occ)
    a_voir = []                                            # REAPER dont l'installeur touche les fichiers
    if "reaper" in apps or "xtouch-lv1" in apps:
        a_voir.append(os.path.join(cible, "modules", "vsc-reaper"))
    if "reaper" in apps and reaper_a_faire(cible, reaper_ancien) == "copier":
        a_voir.append(reaper_ancien)
    for d in a_voir:
        if os.path.exists(os.path.join(d, "reaper.exe")) and reaper_ouvert(d):
            return ("REAPER is open: close it (or Stop all in SuperHub), then install again.\n"
                    "Setup connects VSC – REAPER to X-Touch – LV1 (track names and scenes sync).")
    if retirer_anciens:
        occ = [n for d in anciens.dossiers_a_verifier() for n in exes_occupes(d, noms_exes(d))]
        if occ:
            return "These programs from the old installs are still running: %s.\nQuit them, then install " \
                   "again (or untick « Remove the old installs »)." % ", ".join(sorted(set(occ)))
    return None


def installer(cible=CIBLE, apps=None, bureau=True, copier_xtouch=True, copier_sb=True, retirer_anciens=False,
              journal=print, systeme=True, reaper_ancien=REAPER_LV1, reaper_setup=None, projets=None):
    """Renvoie None si tout va bien, sinon le message d'erreur. ``apps`` : ids choisis (None = toutes).
    ``systeme`` = raccourcis, inscription dans Windows, pare-feu (faux pour un essai dans un autre dossier)."""
    src = contenu()
    if not os.path.isdir(src):
        return "Setup content missing (%s)." % src
    apps = completer(IDS if apps is None else apps)
    err = verifier(cible, apps, retirer_anciens, src, reaper_ancien)
    if err:
        return err
    premiere = not os.path.exists(os.path.join(cible, "SuperHub.exe"))
    journal("Installing in %s…" % cible)
    copier(src, cible, journal, dossiers_de(apps))
    xt = os.path.join(cible, "modules", "xtouch-lv1")
    if "xtouch-lv1" in apps and copier_xtouch and os.path.isdir(XTOUCH_TC):
        for f in XTOUCH_PERSO:
            a, b = os.path.join(XTOUCH_TC, f), os.path.join(xt, f)
            if os.path.exists(a) and not os.path.exists(b):
                shutil.copy2(a, b)
                journal("X-Touch – LV1 setting copied: %s" % f)
    if "switch" in dossiers_de(apps):
        sb = os.path.join(cible, "modules", "switch", "switch.json")
        ancien_sb = os.path.join(cible, "modules", "superbridge", "superbridge.json")      # SuperHub d'avant 0.2.0
        os.makedirs(os.path.dirname(sb), exist_ok=True)
        if not os.path.exists(sb) and os.path.exists(ancien_sb):
            shutil.copy2(ancien_sb, sb)
            journal("Super bridge settings copied for Switch (modules\\switch\\switch.json).")
        if copier_sb and os.path.exists(SB_PERSO) and not os.path.exists(sb):
            shutil.copy2(SB_PERSO, sb)
            journal("Super bridge settings copied for Switch.")
    avertissements = []
    if "reaper" in apps:
        try:
            installer_reaper(cible, journal, reaper_ancien, reaper_setup, projets=projets)
        except (OSError, RuntimeError, ValueError) as e:       # téléchargement impossible… : le reste est installé
            avertissements.append("VSC – REAPER not installed: %s" % e)
    elif "xtouch-lv1" in apps:                             # REAPER déjà là mais pas mis à jour : branché quand même
        rdir = os.path.join(cible, "modules", "vsc-reaper")
        if a_rebrancher(rdir, os.path.join(xt, "reaper")):
            rebrancher_reaper(rdir, os.path.join(xt, "reaper"), journal)
    if retirer_anciens:
        if anciens.total_control():
            anciens.retirer_total_control(journal)
        if anciens.pxr_seul():
            anciens.retirer_pxr(journal)
    anciens.nettoyer_vieux_modules(cible, journal)
    if getattr(sys, "frozen", False):
        shutil.copy2(sys.executable, os.path.join(cible, DESINSTALLEUR))
    if systeme:
        if "gainrecall" in apps:
            win.pare_feu_touchosc(journal)
        menu, desk = dossiers_raccourcis()
        exe = os.path.join(cible, "SuperHub.exe")
        for d in (menu, desk):                             # raccourcis d'avant la 0.2.0 (posés par cet installeur)
            for vieux in ANCIENS_RACCOURCIS:
                try:
                    os.remove(os.path.join(d, vieux))
                except OSError:
                    pass
        raccourci(os.path.join(menu, RACCOURCI), exe, cible, APP)
        if bureau:
            raccourci(os.path.join(desk, RACCOURCI), exe, cible, APP)
        tosc = os.path.join(cible, "modules", "gain-recall", "TouchOSC")
        if os.path.isdir(tosc):
            raccourci(os.path.join(menu, TOUCHOSC), tosc, tosc, "TouchOSC template for the X32 Gain Recall tablet")
        inscrire_desinstallation(cible)
        rafraichir_icones(journal)
    journal("Done%s." % (" (first install)" if premiere else " (update)"))
    if avertissements:
        return "SuperHub is installed, except:\n" + "\n".join(avertissements)
    return None


def desinstaller(cible=None, journal=print):
    import winreg
    cible = cible or os.path.dirname(sys.executable)
    if hub_tourne():
        return "SuperHub is running: quit it first."
    occ = exes_occupes(cible, noms_exes(os.path.join(cible, "modules")) - {"reaper"})
    rdir = os.path.join(cible, "modules", "vsc-reaper")
    if os.path.exists(os.path.join(rdir, "reaper.exe")) and reaper_ouvert(rdir):
        occ.append("VSC – REAPER")
    if occ:
        return "Still running: %s. Stop them and quit SuperHub first." % ", ".join(occ)
    gr = os.path.join(cible, "modules", "gain-recall")
    if os.path.isdir(gr):
        win.gainrecall_sans_demarrage(gr, journal)
        win.pare_feu_touchosc(journal, retirer=True)
    menu, desk = dossiers_raccourcis()
    for d in (menu, desk):
        for nom in (RACCOURCI, TOUCHOSC) + ANCIENS_RACCOURCIS:
            try:
                os.remove(os.path.join(d, nom))
            except OSError:
                pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CLE_DESINSTALL)
    except OSError:
        pass
    # le désinstalleur est dans le dossier : effacement par cmd une fois ce programme fermé
    subprocess.Popen('cmd /c ping -n 3 127.0.0.1 >nul & rmdir /s /q "%s"' % cible, creationflags=NO_WINDOW,
                     close_fds=True)
    journal("SuperHub removed (settings in %APPDATA% and REAPER projects in Documents are kept).")
    return None


# -- fenêtre ----------------------------------------------------------------------------------------------------
def texte_reaper(quoi):
    return {"garder": "already installed, kept as is",
            "copier": "copy of your REAPER LV1 from Total Control",
            "telecharger": "REAPER %s downloaded from reaper.fm" % vr.REAPER_VERSION}[quoi]


LICENCE_REAPER = ("REAPER is downloaded from reaper.fm and installed silently.\n\nREAPER is commercial software by "
                  "Cockos: you may evaluate it for 60 days, then you need a REAPER license (reaper.fm). Its license "
                  "(EULA.txt) will be in the VSC – REAPER folder.\n\nDo you accept the REAPER license terms?")


def fenetre(mode):
    import tkinter as tk
    from tkinter import messagebox, ttk
    root = tk.Tk()
    root.title("%s %s — %s" % (APP, VERSION, "Setup" if mode == "installer" else "Uninstall"))
    root.resizable(False, False)
    f = ttk.Frame(root, padding=16)
    f.grid()
    ttk.Label(f, text=APP, font=("Segoe UI", 14, "bold")).grid(sticky="w")
    if mode == "desinstaller":
        ttk.Label(f, text="Remove SuperHub and its apps from\n%s ?\nVSC – REAPER is removed too (with its "
                          "license);\nsettings in AppData and REAPER projects in Documents are kept."
                  % os.path.dirname(sys.executable)).grid(sticky="w", pady=8)
        if messagebox.askyesno("Uninstall", "Remove %s?" % APP, parent=root):
            err = desinstaller()
            (messagebox.showerror if err else messagebox.showinfo)("Uninstall", err or "SuperHub removed.",
                                                                   parent=root)
        root.destroy()
        return
    ttk.Label(f, text="Installs SuperHub and the apps you choose in:\n%s" % CIBLE).grid(sticky="w", pady=(6, 8))
    choix = set(choix_par_defaut(CIBLE))
    quoi_reaper = reaper_a_faire(CIBLE)
    cadre = ttk.LabelFrame(f, text="Apps", padding=8)
    cadre.grid(sticky="we")
    v_apps = {}
    for aid, nom, version, _d, _exe in APPS:
        v_apps[aid] = tk.BooleanVar(value=aid in choix)
        detail = texte_reaper(quoi_reaper) if aid == "reaper" else version
        if aid in ("xtouch-lv1", "xtouch-qlcplus"):
            detail += ", with Switch"
        ttk.Checkbutton(cadre, text="%s  (%s)" % (nom, detail), variable=v_apps[aid]).grid(sticky="w")

    def lier(*_a):                                         # VSC – REAPER a besoin de X-Touch – LV1
        if v_apps["reaper"].get() and not v_apps["xtouch-lv1"].get():
            v_apps["xtouch-lv1"].set(True)

    def delier(*_a):
        if not v_apps["xtouch-lv1"].get() and v_apps["reaper"].get():
            v_apps["reaper"].set(False)
    v_apps["reaper"].trace_add("write", lier)
    v_apps["xtouch-lv1"].trace_add("write", delier)
    ttk.Label(cadre, text="VSC – REAPER needs X-Touch – LV1 (its LV1 scripts). An unticked app already\n"
                          "installed is left as it is.", foreground="#555").grid(sticky="w", pady=(4, 0))
    opts = ttk.Frame(f)
    opts.grid(sticky="w", pady=(8, 0))
    v_bureau = tk.BooleanVar(value=True)
    v_xt = tk.BooleanVar(value=os.path.isdir(XTOUCH_TC))
    v_sb = tk.BooleanVar(value=os.path.exists(SB_PERSO))
    vieux = [n for n, ok in (("Total Control for LV1", anciens.total_control()),
                             ("Push X-Touch Resolume", anciens.pxr_seul())) if ok]
    v_vieux = tk.BooleanVar(value=bool(vieux))
    ttk.Checkbutton(opts, text="Desktop shortcut", variable=v_bureau).grid(sticky="w")
    ttk.Checkbutton(opts, text="Copy my X-Touch – LV1 settings (fader calibration, screen…) from Total Control",
                    variable=v_xt, state="normal" if os.path.isdir(XTOUCH_TC) else "disabled").grid(sticky="w")
    ttk.Checkbutton(opts, text="Copy my X-Touch settings for Switch (C:\\superbridge\\superbridge.json)",
                    variable=v_sb, state="normal" if os.path.exists(SB_PERSO) else "disabled").grid(sticky="w")
    if vieux:
        ttk.Checkbutton(opts, text="Remove the old installs SuperHub replaces: %s\n(after copying their settings; "
                                   "settings, Gain Recall scenes and the REAPER LV1 folder are kept)"
                        % ", ".join(vieux), variable=v_vieux).grid(sticky="w")
    etat = ttk.Label(f, text="", foreground="#555", wraplength=560, justify="left")
    etat.grid(sticky="w", pady=(10, 0))
    b = ttk.Frame(f)
    b.grid(sticky="e", pady=(12, 0))

    def go():
        apps = completer([a for a in IDS if v_apps[a].get()])
        if "reaper" in apps and quoi_reaper == "telecharger" and \
                not messagebox.askyesno("REAPER license", LICENCE_REAPER, parent=root):
            return
        bouton.config(state="disabled")

        def travail():
            try:
                err = installer(apps=apps, bureau=v_bureau.get(), copier_xtouch=v_xt.get(), copier_sb=v_sb.get(),
                                retirer_anciens=bool(vieux) and v_vieux.get(),
                                journal=lambda t: root.after(0, etat.config, {"text": t}))
            except Exception as e:                        # noqa: BLE001 — jamais un bouton qui « ne fait rien »
                err = ("Setup stopped: %s\nQuit SuperHub and its apps (Task Manager if needed), "
                       "then install again." % e)
            root.after(0, fin, err)
        threading.Thread(target=travail, daemon=True).start()

    def fin(err):
        if err:
            messagebox.showerror("Setup", err, parent=root)
            bouton.config(state="normal")
            return
        if messagebox.askyesno("Setup", "SuperHub is installed.\nStart it now?", parent=root):
            os.startfile(os.path.join(CIBLE, "SuperHub.exe"))
        root.destroy()

    ttk.Button(b, text="Cancel", command=root.destroy).grid(row=0, column=0, padx=4)
    bouton = ttk.Button(b, text="Install", command=go)
    bouton.grid(row=0, column=1)
    root.mainloop()


def main():
    if "--desinstaller" in sys.argv:
        if "--silencieux" in sys.argv:
            err = desinstaller()
            print(err or "ok")
            return 1 if err else 0
        fenetre("desinstaller")
        return 0
    if "--silencieux" in sys.argv:
        cible = sys.argv[sys.argv.index("--dossier") + 1] if "--dossier" in sys.argv else CIBLE
        apps = sys.argv[sys.argv.index("--apps") + 1].split(",") if "--apps" in sys.argv else \
            [a for a in choix_par_defaut(cible) if a != "reaper" or reaper_a_faire(cible) != "telecharger"]
        err = installer(cible=cible, apps=apps, bureau=False, copier_xtouch=False, copier_sb=False,
                        systeme="--dossier" not in sys.argv)          # essai dans un autre dossier : rien dans Windows
        print(err or "ok")
        return 1 if err else 0
    fenetre("installer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
