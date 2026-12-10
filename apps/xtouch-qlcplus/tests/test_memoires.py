"""Mémoires motorisées et banks (F1-F8, SAVE, ◄ CHANNEL ►) contre un faux QLC+ : enregistrer la position des faders
d'executors (toutes les pages), rappeler en fondu (QLC+ et moteurs), fader touché laissé à la main, banks, fichier
(dossier temporaire : jamais les vraies mémoires de Joseph), QLC+ perdu.

  py -I tests/test_memoires.py
"""
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_qlc import FauxQlc  # noqa: E402
from xq import memoires, qlc  # noqa: E402
from xq.hote import Hote  # noqa: E402
from xq.mode_lumiere import ModeLumiere  # noqa: E402
from xtouch_mode import Unit  # noqa: E402

qlc.POLL = 0.2
F1, SAVE, CH_L, CH_R = 0x36, 0x50, 0x30, 0x31
MAIN, EXT = 0, 1


def lcd(core, u, off):
    return bytes(core.modes["lumiere"].images[u].lcd[off:off + 56]).decode("ascii")


def test_banque(dossier):
    chemin = os.path.join(dossier, "sous", "mem.json")
    b = memoires.Banque(chemin)
    b.poser(2, 3, {101: 10, 200: 255}, {101: "Exec 2"})
    b2 = memoires.Banque(chemin)
    assert b2.lire(2, 3)["faders"] == {101: 10, 200: 255} and b2.lire(2, 3)["noms"] == {101: "Exec 2"}, b2.banks
    assert b2.occupees(2) == {3} and b2.plus_loin(1) and not b2.plus_loin(2)
    abime = os.path.join(dossier, "abime.json")
    with open(abime, "w") as f:
        f.write("{pas du json")
    b3 = memoires.Banque(abime)
    b3.poser(1, 1, {1: 1})                                # pas écrit : le fichier illisible reste tel quel
    assert open(abime).read() == "{pas du json"


def test_notif():
    from xq import notif
    assert notif.genre("RECALL 1.2 - next 1.3") == "ok" and notif.genre("STORED 1.1 (17 faders)") == "ok"
    assert notif.genre("MEMORY 2.1 EMPTY - SAVE + key to store") == "attention"
    assert notif.genre("QLC+ OFFLINE - nothing done") == "attention" and notif.genre("BANK 2") == "info"
    z = notif.zone_travail()
    assert z is None or (z[2] > z[0] and z[3] > z[1]), z


def main():
    test_notif()
    dossier = tempfile.mkdtemp(prefix="xq_mem_")
    try:
        test_banque(dossier)
        essai(dossier)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    print("test_memoires : OK")


