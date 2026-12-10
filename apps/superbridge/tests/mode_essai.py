"""Mode d'essai des tests du cœur et des liaisons : remplace le mode Lumière, parti dans X-Touch – QLC+ (2026-12-10).

Comme le mode Lumière sans QLC+ : écrans « EXEC n » (Extender à gauche = 1-8, X-Touch = 9-16), LED des tranches
éteintes, faders qui suivent la main (écho), position 0 au départ.
"""
import sb  # noqa: F401  (rend visible le code commun)
from sb.coeur import Mode
from xtouch_image import sysex


class Ecran(Mode):
    nom, titre = "lumiere", "LIGHTS"

    def __init__(self):
        super().__init__()
        self.pos = {}

    def demarrer(self):
        self.render()

    def visible(self, oui, now):
        if oui:
            self.render()

    def render(self):
        units = self.core.units
        for u, unit in enumerate(units):
            base = 8 if unit.kind == "main" and len(units) > 1 else 0
            top = "".join(("EXEC %d" % (base + ch + 1)).center(7) for ch in range(8))
            self.ecrire(u, sysex(unit.dev_id, (0x12, 0) + tuple(top.encode("ascii"))))
            for note in range(0x20):
                self.ecrire(u, (0x90, note, 0))
            for ch in range(9 if unit.kind == "main" else 8):
                self.ecrire(u, (0xE0 | ch,) + self.pos.get((u, ch), (0, 0)))

    def entree(self, unit, st, d1, d2, now):
        if st & 0xF0 == 0xE0:
            self.pos[(unit, st & 0x0F)] = (d1, d2)
            self.ecrire(unit, (st, d1, d2))

    def _niveau(self, n):
        """Niveau 0-255 du fader n° ``n`` (comme ``ModeLumiere._niveau`` : Extender = 0-7, X-Touch = 8-15)."""
        units = self.core.units
        ordre = sorted(range(len(units)), key=lambda u: units[u].kind == "main")
        p = self.pos.get((ordre[n // 8], n % 8))
        return None if p is None else round((p[0] | p[1] << 7) * 255 / 16383)
