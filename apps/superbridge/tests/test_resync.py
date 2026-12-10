"""Réinitialisation (« resync », 0.3.9, demande de Joseph du 2026-12-02) : SHIFT + SMPTE/BEATS ou l'action Resync
refont la séquence de la bascule vers le mode affiché : gel, doigts, relecture de la source, image complète
(écrans, LED, moteurs), compte à rebours ; sans changer de mode ni ramener sa fenêtre devant.

  py -I tests/test_resync.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur  # noqa: E402
from sb.bandeau import SignalLumiere  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402

coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.GARDE = 0.3, 0.3, (0.05, 0.1), 0.6
coeur.DECOMPTE, coeur.PRET_SECS = 0.3, 0.05
coeur.RAFRAICHIR = 99.0
MAIN, EXT = 0, 1
SHIFT, DISPLAY, SMPTE = 0x46, 0x34, 0x35


class Enregistreur(Mode):
    def __init__(self, nom, titre):
        super().__init__()
        self.nom, self.titre, self.recu, self.preparations = nom, titre, [], 0

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))

    def preparer(self, now):
        self.preparations += 1

    def assignee(self, unit, note):
        return note == SMPTE                              # comme XTouch-LV1 (SMPTE = timecode / heure)


def tourner(core, secs=0.0, n=3):
    fin = time.monotonic() + secs
    while True:
        for _ in range(n):
            core.step(timeout=0)
        if time.monotonic() >= fin:
            return
        time.sleep(0.005)


def lcd(msgs, off):
    for m in reversed(msgs):
        if m[0] == 0xF0 and m[5] == 0x12 and m[6] == off:
            return bytes(m[7:-1]).decode("ascii")
    return None


def monter():
    lignes, devant = [], []
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    a, b = Enregistreur("a", "AAA"), Enregistreur("b", "BBB")
    core.ajouter(a, actif=True)
    core.ajouter(b)
    core.apres_bascule = devant.append
    tourner(core)
    return core, li, a, b, lignes, devant


def resync_par_la_surface():
    core, li, a, b, lignes, devant = monter()
    a.ecrire(EXT, (0xE0 | 4, 0x00, 0x20))                 # état du mode : fader 5 de l'Extender, LED MUTE 1
    a.ecrire(MAIN, (0x90, 0x10, 0x7F))
    tourner(core)
    core.rappels.clear()                                  # rattrapages de cet ordre : hors du compte plus bas
    li.sent = [[], []]

    # SMPTE seul : au mode (XTouch-LV1 s'en sert), pas de resync
    core.poster("in", MAIN, 0x90, SMPTE, 127, 0)
    core.poster("in", MAIN, 0x90, SMPTE, 0, 0)
    tourner(core)
    assert core.bascule is None and (MAIN, 0x90, SMPTE, 127) in a.recu, a.recu
    a.recu.clear()

    # SHIFT + SMPTE : resync du mode affiché, gel, « RESYNC... »
    core.poster("in", MAIN, 0x90, SHIFT, 127, 0)
    core.poster("in", MAIN, 0x90, SMPTE, 127, 0)
    core.poster("in", EXT, 0x90, 0x6C, 127, 0)           # doigt sur le fader 5 de l'Extender
    tourner(core)
    assert core.actif == "a" and core.bascule is not None and core.bascule["resync"], core.bascule
    assert devant == [], "pas de fenêtre ramenée devant"
    assert "RESYNC - RELEASE THE FADERS" in lcd(li.sent[MAIN], 56), lcd(li.sent[MAIN], 56)
    assert ">> AAA <<" in lcd(li.sent[MAIN], 0)
    assert core.surface.get("resync") is True and core.surface["mode"] == "a"
    assert (MAIN, 0x90, SHIFT, 0) in a.recu, "SHIFT relâché dans le mode"
    assert (MAIN, 0x90, SMPTE, 127) not in a.recu, "SMPTE tenu avec SHIFT : à personne"
    assert bytes((0x90, SMPTE, 0x7F)) in li.sent[MAIN], "LED SMPTE allumée pendant l'appui"
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x60, 0)     # geste pendant le gel : à personne
    tourner(core, 0.05)
    assert a.preparations == 0

    # doigts levés -> relecture de la source, image complète, rebours, ouverture
    n = li.sent[EXT].count(bytes((0xE0 | 4, 0x00, 0x20)))
    core.poster("in", EXT, 0x90, 0x6C, 0, 0)
    core.poster("in", MAIN, 0x90, SMPTE, 0, 0)
    core.poster("in", MAIN, 0x90, SHIFT, 0, 0)
    tourner(core, 0.05)
    assert a.preparations == 1, "le mode relit sa source"
    assert core.bascule["phase"] == "moteurs"
    assert "DON'T TOUCH - READY IN" in lcd(li.sent[MAIN], 56)
    tourner(core, 0.4)
    assert core.bascule is None and core.actif == "a"
    k = li.sent[EXT].count(bytes((0xE0 | 4, 0x00, 0x20))) - n
    assert k == 3, "moteurs : image complète + 2 renvois (%d) %s" % (k, core.rappels)
    assert bytes((0x90, 0x10, 0x7F)) in li.sent[MAIN], "LED du mode renvoyée"
    assert any(m[0] == 0xF0 and m[5] == 0x12 and m[6] == 56 and b"READY - GO" in m for m in li.sent[MAIN])
    assert a.recu == [(MAIN, 0x90, SHIFT, 127), (MAIN, 0x90, SHIFT, 0)], "rien d'autre au mode : %s" % a.recu
    assert any(l.startswith("Resync AAA : prête") for l in lignes), lignes
    assert core.surface == {"mode": "a", "n": None, "phase": "pret"}, core.surface
    assert b.preparations == 0 and devant == []

    # après : la surface répond à nouveau au mode
    core.poster("in", MAIN, 0x90, 0x10, 127, 0)
    tourner(core)
    assert (MAIN, 0x90, 0x10, 127) in a.recu

    # SHIFT + DISPLAY bascule toujours
    core.poster("in", MAIN, 0x90, 0x10, 0, 0)
    core.poster("in", MAIN, 0x90, SHIFT, 127, 0)
    core.poster("in", MAIN, 0x90, DISPLAY, 127, 0)
    tourner(core)
    assert core.actif == "b" and not core.bascule["resync"] and devant == ["b"]
    print("ok : resync par SHIFT + SMPTE/BEATS")


def resync_par_commande():
    core, li, a, b, lignes, devant = monter()
    core.demander_resync()
    tourner(core)
    assert core.actif == "a" and core.bascule and core.bascule["resync"]
    core.demander_resync()                                # déjà en cours : ignoré
    core.demander_bascule("b")                            # idem pour une bascule
    tourner(core, 0.5)
    assert core.bascule is None and core.actif == "a" and a.preparations == 1
    assert sum(1 for l in lignes if l.startswith("Resync AAA : surface gelée")) == 1, lignes
    # Extender : SHIFT + SMPTE n'y fait rien (comme SHIFT + DISPLAY)
    core.poster("in", EXT, 0x90, SHIFT, 127, 0)
    core.poster("in", EXT, 0x90, SMPTE, 127, 0)
    tourner(core)
    assert core.bascule is None
    print("ok : resync par l'action (SuperHub / icône)")


def bandeau_resync():
    s = SignalLumiere()
    assert s.texte({"mode": "lumiere", "phase": "bascule", "n": None, "resync": True}, 0)[0] == "LIGHTS  -  RESYNC"
    assert s.texte({"mode": "lumiere", "phase": "bascule", "n": None}, 0)[0] == "LIGHTS  -  SWITCHING"
    assert s.texte({"mode": "lumiere", "phase": "rebours", "n": 2, "resync": True}, 0)[0] == "LIGHTS  -  DON'T TOUCH  -  2"
    print("ok : bandeau sur QLC+ (RESYNC)")


if __name__ == "__main__":
    resync_par_la_surface()
    resync_par_commande()
    bandeau_resync()