def essai(dossier):
    fq = FauxQlc()
    sent = [[], []]
    core = Hote(units=[Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], actif="lumiere",
                sortie=lambda u, m: sent[u].append(m), log=lambda *a: None)
    chemin = os.path.join(dossier, "memoires.json")
    lum = ModeLumiere(ext_a_gauche=True, lien=qlc.LienQlc("127.0.0.1", fq.port, log=lambda *a: None),
                      banque=memoires.Banque(chemin), fondu=0.4)
    core.ajouter(lum)
    lum.demarrer()

    def attendre(cond, secs=3.0):
        t = time.time() + secs
        while time.time() < t:
            core.step(timeout=0.01)
            if cond():
                return True
        return False

    def touche(note, appui=True, u=MAIN):
        core.poster("in", u, 0x90, note, 127 if appui else 0, 0)

    def appuyer(note):
        touche(note)
        touche(note, False)

    def led(note):
        return lum.images[MAIN].leds.get(note, 0)

    def moteur(u, ch):
        f = lum.images[u].faders.get(ch)
        return None if f is None else round((f[0] | f[1] << 7) * 255 / 16383)

    def fader(u, ch, v):                                  # fader physique déplacé
        v14 = round(v * 16383 / 255)
        core.poster("in", u, 0xE0 | ch, v14 & 0x7F, v14 >> 7, 0)

    def stocker(n):
        touche(SAVE)
        appuyer(F1 + n - 1)
        touche(SAVE, False)

    try:
        assert attendre(lambda: lum.en_ligne), "QLC+ joint"
        for n in (F1, F1 + 7, SAVE, CH_L, CH_R):
            assert lum.assignee(MAIN, n), "touche %02X assignée (LED tenue par Switch)" % n
        assert not lum.assignee(EXT, F1), "pas sur l'Extender"
        f = lum._faders_exec()
        assert set(f) == set(range(100, 116)) | {200}, "16 faders page 1 + 1 page 2, pas le fader hors frame : %s" % f

        # mémoire vide
        appuyer(F1)
        assert attendre(lambda: "EMPTY" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)

        # 1.1 : Exec 1 (Extender, tranche 1) à fond, Exec 9 (X-Touch, tranche 1) à 100 ; page 2 à 77 (vc.json)
        fader(EXT, 0, 255)
        fader(MAIN, 0, 100)
        assert attendre(lambda: fq.valeurs.get(100) == 255 and fq.valeurs.get(108) == 100), fq.valeurs
        stocker(1)
        assert attendre(lambda: lum.mem.banque.lire(1, 1)), "mémoire 1.1 enregistrée"
        m = lum.mem.banque.lire(1, 1)
        assert m["faders"][100] == 255 and m["faders"][108] == 100 and m["faders"][200] == 77, m
        assert m["noms"][100] == "Exec 1"
        assert attendre(lambda: "STORED 1.1 (17 faders)" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert json.load(open(chemin))["banks"]["1"]["1"]["faders"]["100"] == 255, "écrit sur disque"
        assert not led(F1), "enregistrer ne change pas la mémoire en cours (comme Store sur grandMA)"

        # 1.2 : tout à 0 sauf Exec 2 à 200
        fader(EXT, 0, 0)
        fader(MAIN, 0, 0)
        fader(EXT, 1, 200)
        assert attendre(lambda: fq.valeurs.get(100) == 0 and fq.valeurs.get(101) == 200), fq.valeurs
        stocker(2)
        assert attendre(lambda: lum.mem.banque.lire(1, 2))

        # rappel 1.1 en fondu (0,4 s) : QLC+ et moteurs
        fq.recu.clear()
        appuyer(F1)
        assert attendre(lambda: 0 < fq.valeurs.get(100, 0) < 255, 0.5), "intermédiaire : %s" % fq.valeurs.get(100)
        assert attendre(lambda: fq.valeurs.get(100) == 255 and fq.valeurs.get(101) == 0 and fq.valeurs.get(108) == 100)
        assert attendre(lambda: moteur(EXT, 0) == 255 and moteur(MAIN, 0) == 100 and moteur(EXT, 1) == 0), \
            (moteur(EXT, 0), moteur(MAIN, 0), moteur(EXT, 1))
        assert attendre(lambda: "RECALL 1.1" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert led(F1) and not led(F1 + 1) and "last memory 1.1" in lum.etat(), lum.etat()
        n_envois = sum(1 for t in fq.recu if t.startswith("100|"))
        assert n_envois < 25, "débit limité : %d envois pour un fondu de 0,4 s" % n_envois

        # fader tenu pendant le fondu : laissé à la main
        core.poster("in", EXT, 0x90, 0x68, 127, 0)            # doigt sur Exec 1
        appuyer(F1 + 1)
        assert attendre(lambda: fq.valeurs.get(101) == 200), "Exec 2 va à 200"
        assert fq.valeurs.get(100) == 255, "Exec 1 sous le doigt : pas touché par le fondu"
        core.poster("in", EXT, 0x90, 0x68, 0, 0)

        # F tenu + molette : fondu de la mémoire (0,4 s par défaut ici) ; gardé au réenregistrement
        assert [memoires.pas_fondu(2.9, 1), memoires.pas_fondu(3.0, 1), memoires.pas_fondu(3.0, -1),
                memoires.pas_fondu(10.0, 1), memoires.pas_fondu(0.0, -1)] == [3.0, 3.5, 2.9, 11.0, 0.0]
        touche(F1)
        for _ in range(3):
            core.poster("in", MAIN, 0xB0, 0x3C, 0x01, 0)       # molette, un cran horaire
        core.poster("in", MAIN, 0xB0, 0x3C, 0x41, 0)           # un cran anti-horaire
        touche(F1, False)
        assert attendre(lambda: lum.mem.banque.lire(1, 1)["fondu"] == 0.6), lum.mem.banque.lire(1, 1)
        assert attendre(lambda: "MEMORY 1.1 FADE 0.6 s" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert lum.curseur is None, "la molette n'a pas visé de cue"
        stocker(1)
        assert attendre(lambda: "STORED 1.1" in lcd(core, MAIN, 56))
        assert lum.mem.banque.lire(1, 1)["fondu"] == 0.6, "fondu gardé"
        assert json.load(open(chemin))["banks"]["1"]["1"]["fondu"] == 0.6
        appuyer(F1)
        assert attendre(lambda: "RECALL 1.1 (fade 0.6 s)" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert memoires.Banque(chemin).lire(1, 1)["fondu"] == 0.6 and memoires.Banque(chemin).lire(1, 2)["fondu"] is None

        # banks
        assert attendre(lambda: not led(CH_L) and not led(CH_R)), "bank 1, rien plus loin"
        appuyer(CH_R)
        assert attendre(lambda: lum.mem.bank == 2 and led(CH_L)), "bank 2"
        assert attendre(lambda: "BANK 2" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert lum.images[MAIN].cc.get(0x40 + 7) == ord("2"), "bank 2 sur les 3 chiffres de gauche du timecode"
        assert not led(F1 + 1), "LED : mémoire 1.2, pas 2.2"
        stocker(5)
        assert attendre(lambda: lum.mem.banque.lire(2, 5)), "mémoire 2.5"
        appuyer(F1)
        assert attendre(lambda: "EMPTY" in lcd(core, MAIN, 56)), "2.1 vide : " + lcd(core, MAIN, 56)
        appuyer(CH_L)
        assert attendre(lambda: lum.mem.bank == 1 and led(CH_R)), "une mémoire plus loin (bank 2)"
        appuyer(CH_L)
        assert attendre(lambda: lum.mem.bank == 1), "pas de bank 0"

        # séquence façon grandMA : PLAY = GO, REW = GO-, FF = GO sans fondu, STOP, molette = mémoire visée
        PLAY, REW, FF, STOP = 0x5E, 0x5B, 0x5C, 0x5D
        assert lum.mem.ordre() == [(1, 1), (1, 2), (2, 5)], lum.mem.ordre()
        assert lum.mem.dernier == (1, 1), lum.mem.dernier
        appuyer(PLAY)
        assert attendre(lambda: lum.mem.dernier == (1, 2)), "GO : 1.1 -> 1.2"
        appuyer(PLAY)
        assert attendre(lambda: lum.mem.dernier == (2, 5) and lum.mem.bank == 2), "GO : 1.2 -> 2.5 (bank suivie)"
        assert attendre(lambda: "RECALL 2.5" in lcd(core, MAIN, 56) and "next none" in lcd(core, MAIN, 56)), \
            lcd(core, MAIN, 56)
        appuyer(PLAY)
        assert attendre(lambda: "END OF SEQUENCE" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert lum.mem.dernier == (2, 5)
        appuyer(REW)
        assert attendre(lambda: lum.mem.dernier == (1, 2) and lum.mem.bank == 1), "GO- : 2.5 -> 1.2"
        assert attendre(lambda: led(F1 + 1)), "LED F2 = mémoire en cours"
        assert attendre(lambda: lum.images[MAIN].cc.get(0x40) == ord("2")
                        and lum.images[MAIN].cc.get(0x41) == ord("1") | 0x40), "timecode : « 1.2 » à droite"
        appuyer(REW)
        assert attendre(lambda: lum.mem.dernier == (1, 1))
        appuyer(REW)
        assert attendre(lambda: "START OF SEQUENCE" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)

        # molette : vise sans jouer, PLAY clignote, GO y va
        assert attendre(lambda: lum.mem.fondu is None and not lum.a_envoyer), "fondu de 1.1 fini"
        for _ in range(2):
            core.poster("in", MAIN, 0xB0, 0x3C, 0x01, 0)
        assert attendre(lambda: lum.mem.curseur == (2, 5)), lum.mem.curseur
        assert attendre(lambda: ">> GO : 2.5" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert lum.mem.dernier == (1, 1) and lum.mem.fondu is None and not lum.a_envoyer, "rien joué"
        assert lum._go_en_attente(), "PLAY clignote (GO en attente)"
        assert lum.notification(time.monotonic()).startswith("MEMORY 1.1   >> GO : 2.5"), "écran du PC"
        appuyer(PLAY)
        assert attendre(lambda: lum.mem.dernier == (2, 5) and lum.mem.curseur is None), "GO va à la visée"
        assert attendre(lambda: (lum.notification(time.monotonic()) or "").startswith("RECALL 2.5")), \
            lum.notification(time.monotonic())
        assert lum.notification(time.monotonic() + 10) is None, "notification finie après quelques secondes"

        # FF : GO sans fondu ; STOP : arrête un fondu en cours
        appuyer(REW)
        assert attendre(lambda: lum.mem.dernier == (1, 2) and lum.mem.fondu is None)
        appuyer(FF)
        assert attendre(lambda: lum.mem.dernier == (2, 5) and "RECALL 2.5" in lcd(core, MAIN, 56)), "FF = GO"
        assert lum.mem.fondu is None and "fade" not in lcd(core, MAIN, 56), "sans fondu : " + lcd(core, MAIN, 56)
        appuyer(REW)                                      # 1.2 : fondu 0,4 s (défaut de ce test)
        assert attendre(lambda: lum.mem.fondu is not None)
        appuyer(STOP)
        assert attendre(lambda: lum.mem.fondu is None and "FADE STOPPED" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert not any(t.startswith("60|") for t in fq.recu), "la cue list de QLC+ n'est plus pilotée"

        # QLC+ perdu : rien à rappeler, annoncé
        fq.couper_clients()
        assert attendre(lambda: not lum.en_ligne), "perte vue"
        appuyer(F1)
        assert attendre(lambda: "OFFLINE" in lcd(core, MAIN, 56)), lcd(core, MAIN, 56)
        assert attendre(lambda: lum.en_ligne, 6.0), "QLC+ rejoint"

        # mémoires rechargées au démarrage suivant
        assert memoires.Banque(chemin).lire(1, 1)["faders"][100] == 255
    finally:
        lum.arreter()
        fq.fermer()


if __name__ == "__main__":
    main()
