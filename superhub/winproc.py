"""Outils Windows (ctypes, bibliothèque standard) : verrous nommés, processus par exe, arrêt, droits admin.

Tout est sans effet hors Windows (renvoie False / liste vide), pour que les tests purs tournent partout.
"""
import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

WIN = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000
SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5


def _k32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.restype = wintypes.HANDLE
    k32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k32.OpenEventW.restype = wintypes.HANDLE
    k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k32.SetEvent.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.K32EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    return k32


def mutex_existe(nom):
    """Le verrou nommé existe-t-il (le programme tourne) ? « Accès refusé » = il existe, créé par un exe admin."""
    if not WIN:
        return False
    k32 = _k32()
    h = k32.OpenMutexW(SYNCHRONIZE, False, nom)
    if h:
        k32.CloseHandle(h)
        return True
    return ctypes.get_last_error() == ERROR_ACCESS_DENIED


def signaler(nom_evenement):
    """Signale un événement Windows nommé (arrêt propre de Push – Arena). True si l'événement existait."""
    if not WIN:
        return False
    k32 = _k32()
    h = k32.OpenEventW(EVENT_MODIFY_STATE, False, nom_evenement)
    if not h:
        return False
    try:
        return bool(k32.SetEvent(h))
    finally:
        k32.CloseHandle(h)


def _image(k32, pid):
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(len(buf))
        return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else None
    finally:
        k32.CloseHandle(h)


def pids_de(exe):
    """Numéros des processus dont l'exe est ce fichier (chemin complet, casse ignorée)."""
    if not WIN or not exe:
        return []
    k32 = _k32()
    tab = (wintypes.DWORD * 4096)()
    n = wintypes.DWORD()
    if not k32.K32EnumProcesses(tab, ctypes.sizeof(tab), ctypes.byref(n)):
        return []
    cible = os.path.normcase(os.path.abspath(exe))
    out = []
    for pid in tab[: n.value // ctypes.sizeof(wintypes.DWORD)]:
        img = pid and _image(k32, pid)
        if img and os.path.normcase(img) == cible:
            out.append(int(pid))
    return out


def pids_nom(exe):
    """Numéros des processus dont l'exe porte ce nom (« qlcplus5.exe »), où qu'il soit installé."""
    if not WIN or not exe:
        return []
    k32 = _k32()
    tab = (wintypes.DWORD * 4096)()
    n = wintypes.DWORD()
    if not k32.K32EnumProcesses(tab, ctypes.sizeof(tab), ctypes.byref(n)):
        return []
    nom = os.path.basename(exe).lower()
    out = []
    for pid in tab[: n.value // ctypes.sizeof(wintypes.DWORD)]:
        img = pid and _image(k32, pid)
        if img and os.path.basename(img).lower() == nom:
            out.append(int(pid))
    return out


def pids_ligne(fragment):
    """Processus dont la ligne de commande contient ce texte (super bridge lancé par py : l'exe est python.exe).
    Passe par WMI (PowerShell, ~1 s) : réservé à l'arrêt d'un module lancé hors du hub."""
    if not WIN or not fragment:
        return []
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*%s*' -and $_.ProcessId -ne $PID }"
          " | ForEach-Object { $_.ProcessId }" % fragment.replace("'", "''"))
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       creationflags=CREATE_NO_WINDOW)
    return [int(x) for x in r.stdout.split() if x.isdigit()]


def fermer_fenetres(pids):
    """Ferme comme la croix : WM_CLOSE aux fenêtres principales (visibles, sans propriétaire) de ces processus.
    Un projet REAPER non enregistré fait alors poser sa question par REAPER. Renvoie le nombre de fenêtres."""
    if not WIN or not pids:
        return 0
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindow.restype = wintypes.HWND
    u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    voulus, cibles = set(pids), []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def chaque(h, _):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in voulus and u32.IsWindowVisible(h) and not u32.GetWindow(h, 4):     # GW_OWNER
            cibles.append(h)
        return True
    u32.EnumWindows(PROC(chaque), 0)
    for h in cibles:
        u32.PostMessageW(h, 0x0010, 0, 0)                  # WM_CLOSE
    return len(cibles)


def tuer_arbre(pid):
    """Arrêt forcé d'un processus et de ses enfants (overlay de XTouch-LV1, python lancé par py…)."""
    if not WIN:
        return False
    r = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=CREATE_NO_WINDOW)
    return r.returncode == 0


def decouper_ligne(texte):
    """Découpe une ligne d'arguments comme Windows (guillemets compris) : CommandLineToArgvW."""
    texte = (texte or "").strip()
    if not texte:
        return []
    if not WIN:
        import shlex
        return shlex.split(texte)
    s32 = ctypes.WinDLL("shell32")
    s32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    s32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    n = ctypes.c_int()
    argv = s32.CommandLineToArgvW("x " + texte, ctypes.byref(n))   # 1er mot factice : règles des arguments
    try:
        return [argv[i] for i in range(1, n.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def est_admin():
    if not WIN:
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def relancer_en_admin(args):
    """Relance ce programme en administrateur (fenêtre UAC). True si Windows a accepté de le lancer."""
    exe = sys.executable
    if exe.lower().endswith("python.exe") and os.path.exists(exe[:-10] + "pythonw.exe"):
        exe = exe[:-10] + "pythonw.exe"                   # pas de fenêtre noire pour le hub en sources
    params = subprocess.list2cmdline(args)
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, os.getcwd(), 1)
    return r > 32


# ── programmes lancés par le hub compilé : sans les DLL de SuperHub (2026-12-09) ─────────────────────────────────
# Le chargeur de PyInstaller donne au hub un dossier de DLL (SetDllDirectory = SuperHub\_internal) et met ce dossier
# dans PATH ; les programmes lancés par le hub en héritaient : la LV1 et QLC+ (compagnons) chargeaient
# SuperHub\_internal\VCRUNTIME140.dll et la gardaient ouverte -> installeur bloqué (WinError 32).
def env_propre(env=None):
    """Environnement d'un programme lancé par le hub : PATH sans les dossiers du hub compilé, variables de PyInstaller
    retirées (un module compilé lancé par le hub ne doit pas se croire son enfant)."""
    env = dict(os.environ if env is None else env)
    base = getattr(sys, "_MEIPASS", None)
    if base:
        base = os.path.normcase(os.path.abspath(base))

        def du_hub(p):
            p = os.path.normcase(os.path.abspath(p))
            return p == base or p.startswith(base + os.sep)
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p and not du_hub(p))
        for k in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):  # posées par PyInstaller pour PySide6 : QLC+ (Qt) les lirait
            if k in env and all(du_hub(p) for p in env[k].split(os.pathsep) if p):
                del env[k]
    for k in list(env):
        if k.upper().startswith("_PYI_") or k.upper() == "_MEIPASS2":
            del env[k]
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


class sans_dll_hub:
    """``with winproc.sans_dll_hub(): Popen(...)`` : dossier de DLL du hub retiré le temps du lancement."""

    def __enter__(self):
        self.ancien = None
        if WIN and getattr(sys, "frozen", False):
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            buf = ctypes.create_unicode_buffer(32768)
            if k32.GetDllDirectoryW(32768, buf):
                self.ancien = buf.value
            k32.SetDllDirectoryW(None)
        return self

    def __exit__(self, *_):
        if self.ancien:
            ctypes.WinDLL("kernel32", use_last_error=True).SetDllDirectoryW(self.ancien)
        return False


def ouvrir(chemin):
    """os.startfile sans les DLL du hub (journal, page web, dossier partagé…)."""
    with sans_dll_hub():
        os.startfile(chemin)
