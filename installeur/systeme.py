"""Outils Windows de l'installeur (repris de l'installeur Total Control for LV1, étape 5 du 2026-12-10) : programme en
administrateur (une demande UAC), pare-feu de la tablette TouchOSC de Gain Recall, démarrage avec Windows de Gain
Recall, processus lancés."""
import os
import re
import subprocess
import sys

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
# Tablette TouchOSC de Gain Recall 3.2 : règle entrante UDP 9300, réseaux PRIVÉS seulement (décision de Joseph du
# 28/10/2026), même nom que celle de Total Control (gardée telle quelle si elle existe déjà)
FW_RULE = "XM32_Gain_Recall_TouchOSC"
FW_PORT = 9300
GR_EXE = "XM32_Gain_Recall_LV1.exe"
GR_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
GR_RUN_NAMES = ("XM32 Gain Recall LV1", "X32 Gain Recall")
GR_TASK = "XM32 Gain Recall LV1"


def admin_run(exe, *args):
    """Programme en administrateur (UNE demande UAC) : code de sortie, ou None si l'UAC est refusée / impossible."""
    import ctypes
    import ctypes.wintypes as wt

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                    ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD), ("hIcon", wt.HANDLE),
                    ("hProcess", wt.HANDLE)]
    sei = SEI(cbSize=ctypes.sizeof(SEI), fMask=0x40, lpVerb="runas", lpFile=exe,              # SEE_MASK_NOCLOSEPROCESS
              lpParameters=subprocess.list2cmdline(args), nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
        return None
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject(sei.hProcess, 30000)
    code = wt.DWORD()
    k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    k32.CloseHandle(sei.hProcess)
    return code.value


def _cmd(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, creationflags=NO_WINDOW, timeout=20)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def fw_rule_exists():
    return _cmd(["netsh", "advfirewall", "firewall", "show", "rule", "name=" + FW_RULE])[0] == 0


def fw_add_args():
    return ["advfirewall", "firewall", "add", "rule", "name=" + FW_RULE, "dir=in", "action=allow", "protocol=UDP",
            "localport=%d" % FW_PORT, "profile=private"]


def pare_feu_touchosc(journal, retirer=False):
    """Règle de la tablette TouchOSC de Gain Recall : ajoutée si absente, retirée à la désinstallation (une demande
    UAC) ; déjà dans l'état voulu : rien (pas de demande inutile)."""
    if sys.platform != "win32" or fw_rule_exists() != retirer:
        return
    if retirer:
        if admin_run("netsh.exe", "advfirewall", "firewall", "delete", "rule", "name=" + FW_RULE) == 0:
            journal("Windows firewall: TouchOSC tablet rule removed")
        else:
            journal("Windows firewall: rule %s not removed (remove it in the Windows firewall)" % FW_RULE)
        return
    journal("Windows firewall: allowing the TouchOSC tablet (UDP %d, private networks); Windows asks for permission"
            % FW_PORT)
    if admin_run("netsh.exe", *fw_add_args()) == 0:
        journal("Windows firewall: TouchOSC tablet allowed")
    else:
        journal("Windows firewall: rule NOT created (the tablet can't connect). In an administrator PowerShell:\n%s"
                % ("netsh " + subprocess.list2cmdline(fw_add_args())))


def run_value(name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GR_RUN_KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def drop_run_value(name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GR_RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
        return True
    except OSError:
        return False


def schtasks(*args):
    """(code, sortie) de schtasks, sans fenêtre."""
    return _cmd(["schtasks"] + list(args))


def schtasks_admin(*args):
    """schtasks en administrateur (UNE demande UAC) : code de sortie, ou None si l'UAC est refusée."""
    return admin_run("schtasks.exe", *args)


def task_exe(xml):
    """Exe lancé par une tâche planifiée (XML de « schtasks /Query /XML »), ou None (même lecture que Gain Recall)."""
    m = re.search(r"<Command>(.*?)</Command>", xml or "", re.S)
    if not m:
        return None
    return (m.group(1).strip().strip('"').replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
            .replace("&amp;", "&"))


def gainrecall_sans_demarrage(dossier, journal):
    """« Lancer avec Windows » de Gain Recall retiré s'il lance l'exe de ``dossier`` (pas une autre copie) : valeur
    Run (<= 3.0.1, « XM32 Gain Recall LV1 ») ou tâche planifiée GR_TASK (3.1, créée en administrateur : sa
    suppression demande les droits, UNE demande UAC, seulement si elle vise cet exe ; refusée -> consigne).
    Repris de l'installeur Total Control (gainrecall_autostart, 20/10/2026)."""
    if sys.platform != "win32":
        return
    exe = os.path.join(dossier, GR_EXE).lower()
    for name in GR_RUN_NAMES:
        cur = run_value(name)
        if cur and exe in cur.lower() and drop_run_value(name):
            journal("X32 Gain Recall: removed from Windows startup")
    code, out = schtasks("/Query", "/TN", GR_TASK, "/XML")
    hint = ("   untick \"Launch with Windows\" in X32 Gain Recall, or delete the task \"%s\" in the Task Scheduler"
            % GR_TASK)
    if code != 0:
        if "access" in out.lower() or "accès" in out.lower():        # elle existe mais ne se lit pas : pas à l'aveugle
            journal("X32 Gain Recall: startup task not checked (access denied):")
            journal(hint)
        return
    if (task_exe(out) or "").lower() != exe:
        return                                                         # une autre copie de Gain Recall : pas touchée
    if schtasks("/Delete", "/TN", GR_TASK, "/F")[0] != 0:
        journal("X32 Gain Recall: administrator rights requested to remove its startup task…")
        schtasks_admin("/Delete", "/TN", GR_TASK, "/F")
    if schtasks("/Query", "/TN", GR_TASK)[0] == 0:
        journal("X32 Gain Recall: startup task NOT removed:")
        journal(hint)
    else:
        journal("X32 Gain Recall: startup task removed")
