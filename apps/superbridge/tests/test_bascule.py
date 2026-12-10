"""Bascule lente : gel, attente des doigts, recalcul, image complète + 2e envoi des moteurs, ouverture ; garde moteur ;
relecture de QLC+ à la bascule vers Lumière.

  py -I tests/test_bascule.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_qlc import FauxQlc  # noqa: E402
from sb import coeur, qlc  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402
from sb.mode_lumiere import ModeLumiere  # noqa: E402

coeur.MAX_MAINS, coeur.MAX_RECALCUL, coeur.MOTEURS, coeur.GARDE = 0.3, 0.3, (0.05, 0.1), 0.6
coeur.DECOMPTE, coeur.PRET_SECS = 0.3, 0.05
coeur.RAFRAICHIR = 99.0
MAIN, EXT = 0, 1


class Enregistreur(Mode):
    def __init__(self, nom, titre):
        super().__init__()
        self.nom, self.titre, self.recu = nom, titre, []
        self.a_pret, self.preparations = True, 0

    def entree(self, unit, st, d1, d2, now):
        self.recu.append((unit, st, d1, d2))
        if st & 0xF0 == 0xE0:
            self.ecrire(unit, (st, d1, d2))

    def preparer(self, now):
        self.preparations += 1

    def pret(self, now):
        return self.a_pret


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


def coeur_seul():
    lignes = []
    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    a, b = Enregistreur("a", "AAA"), Enregistreur("b", "BBB")
    core.ajouter(a)
    core.ajouter(b)
    tourner(core)
    b.images[EXT].apply(bytes((0xE0 | 4, 0x00, 0x20)))
    b.images[MAIN].apply(bytes((0x90, 0x10, 127)))

    # 1. gel : rien ne passe pendant la bascule, ni fader, ni touche, ni encodeur ; l'écran l'annonce
    li.sent = [[], []]
    core.poster("in", MAIN, 0x90, 0x46, 127, 0)          # SHIFT + DISPLAY
    core.poster("in", MAIN, 0x90, 0x34, 127, 0)
    core.poster("in", EXT, 0x90, 0x6C, 127, 0)           # doigt sur le fader 5 de l'Extender
    tourner(core)
    assert core.actif == "b" and core.bascule is not None
    assert "SWITCHING - RELEASE THE FADERS" in lcd(li.sent[MAIN], 56), lcd(li.sent[MAIN], 56)
    assert (MAIN, 0x90, 0x46, 0) in a.recu, "SHIFT relâché dans A"
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x60, 0)
    core.poster("in", MAIN, 0x90, 0x10, 127, 0)
    core.poster("in", MAIN, 0xB0, 0x3C, 0x01, 0)
    tourner(core, 0.1)
    assert b.recu == [], b.recu
    assert not [m for m in li.sent[EXT] if m[0] & 0xF0 == 0xE0], "pas de moteur tant que les doigts sont posés"
    assert b.preparations == 0, "recalcul après les mains"

    # 2. mains levées -> recalcul ; le mode n'est pas prêt : on attend
    b.a_pret = False
    core.poster("in", EXT, 0x90, 0x6C, 0, 0)
    core.poster("in", MAIN, 0x90, 0x10, 0, 0)
    core.poster("in", MAIN, 0x90, 0x46, 0, 0)
    core.poster("in", MAIN, 0x90, 0x34, 0, 0)
    tourner(core, 0.05)
    assert b.preparations == 1 and core.bascule["phase"] == "recalcul"
    assert "RESCAN - DON'T TOUCH" in lcd(li.sent[MAIN], 56), lcd(li.sent[MAIN], 56)
    b.a_pret = True

    # 3. moteurs + compte à rebours sur l'écran et le grand afficheur : 3, 2, 1
    tourner(core, 0.02)
    assert core.bascule["phase"] == "moteurs"
    assert "DON'T TOUCH - READY IN 3" in lcd(li.sent[MAIN], 56), lcd(li.sent[MAIN], 56)
    assert "DON'T TOUCH - READY IN 3" in lcd(li.sent[EXT], 56), "aussi sur l'Extender"
    assert bytes((0xB0, 0x4A, 0x33)) in li.sent[MAIN], "3 sur le grand afficheur"
    tourner(core, 0.15)
    assert "READY IN 1" in lcd(li.sent[MAIN], 56) or "READY IN 2" in lcd(li.sent[MAIN], 56)

    # doigt posé pendant le rebours : on attend qu'il se lève, puis on recommence (moteurs + rebours)
    n_moteur = li.sent[EXT].count(bytes((0xE0 | 4, 0x00, 0x20)))
    core.poster("in", EXT, 0x90, 0x6C, 127, 0)
    tourner(core, 0.02)
    assert core.bascule["phase"] == "mains", core.bascule
    assert "RELEASE THE FADERS" in lcd(li.sent[MAIN], 56)
    assert any("pendant le compte à rebours" in l for l in lignes), lignes
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x70, 0)
    core.poster("in", EXT, 0x90, 0x6C, 0, 0)
    tourner(core, 0.02)
    assert core.bascule["phase"] == "moteurs" and b.preparations == 1, "pas de 2e recalcul"
    assert "READY IN 3" in lcd(li.sent[MAIN], 56), "rebours recommencé"

    # 4. ouverture : « READY - GO », grand afficheur rendu au mode, puis l'écran du mode
    tourner(core, 0.32)
    assert core.bascule is None, core.bascule
    assert li.sent[EXT].count(bytes((0xE0 | 4, 0x00, 0x20))) - n_moteur == 3, "image + 2 renvois, refaits"
    assert "READY - GO" in lcd(li.sent[MAIN], 56)
    assert li.sent[MAIN][-1:] != [] and bytes((0xB0, 0x4A, 0x20)) in li.sent[MAIN], "grand afficheur rendu"
    tourner(core, 0.08)
    assert bytes((0x90, 0x10, 127)) in li.sent[MAIN], "LED de B"
    assert lcd(li.sent[MAIN], 56) == " " * 56, "écran de B après la bannière"
    assert any("prête" in l for l in lignes), lignes
    assert b.recu == [], "rien d'avant l'ouverture, pas même les relâchements : %s" % b.recu

    # 5. garde moteur : fader non touché juste après un ordre moteur -> ignoré ; touché -> donné
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x22, 0)
    tourner(core)
    assert b.recu == [], b.recu
    core.poster("in", EXT, 0x90, 0x6C, 127, 0)
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x24, 0)
    core.poster("in", EXT, 0x90, 0x6C, 0, 0)
    tourner(core)
    assert (EXT, 0xE4, 0x00, 0x24) in b.recu, b.recu
    time.sleep(0.25)
    tourner(core, 0.5)
    assert any("ignorées (garde moteur)" in l for l in lignes), lignes
    b.recu.clear()
    time.sleep(coeur.GARDE + 0.05)
    core.poster("in", EXT, 0xE0 | 4, 0x00, 0x30, 0)      # bien après : geste sans toucher (ongle) accepté
    tourner(core)
    assert (EXT, 0xE4, 0x00, 0x30) in b.recu, b.recu

    # 6. doigt resté posé au-delà de MAX_MAINS : bascule faite, fader muet jusqu'au relâchement
    a.recu.clear()
    a.images[EXT].apply(bytes((0xE0 | 1, 0x00, 0x11)))
    core.poster("in", EXT, 0x90, 0x69, 127, 0)
    core.poster("in", MAIN, 0x90, 0x46, 127, 0)
    core.poster("in", MAIN, 0x90, 0x34, 127, 0)
    core.poster("in", MAIN, 0x90, 0x46, 0, 0)
    core.poster("in", MAIN, 0x90, 0x34, 0, 0)
    tourner(core, 0.8)
    assert core.bascule is None and core.actif == "a"
    assert 1 in core.muets[EXT] and any("encore touché" in l for l in lignes), lignes
    li.sent = [[], []]
    core.poster("in", EXT, 0xE0 | 1, 0x00, 0x50, 0)
    core.poster("in", EXT, 0x90, 0x69, 0, 0)
    tourner(core)
    assert a.recu == [], a.recu
    assert bytes((0xE0 | 1, 0x00, 0x11)) in li.sent[EXT], "moteur ramené"

    # 7. bascule demandée pendant une bascule : ignorée
    core.demander_bascule("b")
    tourner(core)
    core.demander_bascule("a")
    tourner(core)
    assert core.actif == "b"
    tourner(core, 0.5)
    assert core.actif == "b" and core.bascule is None
    print("test_bascule (cœur) : OK")


def lumiere_relue():
    """Bascule vers Lumière : QLC+ relu (valeur changée sans message WebSocket) avant que les moteurs partent."""
    fq = FauxQlc()
    li = LiaisonFausse(2)
    lignes = []
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes.append(" ".join(map(str, a))))
    lum = ModeLumiere(ext_a_gauche=True, lien=qlc.LienQlc("127.0.0.1", fq.port, log=lambda *a: None),
                      log=lambda *a: lignes.append(" ".join(map(str, a))))
    autre = Enregistreur("lv1", "LV1")
    core.ajouter(lum)
    core.ajouter(autre)
    lum.demarrer()
    try:
        fin = time.monotonic() + 3
        while not lum.en_ligne and time.monotonic() < fin:
            tourner(core, 0.02)
        assert lum.en_ligne
        core.basculer("lv1", time.monotonic())
        tourner(core, 0.3)
        assert core.bascule is None
        fq.vc["pages"][0]["children"][0]["children"][2]["value"] = 255   # Exec 3 à fond, sans message
        li.sent = [[], []]
        core.basculer("lumiere", time.monotonic())
        fin = time.monotonic() + 2
        while core.bascule is not None and time.monotonic() < fin:
            tourner(core, 0.01)
        assert core.bascule is None
        assert any("relu pour la bascule" in l for l in lignes), lignes
        assert bytes((0xE0 | 2, 0x7F, 0x7F)) in li.sent[EXT], "moteur de l'Exec 3 à la valeur relue"
    finally:
        lum.arreter()
        fq.fermer()
    print("test_bascule (Lumière relue) : OK")


if __name__ == "__main__":
    coeur_seul()
    lumiere_relue()
