"""Installeur de SuperHub for LV1/QLC+/ARENA : UN exe qui installe le hub et ses modules (compilé par build.py).

- Dossier : %LOCALAPPDATA%\\Programs\\SuperHub (sans droits administrateur pour installer ; SuperHub, lui, demande
  l'admin à chaque lancement : X-Touch – LV1 et Gain Recall en ont besoin).
- Contenu : SuperHub.exe + modules\\{gain-recall, xtouch-lv1, xtouch-qlcplus, switch, push-arena}. VSC – REAPER (dossier
  « REAPER LV1 ») n'est pas inclus : le hub lance celui de Total Control for LV1 s'il est installé.
- Étape 4 (2026-12-10, 0.2.0) : modules renommés (superbridge -> switch, pxr -> push-arena). Mise à jour : réglages de
  l'ancien modules\\superbridge COPIÉS en modules\\switch\\switch.json ; anciens dossiers laissés tels quels (plus
  lancés) ; ancien raccourci « SuperHub for Live Show » remplacé par « SuperHub for LV1-QLC+-ARENA » (« / » interdit
  dans un nom de fichier ; le nom complet est celui de la fenêtre et de Paramètres › Applications).
- Réglages personnels : jamais écrasés. À la 1re installation, COPIE (les originaux ne bougent pas) des réglages de
  XTouch-LV1 installé par Total Control (calibration des faders, écran, choix de la LV1…) et de
  C:\\superbridge\\superbridge.json (copié en modules\\switch\\switch.json), si on le veut (X-Touch – QLC+ y reprend
  l'adresse de QLC+ à son 1er lancement).
- REAPER LV1 (0.1.5, panne du 2026-12-02 : pistes et scènes plus synchronisées) : XTouch-LV1 échange ses fichiers avec
  les scripts LV1 de REAPER dans le dossier ``reaper`` À CÔTÉ DE SON EXE. REAPER LV1 a été branché par Total Control
  sur ``Programs\\XTouch-LV1\\reaper`` ; le XTouch-LV1 de SuperHub écrit dans ``modules\\xtouch-lv1\\reaper``. L'installeur
  rebranche donc REAPER LV1 sur les scripts de SuperHub (chemins des lignes « Custom: lv1_*.lua » de reaper-kb.ini,
  mêmes identifiants de commande : boutons et raccourcis gardés ; ``dofile`` du bloc XTouch-LV1 de
  Scripts\\__startup.lua), REAPER fermé, avec une sauvegarde ``.avant-superhub`` ; il pose aussi ``suite.json`` (chemin
  de REAPER LV1) à côté de XTouch-LV1. La désinstallation rebranche sur Total Control s'il est encore là.
- Raccourcis : menu Démarrer + bureau. Désinstallation : Paramètres Windows › Applications.

    SuperHub_Setup_<version>.exe               fenêtre d'installation
    SuperHub_Setup_<version>.exe --silencieux  sans fenêtre (essais)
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

APP = "SuperHub for LV1/QLC+/ARENA"
RACCOURCI = "SuperHub for LV1-QLC+-ARENA.lnk"     # « / » interdit dans un nom de fichier
ANCIENS_RACCOURCIS = ("SuperHub for Live Show.lnk",)
ANCIENS_EXES = {"SuperBridge", "PushXTouchResolume"}    # modules d'avant la 0.2.0 (dossiers laissés)
VERSION = "0.2.0"
CLE_DESINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SuperHubLiveShow"
CIBLE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", "SuperHub")
DESINSTALLEUR = "Uninstall SuperHub.exe"
NO_WINDOW = 0x08000000
XTOUCH_TC = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "XTouch-LV1")
XTOUCH_PERSO = ["xtouch_courbe_fader.json", "xtouch_ecran.json", "xtouch_lv1_choix.json", "xtouch_couleurs.json",
                "xtouch_rtpmidi.json"]
SB_PERSO = r"C:\superbridge\superbridge.json"
REAPER_LV1 = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "REAPER LV1")
LIGNE_SCR = re.compile(r'^(SCR \d+ \d+ RS[0-9a-fA-F]+ "Custom: (lv1_[a-z_]+\.lua)") (.+)$')
DEBUT_BLOC, FIN_BLOC = "-- XTouch-LV1 begin (installer, do not edit)", "-- XTouch-LV1 end"   # bloc de XTouch-LV1
SAUVEGARDE = ".avant-superhub"


# -- REAPER LV1 : scripts LV1 rebranchés sur le XTouch-LV1 installé (voir l'en-tête) -------------------------------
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
    """Dossiers où REAPER LV1 va chercher les scripts LV1 (lignes « Custom: lv1_*.lua » de reaper-kb.ini)."""
    kb = os.path.join(reaper_dir, "reaper-kb.ini")
    if not os.path.exists(kb):
        return set()
    return {os.path.normcase(os.path.dirname(_chemin_scr(m.group(3))))
            for m in (LIGNE_SCR.match(l) for l in _lire(kb)) if m}


def a_rebrancher(reaper_dir, scripts_dir):
    """True si REAPER LV1 a des scripts LV1 qui ne sont pas dans ``scripts_dir``."""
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
        journal("REAPER LV1 : scripts LV1 rebranchés sur %s" % scripts_dir)
    return n


def suite_json(xt_dir, reaper_dir):
    """suite.json de XTouch-LV1 (chemin de REAPER LV1 : sa LED DISPLAY, REAPER devant), s'il n'y est pas déjà."""
    exe = os.path.join(reaper_dir, "reaper.exe")
    chemin = os.path.join(xt_dir, "suite.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not os.path.exists(exe) or data.get("reaper"):
        return False
    data["reaper"] = exe
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return True


def reaper_ouvert(reaper_dir):
    """REAPER LV1 ouvert ? Un reaper.exe lancé en administrateur (par le hub) n'a pas de chemin lisible d'ici : compté
    comme ouvert (prudence : il réécrirait reaper-kb.ini en quittant)."""
    exe = os.path.join(reaper_dir, "reaper.exe").replace("'", "''")
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "@(Get-Process reaper -ErrorAction SilentlyContinue | Where-Object { -not $_.Path -or "
                        "$_.Path -eq '%s' }).Count" % exe], capture_output=True, text=True, creationflags=NO_WINDOW)
    return r.stdout.strip() not in ("", "0")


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


def copier(src, dst, journal):
    """Copie fichier par fichier, en remplaçant le programme, sans rien effacer (réglages et journaux gardés)."""
    n = 0
    for racine, _dirs, fichiers in os.walk(src):
        rel = os.path.relpath(racine, src)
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
    journal("%d fichiers copiés." % n)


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
            journal("Cache des icônes de Windows rafraîchi.")
        except (OSError, subprocess.SubprocessError) as e:
            journal("Cache des icônes pas rafraîchi : %s" % e)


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


def installer(cible=CIBLE, bureau=True, copier_xtouch=True, copier_sb=True, journal=print, systeme=True):
    """Renvoie None si tout va bien, sinon le message d'erreur. ``systeme`` = raccourcis et inscription dans
    Windows (faux pour un essai dans un autre dossier)."""
    if hub_tourne():
        return "SuperHub is running: quit it first (icon near the clock → Quit SuperHub)."
    src = contenu()
    if not os.path.isdir(src):
        return "Setup content missing (%s)." % src
    occ = exes_occupes(cible, (noms_exes(src) | ANCIENS_EXES) - {"SuperHub"}) if os.path.isdir(cible) else []
    if occ:
        return "These programs from SuperHub are still running: %s.\nStop them in SuperHub, quit it, " \
               "then install again (or end them in the Task Manager)." % ", ".join(occ)
    xt = os.path.join(cible, "modules", "xtouch-lv1")
    lien = systeme and a_rebrancher(REAPER_LV1, os.path.join(xt, "reaper"))
    if lien and reaper_ouvert(REAPER_LV1):
        return ("VSC – REAPER is open: close it (or Stop all in SuperHub), then install again.\n"
                "Setup connects VSC – REAPER to SuperHub's X-Touch – LV1 (track names and scenes sync).")
    premiere = not os.path.exists(os.path.join(cible, "SuperHub.exe"))
    journal("Installation dans %s…" % cible)
    copier(src, cible, journal)
    if lien:
        rebrancher_reaper(REAPER_LV1, os.path.join(xt, "reaper"), journal)
    if systeme and suite_json(xt, REAPER_LV1):
        journal("XTouch-LV1 : chemin de REAPER LV1 noté (suite.json).")
    if copier_xtouch and os.path.isdir(XTOUCH_TC):
        for f in XTOUCH_PERSO:
            a, b = os.path.join(XTOUCH_TC, f), os.path.join(xt, f)
            if os.path.exists(a) and not os.path.exists(b):
                shutil.copy2(a, b)
                journal("Réglage XTouch-LV1 copié : %s" % f)
    sb = os.path.join(cible, "modules", "switch", "switch.json")
    ancien_sb = os.path.join(cible, "modules", "superbridge", "superbridge.json")      # SuperHub d'avant la 0.2.0
    os.makedirs(os.path.dirname(sb), exist_ok=True)
    if not os.path.exists(sb) and os.path.exists(ancien_sb):
        shutil.copy2(ancien_sb, sb)
        journal("Réglages du super bridge copiés pour Switch (modules\\switch\\switch.json).")
    if copier_sb and os.path.exists(SB_PERSO) and not os.path.exists(sb):
        shutil.copy2(SB_PERSO, sb)
        journal("Réglages du super bridge copiés pour Switch.")
    if getattr(sys, "frozen", False):
        shutil.copy2(sys.executable, os.path.join(cible, DESINSTALLEUR))
    if systeme:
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
        inscrire_desinstallation(cible)
        rafraichir_icones(journal)
    journal("Terminé%s." % (" (première installation)" if premiere else " (mise à jour)"))
    return None


def desinstaller(cible=None, journal=print):
    import winreg
    cible = cible or os.path.dirname(sys.executable)
    if hub_tourne():
        return "SuperHub is running: quit it first."
    occ = exes_occupes(cible, noms_exes(os.path.join(cible, "modules")))
    if occ:
        return "Still running: %s. Stop them and quit SuperHub first." % ", ".join(occ)
    tc = os.path.join(XTOUCH_TC, "reaper")                # REAPER LV1 rendu à XTouch-LV1 de Total Control
    if os.path.isdir(tc) and a_rebrancher(REAPER_LV1, tc):
        if reaper_ouvert(REAPER_LV1):
            return "VSC – REAPER is open: close it first (it is connected to SuperHub's X-Touch – LV1)."
        rebrancher_reaper(REAPER_LV1, tc, journal)
    menu, desk = dossiers_raccourcis()
    for d in (menu, desk):
        for nom in (RACCOURCI,) + ANCIENS_RACCOURCIS:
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
    journal("SuperHub removed (module settings in %APPDATA% are kept).")
    return None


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
        ttk.Label(f, text="Remove SuperHub and its modules from\n%s ?\nModule settings (in AppData) are kept."
                  % os.path.dirname(sys.executable)).grid(sticky="w", pady=8)
        if messagebox.askyesno("Uninstall", "Remove %s?" % APP, parent=root):
            err = desinstaller()
            (messagebox.showerror if err else messagebox.showinfo)("Uninstall", err or "SuperHub removed.",
                                                                   parent=root)
        root.destroy()
        return
    ttk.Label(f, text="Installs SuperHub and its apps (X32 Gain Recall 3.3.0-a6, X-Touch – LV1 0.9.4,\n"
                      "X-Touch – QLC+ 0.1.0, Switch 0.6.0, Push – Arena 0.2.3) in:\n%s\n\n"
                      "VSC – REAPER (if installed) is connected to SuperHub's X-Touch – LV1\n"
                      "(track names and scenes sync); close VSC – REAPER before installing." % CIBLE
              ).grid(sticky="w", pady=(6, 8))
    v_bureau = tk.BooleanVar(value=True)
    v_xt = tk.BooleanVar(value=os.path.isdir(XTOUCH_TC))
    v_sb = tk.BooleanVar(value=os.path.exists(SB_PERSO))
    ttk.Checkbutton(f, text="Desktop shortcut", variable=v_bureau).grid(sticky="w")
    ttk.Checkbutton(f, text="Copy my X-Touch – LV1 settings (fader calibration, screen…) from Total Control",
                    variable=v_xt, state="normal" if os.path.isdir(XTOUCH_TC) else "disabled").grid(sticky="w")
    ttk.Checkbutton(f, text="Copy my X-Touch settings for Switch (C:\\superbridge\\superbridge.json)", variable=v_sb,
                    state="normal" if os.path.exists(SB_PERSO) else "disabled").grid(sticky="w")
    etat = ttk.Label(f, text="", foreground="#555")
    etat.grid(sticky="w", pady=(10, 0))
    b = ttk.Frame(f)
    b.grid(sticky="e", pady=(12, 0))

    def go():
        bouton.config(state="disabled")

        def travail():
            try:
                err = installer(bureau=v_bureau.get(), copier_xtouch=v_xt.get(), copier_sb=v_sb.get(),
                                journal=lambda t: root.after(0, etat.config, {"text": t}))
            except Exception as e:                        # noqa: BLE001 — jamais un bouton qui « ne fait rien »
                err = ("Setup stopped: %s\nQuit SuperHub and its modules (Task Manager if needed), "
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
        err = installer(cible=cible, bureau=False, copier_xtouch=False, copier_sb=False,
                        systeme="--dossier" not in sys.argv)          # essai dans un autre dossier : rien dans Windows
        print(err or "ok")
        return 1 if err else 0
    fenetre("installer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
