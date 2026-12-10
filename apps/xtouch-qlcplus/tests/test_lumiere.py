"""Mode Lumière (hôte sans Switch) contre un faux QLC+ (HTTP + WebSocket) : executors, Go / Flash / Off, retours, pages, cue list,
Grand Master, toucher des faders, perte et retour de QLC+.

  py -I tests/test_lumiere.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_qlc import FauxQlc  # noqa: E402
from xq import qlc  # noqa: E402
from xq.hote import Hote  # noqa: E402
from xq.mode_lumiere import ModeLumiere, couleur_mc  # noqa: E402
from xtouch_mode import Unit  # noqa: E402

qlc.POLL = 0.2


def lcd(core, u, off):
    return bytes(core.modes["lumiere"].images[u].lcd[off:off + 56]).decode("ascii")


def main():
    assert couleur_mc("#ff0000") == 1 and couleur_mc("#00ff00") == 2 and couleur_mc("#000000") == 7
    assert couleur_mc("#ffffff00") == 3 and couleur_mc("") == 7

    fq = FauxQlc()
    sent = [[], []]
    core = Hote(units=[Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], actif="lumiere",
                sortie=lambda u, m: sent[u].append(m), log=lambda *a: None)
    lum = ModeLumiere(ext_a_gauche=True, lien=qlc.LienQlc("127.0.0.1", fq.port, log=lambda *a: None),
                      transport="cuelist")                # transport de la cue list (la séquence : test_memoires)
    core.ajouter(lum)
    lum.demarrer()

    def attendre(cond, secs=3.0):
        t = time.time() + secs
        while time.time() < t:
            core.step(timeout=0.01)
            if cond():
                return True
        return False

    def recu(t):
        return attendre(lambda: t in fq.recu)

    try:
        assert attendre(lambda: lum.en_ligne), "QLC+ joint"
        assert attendre(lambda: "Exec 1" in lcd(core, 1, 0)), "Extender (gauche) = executors 1-8 : " + lcd(core, 1, 0)
        assert "Exec 9" in lcd(core, 0, 0), "X-Touch = executors 9-16 (2e ligne du frame)"
        assert "Hors fr" not in lcd(core, 0, 0) + lcd(core, 1, 0), "fader hors du frame EXEC ignoré"
        assert lum.images[1].colors[:2] == (2, 1), "couleurs tirées de bgColor"

        # fader physique -> QLC+
        core.poster("in", 1, 0xE1, 0x7F, 0x7F, 0)
        assert recu("101|255"), fq.recu
        # retour de QLC+ -> moteur + %
        fq.diffuser("102|SLIDER|200|200")
        assert attendre(lambda: lum.images[1].faders.get(2) == (round(200 * 16383 / 255) & 0x7F,
                                                                  round(200 * 16383 / 255) >> 7)), "moteur suit QLC+"
        assert attendre(lambda: "78 %" in lcd(core, 1, 56)), lcd(core, 1, 56)

        # sous le doigt, le moteur ne bouge pas ; au relâchement, il prend la valeur de QLC+
        core.poster("in", 1, 0x90, 0x68 + 3, 127, 0)
        attendre(lambda: (1, 3) in lum.touche)
        avant = lum.images[1].faders.get(3)
        fq.diffuser("103|SLIDER|50|50")
        attendre(lambda: False, 0.3)
        assert lum.images[1].faders.get(3) == avant, "pas de moteur sous le doigt"
        core.poster("in", 1, 0x90, 0x68 + 3, 0, 0)
        assert attendre(lambda: lum.images[1].faders.get(3) == (round(50 * 16383 / 255) & 0x7F,
                                                                  round(50 * 16383 / 255) >> 7)), "valeur au relâchement"

        # Go (MUTE) plein / 0, LED
        core.poster("in", 1, 0x90, 0x10, 127, 0)
        assert recu("100|255")
        assert attendre(lambda: lum.images[1].leds.get(0x10) == 127), "LED MUTE = executor actif"
        core.poster("in", 1, 0x90, 0x10, 0, 0)
        core.poster("in", 1, 0x90, 0x10, 127, 0)
        assert recu("100|0")
        # Flash (SOLO) : plein puis retour à 50
        core.poster("in", 1, 0x90, 0x08 + 3, 127, 0)
        assert recu("103|255")
        core.poster("in", 1, 0x90, 0x08 + 3, 0, 0)
        assert recu("103|50"), fq.recu[-5:]
        # couronne = niveau de l'executor (remplissage) ; vumètre = niveau x Grand Master (GM à 255 ici)
        assert attendre(lambda: lum.images[1].cc.get(0x30 + 3) == 0x20 | round(50 * 11 / 255)), lum.images[1].cc
        assert lum.images[1].cc.get(0x30 + 5) == 0, "couronne éteinte à 0"
        vus = lambda u, ch: [m[1] & 0x0F for m in sent[u] if m[0] == 0xD0 and m[1] >> 4 == ch]  # noqa: E731
        assert attendre(lambda: vus(1, 3)[-1:] == [round(50 * 12 / 255)]), vus(1, 3)
        n_vu = len(vus(1, 3))
        attendre(lambda: False, 0.6)
        assert len(vus(1, 3)) > n_vu, "vumètre renvoyé (sinon il retombe)"
        # Off (REC) : LED allumée pendant l'appui
        core.poster("in", 1, 0x90, 0x00 + 1, 127, 0)
        assert recu("101|0")
        assert attendre(lambda: lum.images[1].leds.get(0x01) == 127)
        core.poster("in", 1, 0x90, 0x00 + 1, 0, 0)
        assert attendre(lambda: lum.images[1].leds.get(0x01) == 0)
        # SELECT
        core.poster("in", 0, 0x90, 0x18 + 2, 127, 0)
        assert attendre(lambda: lum.images[0].leds.get(0x1A) == 127 and lum.sel == 10)

        # Grand Master : le vumètre suit (50 x 128 / 255)
        core.poster("in", 0, 0x90, 0x70, 127, 0)          # doigt sur le master (sinon : garde moteur)
        core.poster("in", 0, 0xE8, 0x00, 0x40, 0)
        assert recu("GM_VALUE|128")
        core.poster("in", 0, 0x90, 0x70, 0, 0)
        assert attendre(lambda: vus(1, 3)[-1:] == [round(50 * 128 * 12 / (255 * 255))]), vus(1, 3)
        # ◄ BANK ► : frame de 2 pages sans boucle, page 1 -> seule BANK ► allumée
        assert attendre(lambda: lum.images[0].leds.get(0x2E, 0) == 0 and lum.images[0].leds.get(0x2F) == 127)

        def led(note):
            return lum.images[0].leds.get(note, 0)

        def clignote(note, secs=1.5):
            vus = set()
            attendre(lambda: vus.add(led(note)) or vus == {0, 127}, secs)
            return vus == {0, 127}

        # LED de transport, conduite arrêtée : STOP allumée, PLAY éteinte ; l'Extender n'a pas de transport
        assert attendre(lambda: led(0x5D) == 127 and led(0x5E) == 0), (led(0x5D), led(0x5E))
        assert lum.images[1].leds.get(0x5D, 0) == 0
        # cue list : GO (PLAY) arrêtée -> départ cue 1 ; GO en lecture -> cue suivante (pas de pause)
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert recu("60|PLAY")
        assert attendre(lambda: lum.statut == 1 and lum.cue == 0), (lum.statut, lum.cue)
        core.poster("in", 0, 0x90, 0x5E, 0, 0)
        assert attendre(lambda: led(0x5E) == 127 and led(0x5D) == 0), "LED : en lecture = PLAY fixe"
        # FF tenu : LED allumée tant qu'on appuie
        core.poster("in", 0, 0x90, 0x5C, 127, 0)
        assert attendre(lambda: led(0x5C) == 127)
        core.poster("in", 0, 0x90, 0x5C, 0, 0)
        assert attendre(lambda: led(0x5C) == 0)
        assert attendre(lambda: lum.cue == 1)
        core.poster("in", 0, 0x90, 0x5B, 127, 0)          # REW : retour cue 1
        core.poster("in", 0, 0x90, 0x5B, 0, 0)
        assert attendre(lambda: lum.cue == 0 and led(0x5B) == 0)
        assert attendre(lambda: lum.images[0].cc.get(0x40) == ord("1")), lum.images[0].cc
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert recu("60|NEXT") and attendre(lambda: lum.cue == 1), "GO en lecture = suivante"
        # molette en lecture (cue 2) : 1er cran = depuis la cue en cours ; 2 crans horaires -> cue 4 « Noir »
        n_avant = len(fq.cue_log)
        core.poster("in", 0, 0xB0, 0x3C, 0x01, 0)
        core.poster("in", 0, 0xB0, 0x3C, 0x01, 0)
        assert attendre(lambda: lum.curseur == 3), lum.curseur
        assert attendre(lambda: ">> GO : 4 Noir" in lcd(core, 0, 56)), lcd(core, 0, 56)
        assert len(fq.cue_log) == n_avant, "la molette ne déclenche rien"
        assert clignote(0x5E), "LED : cue visée = PLAY clignote (GO en attente)"
        core.poster("in", 0, 0xB0, 0x3C, 0x41, 0)          # 1 cran anti-horaire -> cue 3
        assert attendre(lambda: lum.curseur == 2)
        # GO en lecture -> NEXT espacés jusqu'à la cue 3 (l'étape jouée par QLC+, pas seulement l'affichage)
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert attendre(lambda: fq.vc["pages"][0]["children"][1]["playbackIndex"] == 2 and not lum.file_cue), fq.cue_log[-3:]
        assert "STEP" not in [e[0] for e in fq.cue_log[n_avant:]], "pas de STEP en lecture"
        # GO suivant = cue 4 (le saut a bien été joué)
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert attendre(lambda: fq.vc["pages"][0]["children"][1]["playbackIndex"] == 3 and lum.cue == 3), fq.cue_log[-3:]
        # 1er cran anti-horaire = cue précédente (3), GO -> PREV
        core.poster("in", 0, 0xB0, 0x3C, 0x41, 0)
        assert attendre(lambda: lum.curseur == 2), lum.curseur
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert attendre(lambda: fq.vc["pages"][0]["children"][1]["playbackIndex"] == 2 and lum.cue == 2), fq.cue_log[-3:]
        assert fq.cue_log[-1][0] == "PREV", fq.cue_log[-1]

        def sauter(crans, cible, secs=3.0):
            for _ in range(abs(crans)):
                core.poster("in", 0, 0xB0, 0x3C, 0x01 if crans > 0 else 0x41, 0)
            assert attendre(lambda: lum.curseur == cible), (lum.curseur, cible)
            n0 = len(fq.cue_log)
            core.poster("in", 0, 0x90, 0x5E, 127, 0)
            assert attendre(lambda: fq.vc["pages"][0]["children"][1]["playbackIndex"] == cible and not lum.file_cue
                            and lum.attente is None or fq.muet and not lum.file_cue
                            and fq.vc["pages"][0]["children"][1]["playbackIndex"] == cible, secs), fq.cue_log[n0:]
            return [e[2] for e in fq.cue_log[n0:]]

        # saut long avec un QLC+ lent (cycle 0,15 s, plus que l'ancien écart fixe de 0,1 s) : chaque NEXT attend
        # la confirmation de la cue précédente, aucun ordre perdu ; cue 3 -> 1 par la boucle : NEXT NEXT (4 puis 1)
        fq.cycle = 0.15
        assert sauter(-2, 0) == [3, 0], fq.cue_log[-3:]   # cue 3 -> cue 1 visée : plus court par la boucle
        assert fq.perdus == [], "ordres perdus : %s" % fq.perdus
        # QLC+ ne confirme plus : le saut se termine quand même (secours SECOURS_SAUT)
        fq.cycle, fq.muet = 0.02, True
        assert sauter(+2, 2) == [1, 2] and fq.perdus == [], fq.cue_log[-3:]
        fq.muet = False
        fq.diffuser("60|CUE_STATE|1|2|3|0|1")              # état relu (comme au prochain vc.json)
        assert attendre(lambda: lum.cue == 2)
        # en pause (mise en pause dans QLC+) : GO sur une cue visée = reprise, puis NEXT une fois la lecture confirmée
        fq.cycle = 0.15
        fq._cue(["60", "PLAY"])
        assert attendre(lambda: lum.statut == 2)
        assert clignote(0x5E), "LED : pause = PLAY clignote"
        assert sauter(+1, 3) == [2, 3] and fq.perdus == [], fq.cue_log[-3:]
        assert lum.statut == 1
        assert attendre(lambda: led(0x5E) == 127 and led(0x5C) == 0), "LED : saut fini, PLAY fixe, FF éteinte"
        # saut long avec QLC+ lent : FF allumée pendant le saut
        n0 = len(fq.cue_log)
        core.poster("in", 0, 0xB0, 0x3C, 0x41, 0)
        core.poster("in", 0, 0xB0, 0x3C, 0x41, 0)
        assert attendre(lambda: lum.curseur == 1)
        core.poster("in", 0, 0x90, 0x5E, 127, 0)
        assert attendre(lambda: led(0x5B) == 127 or led(0x5C) == 127), "LED : saut en cours"
        assert attendre(lambda: fq.vc["pages"][0]["children"][1]["playbackIndex"] == 1 and led(0x5B) == 0
                        and led(0x5C) == 0), fq.cue_log[n0:]
        fq.cycle = 0.02
        core.poster("in", 0, 0x90, 0x5D, 127, 0)          # STOP
        assert attendre(lambda: lum.statut == 0)
        core.poster("in", 0, 0x90, 0x5D, 0, 0)
        assert attendre(lambda: led(0x5D) == 127 and led(0x5E) == 0), "LED : arrêtée = STOP"

        # page suivante du frame EXEC
        core.poster("in", 0, 0x90, 0x2F, 127, 0)
        assert recu("50|NEXT_PG")
        assert attendre(lambda: "Page2 A" in lcd(core, 1, 0)), lcd(core, 1, 0)
        assert "30 %" in lcd(core, 1, 56), "niveau de la page 2 : " + lcd(core, 1, 56)
        assert lum.images[0].cc.get(0x4A) == ord("2"), "7 segments : page 2"
        core.poster("in", 0, 0x90, 0x2F, 0, 0)
        assert attendre(lambda: lum.images[0].leds.get(0x2E) == 127 and lum.images[0].leds.get(0x2F) == 0), \
            "dernière page : seule BANK ◄ allumée"

        # QLC+ coupé puis revenu
        fq.couper_clients()
        assert attendre(lambda: not lum.en_ligne), "perte de QLC+ vue"
        assert attendre(lambda: "QLC+ OFFLINE" in lcd(core, 0, 56)), lcd(core, 0, 56)
        assert attendre(lambda: lum.en_ligne, 6), "reconnexion automatique"
        assert attendre(lambda: "Page2 A" in lcd(core, 1, 0)), "état relu : " + lcd(core, 1, 0)
        print("test_lumiere : OK")
    finally:
        lum.arreter()
        fq.fermer()


if __name__ == "__main__":
    main()
