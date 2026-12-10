"""Paquets perdus (Wi-Fi) : rattrapage des ordres moteur, rafraîchissement des faders, pertes notées au journal.

  py -I tests/test_renvois.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402

coeur.RAPPELS, coeur.RAFRAICHIR, coeur.CALME_GESTE, coeur.PERTES = (0.03, 0.06), 99.0, 0.1, 0.05
MAIN, EXT = 0, 1


class Enregistreur(Mode):
    nom, titre = "rec", "REC"

    def __init__(self):
        super().__init__()
        self.recu = []

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))
        if st & 0xF0 == 0xE0:
            self.ecrire(unit, (st, d1, d2))


class LiaisonComptee(LiaisonFausse):
    def __init__(self, n):
        super().__init__(n)
        self.perdus = 0

    def status(self):
        return [{"name": "X-TOUCH", "lost": self.perdus, "late": 0}, {"name": "X-TOUCH-EXT", "lost": 0, "late": 0}]


def tourner(core, secs=0.0):
    fin = time.monotonic() + secs
    while True:
        for _ in range(3):
            core.step(timeout=0)
        if time.monotonic() >= fin:
            return
        time.sleep(0.005)


def main():
    lignes = []
    li = LiaisonComptee(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    rec = Enregistreur()
    core.ajouter(rec)
    tourner(core)
    pos = bytes((0xE0 | 3, 0x00, 0x30))

    # 1. rattrapage : un ordre moteur du mode (ex. changement de couche) est renvoyé deux fois
    li.sent = [[], []]
    rec.ecrire(EXT, pos)
    tourner(core, 0.1)
    assert li.sent[EXT].count(pos) == 3, li.sent[EXT]
    tourner(core, 0.1)
    assert li.sent[EXT].count(pos) == 3, "pas plus de deux renvois"

    # ordres rapprochés (geste) : les renvois partent après le dernier, avec sa position
    li.sent = [[], []]
    for v in range(0x31, 0x36):
        rec.ecrire(EXT, (0xE0 | 3, 0x00, v))
        tourner(core, 0.01)
    tourner(core, 0.1)
    assert li.sent[EXT].count(bytes((0xE0 | 3, 0x00, 0x35))) == 3, li.sent[EXT]

    # sous le doigt : pas de renvoi
    li.sent = [[], []]
    core.poster("in", EXT, 0x90, 0x6B, 127, 0)
    tourner(core)
    rec.ecrire(EXT, (0xE0 | 3, 0x00, 0x40))
    tourner(core, 0.1)
    assert li.sent[EXT].count(bytes((0xE0 | 3, 0x00, 0x40))) == 1, li.sent[EXT]
    core.poster("in", EXT, 0x90, 0x6B, 0, 0)
    tourner(core)

    # 2. renvois : pas comptés pour la garde moteur (un geste à l'ongle reste possible après)
    assert core.mesure.toucher_vu
    m = core.mesure.moteur.get((EXT, 3))
    assert m is not None and m[1] == 0x40 << 7, m

    # 3. rafraîchissement : rien tant qu'aucune perte n'a été vue (0.6.2 : moteurs au calme sur un réseau propre)
    rec.images[MAIN].apply(bytes((0xE0 | 8, 0x00, 0x50)))
    assert core.t_perte_vue is None
    coeur.RAFRAICHIR = 0.0
    li.sent = [[], []]
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert not [m for u in (MAIN, EXT) for m in li.sent[u] if m[0] & 0xF0 == 0xE0], "réseau propre : pas rafraîchi"

    # perte vue : tous les faders, sauf ceux bougés depuis moins de CALME_GESTE
    core.t_perte_vue = time.monotonic()
    core.geste[(MAIN, 8)] = time.monotonic()
    coeur.RAFRAICHIR = 0.0
    li.sent = [[], []]
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert bytes((0xE0 | 3, 0x00, 0x40)) in li.sent[EXT], li.sent[EXT]
    assert bytes((0xE8, 0x00, 0x50)) not in li.sent[MAIN], "master bougé à l'instant : pas rafraîchi"
    time.sleep(0.12)
    coeur.RAFRAICHIR = 0.0
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert bytes((0xE8, 0x00, 0x50)) in li.sent[MAIN], li.sent[MAIN]

    # 3 bis. surface en USB : ni rattrapage ni rafraîchissement (chaque renvoi fait claquer le moteur)
    core.units[EXT].usb = True
    li.sent = [[], []]
    rec.ecrire(EXT, (0xE0 | 2, 0x00, 0x22))
    tourner(core, 0.1)
    assert li.sent[EXT].count(bytes((0xE0 | 2, 0x00, 0x22))) == 1, "USB : envoyé une fois, pas renvoyé"
    coeur.RAFRAICHIR = 0.0
    li.sent = [[], []]
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert not [m for m in li.sent[EXT] if m[0] & 0xF0 == 0xE0], "USB : pas rafraîchi : %s" % li.sent[EXT]
    assert bytes((0xE8, 0x00, 0x50)) in li.sent[MAIN], "la X-Touch en réseau reste rafraîchie"
    core.units[EXT].usb = False

    # 3 ter. perte trop ancienne (plus de FENETRE_PERTES s) : plus de rafraîchissement
    core.t_perte_vue = time.monotonic() - coeur.FENETRE_PERTES - 1
    coeur.RAFRAICHIR = 0.0
    li.sent = [[], []]
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert not [m for u in (MAIN, EXT) for m in li.sent[u] if m[0] & 0xF0 == 0xE0], "perte ancienne : pas rafraîchi"

    # 4. paquets perdus notés au journal, et le rafraîchissement reprend
    li.perdus = 4
    tourner(core, 0.1)
    assert any("4 paquet(s) perdu(s)" in l and "X-TOUCH" in l for l in lignes), lignes
    assert any("rafraîchies" in l for l in lignes), lignes
    assert time.monotonic() - core.t_perte_vue < 1.0
    coeur.RAFRAICHIR = 0.0
    li.sent = [[], []]
    tourner(core)
    coeur.RAFRAICHIR = 99.0
    assert bytes((0xE0 | 3, 0x00, 0x40)) in li.sent[EXT], "perte vue sur la X-Touch : l'Extender aussi rafraîchi"
    n = len(lignes)
    tourner(core, 0.1)
    assert not [l for l in lignes[n:] if "perdu" in l], "noté une seule fois"
    print("test_renvois : OK")


if __name__ == "__main__":
    main()
