"""Bandeau à l'écran pendant la bascule vers la lumière (0.3.7, demande de Joseph du 2026-12-02 : « le retour visuel
sur l'écran quand je passe de LV1 à QLC+ »).

Vers LV1, c'est l'overlay de XTouch-LV1 qui montre « WAIT 3… READY » sous les faders (trame E, ``mode_lv1``). Vers
la lumière, la fenêtre de QLC+ passe devant : ce bandeau se pose en haut de sa fenêtre, par-dessus tout, traversé par
la souris, sans prendre le clavier : orange « LIGHTS - DON'T TOUCH - 3 », « 2 », « 1 », puis vert « LIGHTS - READY »
un instant, puis il disparaît. Bibliothèque standard (tkinter, ctypes) ; fil de tkinter seulement.
"""
import sys
import time

PRET = 1.2                                   # s : « READY » affiché après la bascule
ORANGE, VERT, TEXTE = "#ff8c00", "#2fbf4a", "#111111"
HAUTEUR = 84                                 # px
OPACITE = 0.94


class SignalLumiere:
    """État du cœur (``Coeur.surface``) -> (texte, couleur) du bandeau, ou None (caché). Même règle que l'overlay de
    XTouch-LV1 (``SurfaceSignal``), pour la bascule vers la lumière."""

    def __init__(self, mode="lumiere", titre="LIGHTS"):
        self.mode, self.titre = mode, titre
        self.attend, self.pret_jusqua = False, 0.0

    def texte(self, surf, now):
        if surf and surf.get("mode") == self.mode and surf.get("phase") not in (None, "pret"):
            self.attend = True
            n, phase = surf.get("n"), surf.get("phase")
            if phase == "rebours" and isinstance(n, int) and n > 0:
                return "%s  -  DON'T TOUCH  -  %d" % (self.titre, n), ORANGE
            if phase == "rescan":
                return "%s  -  RESCAN  -  DON'T TOUCH" % self.titre, ORANGE
            return "%s  -  %s" % (self.titre, "RESYNC" if surf.get("resync") else "SWITCHING"), ORANGE
        if self.attend:
            self.attend = False
            if surf and surf.get("mode") == self.mode:        # bascule finie (pas partie ailleurs)
                self.pret_jusqua = now + PRET
        if now < self.pret_jusqua:
            return "%s  -  READY" % self.titre, VERT
        return None


class BandeauEcran:
    """Fenêtre du bandeau (créée une fois, cachée par transparence : jamais réaffichée par Windows, donc jamais
    activée ; WS_EX_TRANSPARENT : les clics passent à QLC+)."""

    def __init__(self, root, rect, log=print):
        import tkinter as tk
        self.rect, self.log = rect, log                 # rect() -> (g, h, d, b) de la fenêtre de QLC+, ou None
        self.signal = SignalLumiere()
        self.vu = None
        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.0)
        self.top.geometry("1x1+0+0")
        self.lab = tk.Label(self.top, text="", font=("Segoe UI", 28, "bold"), fg=TEXTE, bg=ORANGE)
        self.lab.pack(fill="both", expand=True)
        self.top.update_idletasks()
        self.hwnd = self._hwnd()
        self._styles()
        self.top.deiconify()                            # au démarrage, invisible (alpha 0) ; ensuite jamais caché

    def _hwnd(self):
        try:
            return int(self.top.wm_frame(), 16)
        except (ValueError, TypeError):
            return None

    def _styles(self):
        if sys.platform != "win32" or not self.hwnd:
            return
        import ctypes
        u = ctypes.windll.user32
        GWL_EXSTYLE = -20
        ex = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        # LAYERED | TRANSPARENT (souris) | TOOLWINDOW (pas dans la barre des tâches) | NOACTIVATE | TOPMOST
        u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex | 0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8)

    def _devant(self):
        if sys.platform == "win32" and self.hwnd:
            import ctypes
            # HWND_TOPMOST, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
            ctypes.windll.user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x2 | 0x1 | 0x10)

    def maj(self, surf, now=None):
        """À appeler souvent (fil de tkinter) avec ``Coeur.surface``."""
        etat = self.signal.texte(surf, time.monotonic() if now is None else now)
        if etat == self.vu:
            return
        self.vu = etat
        if etat is None:
            self.top.attributes("-alpha", 0.0)
            self.top.geometry("1x1+0+0")
            return
        texte, couleur = etat
        r = None
        try:
            r = self.rect()
        except Exception:                               # noqa: BLE001 — sans fenêtre de QLC+ : haut de l'écran
            r = None
        if r and r[2] - r[0] > 200:
            g, h, d = r[0], max(r[1], 0), r[2]
        else:
            g, h, d = 0, 0, self.top.winfo_screenwidth()
        self.lab.config(text=texte, bg=couleur)
        self.top.configure(bg=couleur)
        self.top.geometry("%dx%d+%d+%d" % (d - g, HAUTEUR, g, h))
        self.top.attributes("-alpha", OPACITE)
        self._devant()

    def fermer(self):
        try:
            self.top.destroy()
        except Exception:                               # noqa: BLE001
            pass
