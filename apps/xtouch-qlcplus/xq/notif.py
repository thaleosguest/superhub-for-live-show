"""Notification à l'écran du PC, en bas à droite (demande de Joseph du 2026-12-10 : « en plus de la notif sur la
X-Touch, la notif en bas à droite de l'écran ») : le même message que l'écran de la X-Touch (STORED, RECALL, BANK,
GO visé à la molette…), quelques secondes.

Posée en bas à droite de l'écran où est QLC+ (zone de travail : au-dessus de la barre des tâches), sinon de l'écran
principal. Même fenêtre que le bandeau (``bandeau.py``) : jamais activée, traversée par la souris, par-dessus tout.
Pas une notification de Windows : celles-là arrivent en retard, s'empilent et se taisent en mode « Ne pas déranger ».
Bibliothèque standard (tkinter, ctypes) ; fil de tkinter seulement.
"""
import sys

LARGEUR, HAUTEUR, MARGE = 560, 78, 16                # px
OPACITE = 0.94
COULEURS = {"ok": "#2fbf4a", "info": "#3a3f47", "attention": "#ff8c00"}
TEXTE = {"ok": "#111111", "info": "#ffffff", "attention": "#111111"}


def genre(texte):
    """Couleur d'un message : vert = fait, orange = rien n'a été fait, gris = information."""
    t = texte.upper()
    if any(m in t for m in ("EMPTY", "OFFLINE", "NOTHING", "DID NOT", "END OF", "START OF", "GONE", "MISSING",
                            "NO MEMORY", "STOPPED")):
        return "attention"
    if t.startswith(("STORED", "RECALL")):
        return "ok"
    return "info"


def zone_travail(rect=None):
    """(g, h, d, b) de la zone de travail de l'écran qui contient ``rect`` (ou de l'écran principal) ; None hors
    Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    u = ctypes.windll.user32
    u.MonitorFromRect.restype = ctypes.c_void_p
    u.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
    rc = wintypes.RECT(*(rect or (0, 0, 1, 1)))
    mon = u.MonitorFromRect(ctypes.byref(rc), 1)                       # MONITOR_DEFAULTTOPRIMARY
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return None
    w = mi.rcWork
    return w.left, w.top, w.right, w.bottom


class NotifEcran:
    """``maj(texte)`` souvent (fil de tkinter) : texte = message à montrer, ou None (caché)."""

    def __init__(self, root, rect_qlc=None, log=print):
        import tkinter as tk
        self.rect_qlc, self.log = rect_qlc, log            # rect_qlc() -> (g, h, d, b) de QLC+, ou None
        self.vu = None
        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.0)
        self.top.geometry("1x1+0+0")
        self.lab = tk.Label(self.top, text="", font=("Segoe UI", 18, "bold"), wraplength=LARGEUR - 24,
                            justify="center")
        self.lab.pack(fill="both", expand=True)
        self.top.update_idletasks()
        try:
            self.hwnd = int(self.top.wm_frame(), 16)
        except (ValueError, TypeError):
            self.hwnd = None
        if sys.platform == "win32" and self.hwnd:
            import ctypes
            u = ctypes.windll.user32
            ex = u.GetWindowLongW(self.hwnd, -20)          # GWL_EXSTYLE
            # LAYERED | TRANSPARENT (souris) | TOOLWINDOW | NOACTIVATE | TOPMOST
            u.SetWindowLongW(self.hwnd, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8)
        self.top.deiconify()                               # invisible (alpha 0), jamais caché ensuite : jamais activé

    def _place(self):
        r = None
        try:
            r = self.rect_qlc() if self.rect_qlc else None
        except Exception:                                  # noqa: BLE001 — sans QLC+ : écran principal
            r = None
        z = None
        try:
            z = zone_travail(r)
        except Exception:                                  # noqa: BLE001
            z = None
        if not z:
            z = (0, 0, self.top.winfo_screenwidth(), self.top.winfo_screenheight() - 48)
        return z[2] - LARGEUR - MARGE, z[3] - HAUTEUR - MARGE

    def maj(self, texte):
        if texte == self.vu:
            return
        self.vu = texte
        if not texte:
            self.top.attributes("-alpha", 0.0)
            self.top.geometry("1x1+0+0")
            return
        g = genre(texte)
        x, y = self._place()
        self.lab.config(text=texte, bg=COULEURS[g], fg=TEXTE[g])
        self.top.configure(bg=COULEURS[g])
        self.top.geometry("%dx%d+%d+%d" % (LARGEUR, HAUTEUR, x, y))
        self.top.attributes("-alpha", OPACITE)
        if sys.platform == "win32" and self.hwnd:
            import ctypes
            ctypes.windll.user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x2 | 0x1 | 0x10)

    def fermer(self):
        try:
            self.top.destroy()
        except Exception:                                  # noqa: BLE001
            pass
