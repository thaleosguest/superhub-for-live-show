"""Fenêtre de l'application du mode au premier plan, à chaque bascule (demande de Joseph du 2026-12-03, débrayable) :
mode LV1 -> eMotion LV1, mode Lumière -> QLC+. Même technique que XTouch-LV1 (fenetres.py, 15/10/2026) : la file
d'entrée est rattachée un instant à celle de la fenêtre active, sinon Windows refuse (« foreground lock »).
Bibliothèque standard (ctypes) ; sans effet hors Windows.
"""
import ctypes
import os
import sys
from ctypes import wintypes

WIN = sys.platform == "win32"


def _u32():
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetWindow.restype = wintypes.HWND
    u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetForegroundWindow.restype = wintypes.HWND
    for f in ("IsWindowVisible", "IsIconic", "BringWindowToTop", "SetForegroundWindow", "GetWindowTextLengthW"):
        getattr(u, f).argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    return u


def _exe(pid):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(len(buf))
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        return os.path.basename(buf.value) if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(h)


def fenetre_de(exe):
    """Plus grande fenêtre visible, avec titre et sans propriétaire, du programme ``exe`` (ex. « qlcplus5.exe »)."""
    if not WIN or not exe:
        return None
    u = _u32()
    trouvees, cache = [], {}
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def chaque(h, _):
        if u.IsWindowVisible(h) and not u.GetWindow(h, 4) and u.GetWindowTextLengthW(h):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value not in cache:
                cache[pid.value] = _exe(pid.value).lower()
            if cache[pid.value] == exe.lower():
                rc = wintypes.RECT()
                u.GetWindowRect(h, ctypes.byref(rc))
                trouvees.append(((rc.right - rc.left) * (rc.bottom - rc.top), h))
        return True
    u.EnumWindows(PROC(chaque), 0)
    return max(trouvees)[1] if trouvees else None


def rect_de(exe):
    """(gauche, haut, droite, bas) de la fenêtre principale de ``exe``, ou None (pas de fenêtre, réduite)."""
    h = fenetre_de(exe)
    if not h:
        return None
    u = _u32()
    if u.IsIconic(h):
        return None
    rc = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(rc))
    return rc.left, rc.top, rc.right, rc.bottom


def premier_plan(hwnd):
    """Met ``hwnd`` au premier plan (restaurée si réduite). True si elle y est."""
    if not WIN or not hwnd:
        return False
    u = _u32()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)                              # SW_RESTORE
    fg = u.GetForegroundWindow()
    moi = ctypes.windll.kernel32.GetCurrentThreadId()
    autre = u.GetWindowThreadProcessId(fg, None) if fg else 0
    if autre and autre != moi:
        u.AttachThreadInput(moi, autre, True)
    try:
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if autre and autre != moi:
            u.AttachThreadInput(moi, autre, False)
    return u.GetForegroundWindow() == hwnd


def montrer(exe, log=print):
    """Fenêtre de ``exe`` au premier plan ; écrit pourquoi si ce n'est pas possible."""
    h = fenetre_de(exe)
    if not h:
        log("Fenêtre devant : %s n'a pas de fenêtre ouverte." % exe)
        return False
    ok = premier_plan(h)
    if not ok:
        log("Fenêtre devant : Windows a refusé de mettre %s au premier plan." % exe)
    return ok
