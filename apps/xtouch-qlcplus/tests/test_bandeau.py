"""Bandeau à l'écran pendant la bascule vers la lumière (xq/bandeau.py, super bridge 0.3.7).

  py -I tests/test_bandeau.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xq import bandeau  # noqa: E402
from xq.bandeau import BandeauEcran, SignalLumiere  # noqa: E402


def lum(phase, n=None):
    return {"mode": "lumiere", "phase": phase, "n": n}


def main():
    s = SignalLumiere()
    seq = [(0.0, lum("bascule")), (0.2, lum("rescan")), (0.4, lum("rebours", 3)), (1.4, lum("rebours", 1)),
           (2.5, lum("pret")), (2.5 + bandeau.PRET + 0.01, lum("pret"))]
    got = [s.texte(surf, t) for t, surf in seq]
    textes = [g and g[0] for g in got]
    print(textes)
    assert textes == ["LIGHTS  -  SWITCHING", "LIGHTS  -  RESCAN  -  DON'T TOUCH",
                      "LIGHTS  -  DON'T TOUCH  -  3", "LIGHTS  -  DON'T TOUCH  -  1", "LIGHTS  -  READY", None], textes
    assert got[2][1] == bandeau.ORANGE and got[4][1] == bandeau.VERT
    assert SignalLumiere().texte(lum("pret"), 5.0) is None, "démarrage : rien"
    s2 = SignalLumiere()
    assert s2.texte({"mode": "lv1", "phase": "rebours", "n": 2}, 0.0) is None, "vers LV1 : pas de bandeau ici"
    assert s2.texte({"mode": "lv1", "phase": "pret"}, 1.0) is None
    s3 = SignalLumiere()
    s3.texte(lum("rebours", 2), 0.0)
    assert s3.texte({"mode": "lv1", "phase": "bascule"}, 0.5) is None, "repartie vers LV1 : pas de READY"

    # fenêtre : créée, montrée hors de l'écran, cachée, sans erreur ni fenêtre active volée
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    b = BandeauEcran(root, lambda: (-4000, -4000, -3000, -3500), log=lambda *a: None)
    root.update()
    b.maj(lum("rebours", 3), 0.0)
    root.update()
    assert float(b.top.attributes("-alpha")) > 0.5 and b.lab.cget("text").endswith("3")
    assert b.top.winfo_width() == 1000, b.top.winfo_width()
    b.maj(lum("pret"), 3.0)
    root.update()
    assert b.lab.cget("text").endswith("READY") and b.lab.cget("bg") == bandeau.VERT
    b.maj(lum("pret"), 3.0 + bandeau.PRET + 0.1)
    root.update()
    assert float(b.top.attributes("-alpha")) == 0.0
    b.maj(None, 10.0)                                     # rect absent : haut de l'écran (pas d'erreur)
    b2 = BandeauEcran(root, lambda: None, log=lambda *a: None)
    b2.maj(lum("bascule"), 0.0)
    root.update()
    assert b2.top.winfo_y() == 0
    b2.maj(lum("pret"), 0.1)
    b2.maj(lum("pret"), 0.1 + bandeau.PRET + 0.1)
    root.update()
    b.fermer()
    b2.fermer()
    root.destroy()
    print("test_bandeau : OK")


def resync():
    """Resync (SHIFT + SMPTE/BEATS dans Switch) vers la lumière : « RESYNC » au lieu de « SWITCHING »."""
    s = SignalLumiere()
    assert s.texte({"mode": "lumiere", "phase": "bascule", "n": None, "resync": True}, 0)[0] == "LIGHTS  -  RESYNC"
    assert s.texte({"mode": "lumiere", "phase": "bascule", "n": None}, 0)[0] == "LIGHTS  -  SWITCHING"
    assert s.texte({"mode": "lumiere", "phase": "rebours", "n": 2, "resync": True}, 0)[0] == "LIGHTS  -  DON'T TOUCH  -  2"
    print("test_bandeau (resync) : OK")


if __name__ == "__main__":
    main()
    resync()
