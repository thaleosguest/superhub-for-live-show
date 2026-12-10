"""Retour visuel des touches (0.3.8, demande de Joseph du 2026-12-02) : LED allumée tant qu'une touche assignée est
appuyée (SHIFT / DISPLAY du cœur, touches du mode), puis l'état du mode au relâchement.

  py -I tests/test_led_appui.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402
from sb.mode_lv1 import ModeLV1  # noqa: E402

coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS = 0.3, 0.3, (0.05, 0.1)
coeur.DECOMPTE, coeur.PRET_SECS, coeur.RAFRAICHIR = 0.2, 0.05, 99.0
MAIN, EXT = 0, 1
ON, OFF = 0x7F, 0x00


class Essai(Mode):
    """Mode qui se sert de la touche 0x10 (MUTE 1) et 0x5E (PLAY) ; sa LED MUTE 1 est allumée par lui."""

    def __init__(self, nom, titre, touches):
        super().__init__()
        self.nom, self.titre, self.touches, self.recu = nom, titre, touches, []

    def assignee(self, unit, note):
        return note in self.touches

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


def led(li, unit, note):
    """Dernière valeur envoyée à la LED ``note``, ou None."""
    for m in reversed(li.sent[unit]):
        if len(m) == 3 and m[0] == 0x90 and m[1] == note:
            return m[2]
    return None


def main():
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=lambda *a: None)
    a = Essai("a", "AAA", {0x10, 0x5E})
    b = Essai("b", "BBB", set())
    core.ajouter(a)
    core.ajouter(b)
    tourner(core)

    # touche assignée : allumée à l'appui, rendue à l'état du mode (éteinte) au relâchement
    li.sent = [[], []]
    core.poster("in", MAIN, 0x90, 0x5E, 127, 0)
    tourner(core)
    assert led(li, MAIN, 0x5E) == ON, "PLAY allumé pendant l'appui"
    core.poster("in", MAIN, 0x90, 0x5E, 0, 0)
    tourner(core)
    assert led(li, MAIN, 0x5E) == OFF, "PLAY rendu au mode (éteint)"

    # le mode change la LED pendant l'appui : retenue, puis envoyée au relâchement
    core.poster("in", MAIN, 0x90, 0x10, 127, 0)
    tourner(core)
    a.ecrire(MAIN, (0x90, 0x10, 0))                        # le mode l'éteint pendant l'appui
    tourner(core)
    assert led(li, MAIN, 0x10) == ON, "reste allumée tant qu'elle est tenue"
    a.ecrire(MAIN, (0x90, 0x10, 127))                      # … puis la rallume (ex. GO : exécuteur à fond)
    core.poster("in", MAIN, 0x90, 0x10, 0, 0)
    tourner(core)
    assert led(li, MAIN, 0x10) == ON, "état du mode au relâchement (allumée)"
    assert (MAIN, 0x90, 0x10, 127) in a.recu and (MAIN, 0x90, 0x10, 0) in a.recu, "touche toujours donnée au mode"

    # touche non assignée : rien
    li.sent = [[], []]
    core.poster("in", MAIN, 0x90, 0x51, 127, 0)
    tourner(core)
    assert led(li, MAIN, 0x51) is None, "touche non assignée : pas de LED"
    core.poster("in", MAIN, 0x90, 0x51, 0, 0)

    # SHIFT + DISPLAY : allumées pendant l'appui (même pendant la bascule), puis l'état du nouveau mode
    li.sent = [[], []]
    core.poster("in", MAIN, 0x90, 0x46, 127, 0)
    tourner(core)
    assert led(li, MAIN, 0x46) == ON, "SHIFT allumé"
    core.poster("in", MAIN, 0x90, 0x34, 127, 0)
    tourner(core)
    assert core.bascule is not None and led(li, MAIN, 0x34) == ON, "DISPLAY allumé, bascule partie"
    b.images[MAIN].apply(bytes((0x90, 0x34, 127)))        # le nouveau mode a DISPLAY allumé (ex. Reaper devant)
    tourner(core, 0.15)                                    # moteurs : image complète redessinée
    assert core.bascule is not None and core.bascule["phase"] == "moteurs"
    assert led(li, MAIN, 0x46) == ON, "SHIFT encore tenu : toujours allumé après l'image complète"
    core.poster("in", MAIN, 0x90, 0x46, 0, 0)
    core.poster("in", MAIN, 0x90, 0x34, 0, 0)
    tourner(core)
    assert led(li, MAIN, 0x46) == OFF and led(li, MAIN, 0x34) == ON, "relâchées : état du mode B"
    tourner(core, 0.4)
    assert core.bascule is None and core.actif == "b"

    # SHIFT de l'Extender n'est pas celui du cœur
    li.sent = [[], []]
    core.poster("in", EXT, 0x90, 0x46, 127, 0)
    tourner(core)
    assert led(li, EXT, 0x46) is None
    core.poster("in", EXT, 0x90, 0x46, 0, 0)

    # déconnexion pendant l'appui : oubliée
    core.poster("in", MAIN, 0x90, 0x46, 127, 0)
    tourner(core)
    assert 0x46 in core.allumees[MAIN]
    li.ok[MAIN] = False
    li.verifier(core)
    tourner(core)
    assert not core.allumees[MAIN]

    # touches du mode LV1 (XTouch-LV1) : tranches sur les deux unités, le reste sur la principale
    lv1 = ModeLV1("127.0.0.1", 1)
    lv1.core = core
    assert lv1.assignee(EXT, 0x18) and lv1.assignee(MAIN, 0x32) and lv1.assignee(MAIN, 0x36)
    assert not lv1.assignee(EXT, 0x32) and not lv1.assignee(MAIN, 0x2B) and not lv1.assignee(MAIN, 0x51)
    # touches du mode Lumière : tranches seulement si elles ont un executor ; transport et BANK sur la principale
    from sb.mode_lumiere import ModeLumiere
    core2 = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], LiaisonFausse(2), log=lambda *a: None)
    lum = ModeLumiere(log=lambda *a: None)
    core2.ajouter(lum)
    n = lum._n(MAIN, 0)
    assert n is not None and not lum.assignee(MAIN, 0x10), "pas d'executor : MUTE 1 non assignée"
    lum.execs[n] = {"id": 7}
    assert lum.assignee(MAIN, 0x10) and lum.assignee(MAIN, 0x18) and not lum.assignee(MAIN, 0x11)
    assert lum.assignee(MAIN, 0x5E) and lum.assignee(MAIN, 0x2E) and not lum.assignee(EXT, 0x5E)
    assert not lum.assignee(MAIN, 0x32), "FLIP ne sert pas en Lumière"
    print("test_led_appui : OK")


if __name__ == "__main__":
    main()
