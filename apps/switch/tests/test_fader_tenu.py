"""Fader encore touché à la fin d'une bascule (doigt resté posé plus de MAX_MAINS) : muet dans le nouveau mode jusqu'à
son relâchement réel, puis moteur ramené et rappelé ; relâchement perdu ; déconnexion.

Vu le 2026-12-02 (bascule instantanée) : trois doigts posés en mode Lumière, bascule vers LV1 -> les positions des
doigts sont parties vers la LV1 comme un geste à l'ongle (+30 dB sur 3 voies).

  py -I tests/test_fader_tenu.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402

coeur.RAFRAICHIR = 99.0
coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.RAPPELS = 0.05, 0.05, (0.01, 0.015), (0.03, 0.06)
coeur.DECOMPTE, coeur.PRET_SECS = 0.02, 0.01
EXT, MAIN = 1, 0


class Enregistreur(Mode):
    def __init__(self, nom, titre):
        super().__init__()
        self.nom, self.titre, self.recu = nom, titre, []

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))
        if st & 0xF0 == 0xE0:
            self.ecrire(unit, (st, d1, d2))               # écho, comme les deux vrais modes


def tourner(core, n=5):
    for _ in range(n):
        core.step(timeout=0)


def basculer(core, nom):
    core.basculer(nom, time.monotonic())
    fin = time.monotonic() + 1
    while core.bascule is not None and time.monotonic() < fin:
        tourner(core)
        time.sleep(0.005)
    assert core.bascule is None and core.actif == nom


def faders(mode):
    return [r for r in mode.recu if r[1] & 0xF0 == 0xE0]


def main():
    lignes = []
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    a, b = Enregistreur("a", "AAA"), Enregistreur("b", "BBB")
    core.ajouter(a)
    core.ajouter(b)
    tourner(core)
    b.images[EXT].apply(bytes((0xE0 | 2, 0x00, 0x10)))  # B : fader 3 de l'Extender à 2048
    b.images[MAIN].apply(bytes((0xE0 | 8, 0x00, 0x20)))  # B : master à 4096

    # doigts posés dans A sur le fader 3 de l'Extender et le master : A reçoit le geste
    for unit, note, ch in ((EXT, 0x6A, 2), (MAIN, 0x70, 8)):
        core.poster("in", unit, 0x90, note, 127, 0)
        core.poster("in", unit, 0xE0 | ch, 0x00, 0x60, 0)
    tourner(core)
    assert len(faders(a)) == 2

    # bascule vers B, doigts restés posés : A reçoit les relâchements, B ne reçoit rien des doigts
    basculer(core, "b")
    assert (EXT, 0x90, 0x6A, 0) in a.recu and (MAIN, 0x90, 0x70, 0) in a.recu, a.recu
    assert sum("encore touché" in l for l in lignes) == 2, lignes
    for v in (0x61, 0x62, 0x63):
        core.poster("in", EXT, 0xE0 | 2, 0x00, v, 0)
        core.poster("in", MAIN, 0xE0 | 8, 0x00, v, 0)
    tourner(core)
    assert faders(b) == [], "position du doigt (réglée pour A) donnée à B : %s" % faders(b)

    # relâchement réel : B ne le reçoit pas, le moteur repart à la position de B, puis rappelé deux fois
    li.sent = [[], []]
    core.poster("in", EXT, 0x90, 0x6A, 0, 0)
    tourner(core)
    time.sleep(0.1)
    tourner(core)
    assert b.recu == [], b.recu
    assert li.sent[EXT].count(bytes((0xE0 | 2, 0x00, 0x10))) == 3, "moteur ramené puis rappelé : %s" % li.sent[EXT]
    assert any("relâché : 3 position(s) ignorée(s)" in l for l in lignes), lignes

    # ensuite, le fader marche normalement dans B
    core.poster("in", EXT, 0x90, 0x6A, 127, 0)
    core.poster("in", EXT, 0xE0 | 2, 0x00, 0x30, 0)
    core.poster("in", EXT, 0x90, 0x6A, 0, 0)
    tourner(core)
    assert (EXT, 0xE0 | 2, 0x00, 0x30) in b.recu and (EXT, 0x90, 0x6A, 0) in b.recu, b.recu

    # master : relâchement perdu, nouveau toucher -> fin du silence, le geste va à B
    b.recu.clear()
    core.poster("in", MAIN, 0x90, 0x70, 127, 0)
    core.poster("in", MAIN, 0xE0 | 8, 0x00, 0x22, 0)
    tourner(core)
    assert b.recu == [(MAIN, 0x90, 0x70, 127), (MAIN, 0xE8, 0x00, 0x22)], b.recu
    assert any("relâchement perdu" in l for l in lignes), lignes
    core.poster("in", MAIN, 0x90, 0x70, 0, 0)
    tourner(core)

    # déconnexion pendant le silence : oublié (tout est rejoué à la reconnexion)
    core.poster("in", EXT, 0x90, 0x6A, 127, 0)
    tourner(core)
    basculer(core, "a")
    assert 2 in core.muets[EXT]
    li.ok[EXT] = False
    tourner(core)
    assert core.muets[EXT] == {}
    li.ok[EXT] = True
    tourner(core)
    a.recu.clear()
    time.sleep(coeur.GARDE)                               # loin de tout ordre moteur (garde)
    core.poster("in", EXT, 0xE0 | 2, 0x00, 0x05, 0)
    tourner(core)
    assert faders(a) == [(EXT, 0xE2, 0x00, 0x05)], a.recu
    print("test_fader_tenu : OK")


if __name__ == "__main__":
    main()
