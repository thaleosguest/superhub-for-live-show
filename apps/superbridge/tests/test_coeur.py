"""Cœur : affichage au démarrage, écho, bascule SHIFT + DISPLAY, appuis à cheval sur une bascule, reconnexion.

  py -I tests/test_coeur.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402
from mode_essai import Ecran  # noqa: E402

coeur.RAFRAICHIR = 99.0
coeur.BANNER_SECS = 0.05
coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.DECOMPTE, coeur.PRET_SECS = 0.05, 0.05, (0.01, 0.015), 0.02, 0.01


class Enregistreur(Mode):
    nom, titre = "rec", "REC"

    def __init__(self):
        super().__init__()
        self.recu = []

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))


def tourner(core, n=5):
    for _ in range(n):
        core.step(timeout=0)


def finir_bascule(core):
    fin = time.monotonic() + 1
    while core.bascule is not None and time.monotonic() < fin:
        tourner(core)
        time.sleep(0.005)
    assert core.bascule is None
    time.sleep(coeur.PRET_SECS + 0.01)                    # « READY - GO », puis l'écran du mode
    tourner(core)


def lcd_text(msgs, off):
    for m in reversed(msgs):
        if m[0] == 0xF0 and m[5] == 0x12 and m[6] == off:
            return bytes(m[7:-1]).decode("ascii")
    return None


def main():
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=lambda *a: None)
    lum, rec = Ecran(), Enregistreur()
    core.ajouter(lum)
    core.ajouter(rec)
    for m in core.modes.values():
        m.demarrer()
    tourner(core)
    assert core.up == [True, True]
    assert "EXEC 1" in lcd_text(li.sent[1], 0), "Extender à gauche = executors 1-8"
    assert "EXEC 9" in lcd_text(li.sent[0], 0), "X-Touch = executors 9-16"

    # écho du fader en mode Lumière
    li.sent = [[], []]
    core.poster("in", 1, 0xE0, 0x00, 0x40, 0)
    tourner(core)
    assert bytes((0xE0, 0x00, 0x40)) in li.sent[1], "écho du fader"

    # le mode caché écrit : rien ne part vers l'appareil
    rec.images[0].apply(bytes((0x90, 0x10, 127)))
    rec.images[1].apply(bytes((0xE0, 0x00, 0x10)))
    core.ecrire(rec, 0, bytes((0x90, 0x11, 127)))
    assert bytes((0x90, 0x11, 127)) not in li.sent[0]

    # SHIFT (transmis) + DISPLAY (gardé) -> bascule vers REC
    li.sent = [[], []]
    core.poster("in", 0, 0x90, 0x46, 127, 0)
    core.poster("in", 0, 0x90, 0x34, 127, 0)
    tourner(core)
    assert core.actif == "rec"
    assert ">> REC <<" in lcd_text(li.sent[0], 0), "bannière"
    # relâchements de SHIFT et DISPLAY : appuyés avant la bascule -> donnés à personne
    core.poster("in", 0, 0x90, 0x46, 0, 0)
    core.poster("in", 0, 0x90, 0x34, 0, 0)
    finir_bascule(core)
    assert bytes((0x90, 0x10, 127)) in li.sent[0] and bytes((0x90, 0x11, 127)) in li.sent[0], "LED de REC rejouées"
    assert bytes((0xE0, 0x00, 0x10)) in li.sent[1], "moteur de l'Extender à la position de REC"
    assert not [m for m in li.sent[0] if m[0] & 0xF0 == 0xE0], "pas de moteur sans position connue"
    assert lcd_text(li.sent[0], 0) == " " * 56, "fin de bannière : écran de REC (vide)"
    assert rec.recu == [], rec.recu

    # dans REC : SHIFT transmis, puis bascule : REC reçoit un relâchement de SHIFT
    core.poster("in", 0, 0x90, 0x46, 127, 0)
    core.poster("in", 0, 0x90, 0x34, 127, 0)
    core.poster("in", 0, 0x90, 0x46, 0, 0)
    core.poster("in", 0, 0x90, 0x34, 0, 0)
    tourner(core)
    finir_bascule(core)
    assert core.actif == "lumiere"
    assert rec.recu == [(0, 0x90, 0x46, 127), (0, 0x90, 0x46, 0)], rec.recu
    assert bytes((0xE0, 0x00, 0x40)) in li.sent[1], "moteur de l'Extender ramené à sa position Lumière"
    assert bytes((0x90, 0x10, 0)) in li.sent[0], "LED de REC éteintes en Lumière"

    # reconnexion : tout est redessiné
    li.ok[0] = False
    tourner(core)
    assert core.up[0] is False
    li.ok[0] = True
    li.sent = [[], []]
    tourner(core)
    assert core.up[0] and len(li.sent[0]) > 100, "image complète rejouée (%d messages)" % len(li.sent[0])
    print("test_coeur : OK")


if __name__ == "__main__":
    main()
