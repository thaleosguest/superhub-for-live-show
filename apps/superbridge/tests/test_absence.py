"""Apps absentes (Switch, choix de Joseph du 2026-12-10) : une seule app -> SHIFT + DISPLAY ne fait rien ; app affichée
absente depuis ABSENCE s, une autre là -> la surface passe toute seule à l'autre ; bascule demandée vers une app absente
-> rien.

  py -I tests/test_absence.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402

coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.DECOMPTE, coeur.PRET_SECS = 0.05, 0.05, (0.01, 0.015), 0.02, 0.01
coeur.RAFRAICHIR = 99.0
coeur.ABSENCE = 0.2
MAIN, SHIFT, DISPLAY = 0, 0x46, 0x34


class App(Mode):
    def __init__(self, nom, present):
        super().__init__()
        self.nom, self.titre, self.present, self.recu = nom, nom.upper(), present, []

    def disponible(self):
        return self.present

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))


def tourner(core, secs=0.0):
    fin = time.monotonic() + secs
    while True:
        for _ in range(3):
            core.step(timeout=0)
        if time.monotonic() >= fin:
            return
        time.sleep(0.005)


def shift_display(core):
    for note, vel in ((SHIFT, 127), (DISPLAY, 127), (DISPLAY, 0), (SHIFT, 0)):
        core.poster("in", MAIN, 0x90, note, vel, 0)
    tourner(core)


def main():
    lignes = []
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], LiaisonFausse(2),
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    lum, lv1 = App("lumiere", True), App("lv1", False)
    core.ajouter(lum)
    core.ajouter(lv1)
    tourner(core)

    # une seule app là : SHIFT + DISPLAY ne fait rien, DISPLAY n'est donné à personne
    shift_display(core)
    assert core.actif == "lumiere" and core.bascule is None
    assert (MAIN, 0x90, DISPLAY, 127) not in lum.recu, lum.recu
    # bascule demandée (SuperHub) vers une app absente : rien
    core.demander_bascule("lv1")
    tourner(core)
    assert core.actif == "lumiere" and core.bascule is None
    assert any("n'est pas là" in l for l in lignes), lignes

    # les deux apps là : SHIFT + DISPLAY bascule
    lv1.present = True
    shift_display(core)
    assert core.actif == "lv1"
    tourner(core, 0.4)
    assert core.bascule is None

    # l'app affichée s'arrête : la surface passe toute seule à l'autre, après ABSENCE s
    lv1.present = False
    tourner(core, 0.1)
    assert core.actif == "lv1", "pas tout de suite (relance rapide de l'app)"
    tourner(core, 0.3)
    assert core.actif == "lumiere", "passage automatique"
    assert any("absent depuis" in l for l in lignes), lignes
    tourner(core, 0.4)

    # personne : on reste où on est
    lum.present = False
    tourner(core, 0.5)
    assert core.actif == "lumiere" and core.bascule is None
    # la 1re app qui arrive prend la surface
    lv1.present = True
    tourner(core, 0.5)
    assert core.actif == "lv1"
    print("test_absence : OK")


if __name__ == "__main__":
    main()
