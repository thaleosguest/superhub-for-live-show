"""Mesure des échos moteur (stabilité des contrôleurs, étape 1) : journal seulement, les modes reçoivent tout.

  py -I tests/test_mesure.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur, mesure  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402

coeur.RAFRAICHIR = 99.0
coeur.BANNER_SECS = 0.01
mesure.CALME = 0.05
coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.DECOMPTE, coeur.PRET_SECS = 0.05, 0.05, (0.01, 0.015), 0.02, 0.01


class Enregistreur(Mode):
    def __init__(self, nom, titre):
        super().__init__()
        self.nom, self.titre, self.recu = nom, titre, []

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))
        if st & 0xF0 == 0xE0:
            self.ecrire(unit, (st, d1, d2))               # écho, comme le mode Lumière


def tourner(core, n=5):
    for _ in range(n):
        core.step(timeout=0)


def basculer(core, nom):
    core.basculer(nom, time.monotonic())
    fin = time.monotonic() + 1
    while core.bascule is not None and time.monotonic() < fin:
        tourner(core)
        time.sleep(0.005)
    assert core.bascule is None


def mesures(lignes):
    return [l for l in lignes if l.startswith("Mesure : ") and "SANS toucher" in l]


def main():
    lignes = []
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=lambda *a: lignes.append(" ".join(map(str, a))))
    a, b = Enregistreur("a", "AAA"), Enregistreur("b", "BBB")
    core.ajouter(a)
    core.ajouter(b)
    tourner(core)
    b.images[1].apply(bytes((0xE0 | 2, 0x00, 0x40)))     # B : fader 3 de l'Extender à 8192

    # bascule vers B : le moteur roule, l'appareil renvoie des positions sans toucher -> mesuré, et donné au mode
    basculer(core, "b")
    assert bytes((0xE0 | 2, 0x00, 0x40)) in li.sent[1]
    for v in (1000, 4000, 8100):
        core.poster("in", 1, 0xE0 | 2, v & 0x7F, v >> 7, 0)
    tourner(core)
    time.sleep(0.08)
    tourner(core)
    m = mesures(lignes)
    assert len(m) == 1, lignes
    assert "X-TOUCH-EXT fader 3" in m[0] and "bascule -> BBB" in m[0] and "3 positions" in m[0], m[0]
    assert "cible 50 %" in m[0] and "mode BBB" in m[0], m[0]
    assert len([r for r in b.recu if r[1] & 0xF0 == 0xE0]) == 3, "rien n'est retiré au mode (mesure seulement)"

    # doigt posé : pas de mesure
    lignes.clear()
    basculer(core, "a")
    basculer(core, "b")
    core.poster("in", 1, 0x90, 0x6A, 127, 0)
    core.poster("in", 1, 0xE0 | 2, 0x00, 0x20, 0)
    tourner(core)
    time.sleep(0.08)
    tourner(core)
    assert not mesures(lignes), lignes
    assert any("toucher des faders vu" in l for l in lignes), lignes
    core.poster("in", 1, 0x90, 0x6A, 0, 0)
    tourner(core)

    # geste sans toucher loin de tout ordre moteur : l'écho du mode n'est pas pris pour un ordre moteur
    lignes.clear()
    time.sleep(mesure.FENETRE + 0.05)
    for v in (2000, 2100, 2200, 2300):
        core.poster("in", 0, 0xE0 | 1, v & 0x7F, v >> 7, 0)
        tourner(core, 1)
    time.sleep(0.08)
    tourner(core)
    assert not mesures(lignes), lignes

    # reconnexion : cause « connexion »
    lignes.clear()
    b.images[0].apply(bytes((0xE0 | 8, 0x7F, 0x7F)))     # master de B à fond
    li.ok[0] = False
    tourner(core)
    li.ok[0] = True
    tourner(core)
    core.poster("in", 0, 0xE0 | 8, 0x00, 0x30, 0)
    tourner(core)
    time.sleep(0.08)
    tourner(core)
    m = mesures(lignes)
    assert len(m) == 1 and "X-TOUCH master" in m[0] and "connexion de X-TOUCH" in m[0], lignes
    print("test_mesure : OK")


if __name__ == "__main__":
    main()
