"""Installeur de SuperHub for Live Show : UN exe qui installe le hub et ses modules (compilé par build.py).

- Dossier : %LOCALAPPDATA%\\Programs\\SuperHub (sans droits administrateur pour installer ; SuperHub, lui, demande
  l'admin à chaque lancement : XTouch-LV1 et Gain Recall en ont besoin).
- Contenu : SuperHub.exe + modules\\{gain-recall, xtouch-lv1, superbridge, pxr}. REAPER LV1 n'est pas inclus : le hub
  lance celui de Total Control for LV1 s'il est installé.
- Réglages personnels : jamais écrasés. À la 1re installation, COPIE (les originaux ne bougent pas) des réglages de
  XTouch-LV1 installé par Total Control (calibration des faders, écran, choix de la LV1…) et de
  C:\\superbridge\\superbridge.json, si on le veut.
- Raccourcis : menu Démarrer + bureau. Désinstallation : Paramètres Windows › Applications.

    SuperHub_Setup_<version>.exe               fenêtre d'installation
    SuperHub_Setup_<version>.exe --silencieux  sans fenêtre (essais)
    « Uninstall SuperHub.exe » --desinstaller  (copie de l'installeur dans le dossier installé)
"""
import ctypes
import os
import shutil
import subprocess
import sys
import threading

APP = "SuperHub for Live Show"
VERSION = "0.1.0"
CLE_DESINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SuperHubLiveShow"
CIBLE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", "SuperHub")
DESINSTALLEUR = "Uninstall SuperHub.exe"
NO_WINDOW = 0x08000000
XTOUCH_TC = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "XTouch-LV1")
XTOUCH_PERSO = ["xtouch_courbe_fader.json", "xtouch_ecran.json", "xtouch_lv1_choix.json", "xtouch_couleurs.json",
                "xtouch_rtpmidi.json"]
SB_PERSO = r"C:\superbridge\superbridge.json"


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


def exes_occupes(cible):
    """Exes du dossier installé encore lancés (modules lancés par le hub ou à la main)."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-Process | Where-Object { $_.Path -like '%s\\*' } | ForEach-Object { $_.Name }"
                        % cible.replace("'", "''")], capture_output=True, text=True, creationflags=NO_WINDOW)
    return sorted(set(r.stdout.split()))


def copier(src, dst, journal):
    """Copie fichier par fichier, en remplaçant le programme, sans rien effacer (réglages et journaux gardés)."""
    n = 0
    for racine, _dirs, fichiers in os.walk(src):
        rel = os.path.relpath(racine, src)
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in fichiers:
            shutil.copy2(os.path.join(racine, f), os.path.join(dst, rel, f))
            n += 1
    journal("%d fichiers copiés." % n)


def raccourci(chemin_lnk, cible, dossier, description):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');$s.TargetPath='%s';$s.WorkingDirectory='%s';"
          "$s.Description='%s';$s.Save()" % tuple(x.replace("'", "''") for x in (chemin_lnk, cible, dossier, description)))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=NO_WINDOW)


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
    occ = exes_occupes(cible) if os.path.isdir(cible) else []
    if occ:
        return "These programs from SuperHub are still running: %s.\nStop them in SuperHub, quit it, " \
               "then install again." % ", ".join(occ)
    src = contenu()
    if not os.path.isdir(src):
        return "Setup content missing (%s)." % src
    premiere = not os.path.exists(os.path.join(cible, "SuperHub.exe"))
    journal("Installation dans %s…" % cible)
    copier(src, cible, journal)
    xt = os.path.join(cible, "modules", "xtouch-lv1")
    if copier_xtouch and os.path.isdir(XTOUCH_TC):
        for f in XTOUCH_PERSO:
            a, b = os.path.join(XTOUCH_TC, f), os.path.join(xt, f)
            if os.path.exists(a) and not os.path.exists(b):
                shutil.copy2(a, b)
                journal("Réglage XTouch-LV1 copié : %s" % f)
    sb = os.path.join(cible, "modules", "superbridge", "superbridge.json")
    if copier_sb and os.path.exists(SB_PERSO) and not os.path.exists(sb):
        shutil.copy2(SB_PERSO, sb)
        journal("Réglages du super bridge copiés.")
    if getattr(sys, "frozen", False):
        shutil.copy2(sys.executable, os.path.join(cible, DESINSTALLEUR))
    if systeme:
        menu, desk = dossiers_raccourcis()
        exe = os.path.join(cible, "SuperHub.exe")
        raccourci(os.path.join(menu, "SuperHub for Live Show.lnk"), exe, cible, APP)
        if bureau:
            raccourci(os.path.join(desk, "SuperHub for Live Show.lnk"), exe, cible, APP)
        inscrire_desinstallation(cible)
    journal("Terminé%s." % (" (première installation)" if premiere else " (mise à jour)"))
    return None


def desinstaller(cible=None, journal=print):
    import winreg
    cible = cible or os.path.dirname(sys.executable)
    if hub_tourne():
        return "SuperHub is running: quit it first."
    occ = exes_occupes(cible)
    if occ:
        return "Still running: %s. Stop them and quit SuperHub first." % ", ".join(occ)
    menu, desk = dossiers_raccourcis()
    for d in (menu, desk):
        try:
            os.remove(os.path.join(d, "SuperHub for Live Show.lnk"))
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
        if messagebox.askyesno("Uninstall", "Remove SuperHub for Live Show?", parent=root):
            err = desinstaller()
            (messagebox.showerror if err else messagebox.showinfo)("Uninstall", err or "SuperHub removed.",
                                                                   parent=root)
        root.destroy()
        return
    ttk.Label(f, text="Installs SuperHub and its modules (X32 Gain Recall 3.2.1, XTouch-LV1 0.9.2,\n"
                      "Super Bridge 0.3.4, Push → Arena 0.2.3) in:\n%s" % CIBLE).grid(sticky="w", pady=(6, 8))
    v_bureau = tk.BooleanVar(value=True)
    v_xt = tk.BooleanVar(value=os.path.isdir(XTOUCH_TC))
    v_sb = tk.BooleanVar(value=os.path.exists(SB_PERSO))
    ttk.Checkbutton(f, text="Desktop shortcut", variable=v_bureau).grid(sticky="w")
    ttk.Checkbutton(f, text="Copy my XTouch-LV1 settings (fader calibration, screen…) from Total Control",
                    variable=v_xt, state="normal" if os.path.isdir(XTOUCH_TC) else "disabled").grid(sticky="w")
    ttk.Checkbutton(f, text="Copy my Super Bridge settings (C:\\superbridge\\superbridge.json)", variable=v_sb,
                    state="normal" if os.path.exists(SB_PERSO) else "disabled").grid(sticky="w")
    etat = ttk.Label(f, text="", foreground="#555")
    etat.grid(sticky="w", pady=(10, 0))
    b = ttk.Frame(f)
    b.grid(sticky="e", pady=(12, 0))

    def go():
        bouton.config(state="disabled")

        def travail():
            err = installer(bureau=v_bureau.get(), copier_xtouch=v_xt.get(), copier_sb=v_sb.get(),
                            journal=lambda t: root.after(0, etat.config, {"text": t}))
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
