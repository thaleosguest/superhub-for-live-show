"""X-Touch – QLC+ derrière Switch, de bout en bout : vrai cœur de Switch (apps/superbridge, appareil faux) <-> relais
netmidi (TCP local) <-> hôte de l'app <-> faux QLC+.

Écrans des executors jusqu'à l'appareil, fader -> QLC+, touches assignées annoncées (trame C), relecture de QLC+ à la
bascule vers la lumière (trames P / R) avant que les moteurs partent, état de la bascule pour le bandeau (trame E),
app arrêtée -> la surface passe toute seule à l'autre app.

  py -I tests/test_switch.py
"""
import os
import socket
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(ICI)), "superbridge"))   # Switch (sources)

import xq  # noqa: E402,F401
from fake_qlc import FauxQlc  # noqa: E402
from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Mode, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402
from sb.mode_relais import ModeRelais  # noqa: E402
from xq import hote, qlc  # noqa: E402
from xq.mode_lumiere import ModeLumiere  # noqa: E402

coeur.MAX_MAINS, coeur.MOTEURS, coeur.DECOMPTE, coeur.PRET_SECS = 0.3, (0.05, 0.1), 0.3, 0.05
coeur.MAX_RECALCUL = 3.0                     # assez long : la réponse R doit arriver avant la fin
coeur.RAFRAICHIR = 99.0
coeur.ABSENCE = 0.5
qlc.POLL = 0.2
MAIN, EXT = 0, 1
SILENCE = lambda *a: None  # noqa: E731


class AutreApp(Mode):
    nom, titre = "lv1", "LV1"


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def attendre(cond, secs=8.0):
    t = time.monotonic() + secs
    while time.monotonic() < t:
        if cond():
            return True
        time.sleep(0.02)
    return False


def main():
    fq = FauxQlc()
    port = port_libre()
    lignes_app = []
    log_app = lambda *a: lignes_app.append(" ".join(map(str, a)))  # noqa: E731

    # app X-Touch – QLC+
    hub = hote.hub(port, log=SILENCE)
    lum = ModeLumiere(lien=qlc.LienQlc("127.0.0.1", fq.port, log=SILENCE), log=log_app)
    h = hote.Hote(hub, log=log_app)
    h.ajouter(lum)
    th_app = threading.Thread(target=h.run, daemon=True)
    th_app.start()

    # Switch
    li = LiaisonFausse(2)
    lignes_sw = []
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li,
                 log=lambda *a: lignes_sw.append(" ".join(map(str, a))))
    relais = ModeRelais("lumiere", "LIGHTS", "X-Touch - QLC+", "127.0.0.1", port, extra={"ext_a_gauche": True},
                        log=SILENCE)
    core.ajouter(relais)
    core.ajouter(AutreApp())
    th_sw = threading.Thread(target=core.run, daemon=True)
    th_sw.start()
    try:
        assert attendre(lambda: relais.connecte and h.connecte), "Switch joint l'app"
        assert attendre(lambda: lum.en_ligne), "QLC+ joint"
        assert attendre(lambda: any(m[0] == 0xF0 and b"Exec 1" in m for m in li.sent[EXT])), \
            "écran de l'Extender (executors 1-8) jusqu'à l'appareil"
        assert any(m[0] == 0xF0 and b"Exec 9" in m for m in li.sent[MAIN]), "X-Touch : executors 9-16"
        assert h.actif == "lumiere", "trame E : la lumière est affichée"

        # touches assignées annoncées (trame C) : transport sur la principale, tranches qui ont un executor
        assert attendre(lambda: relais.capacites.get("pret")), relais.capacites
        assert attendre(lambda: relais.assignee(MAIN, 0x5E) and relais.assignee(EXT, 0x10)), relais.capacites
        assert not relais.assignee(EXT, 0x5E) and not relais.assignee(MAIN, 0x32), "ni PLAY sur l'Extender, ni FLIP"

        # fader physique -> QLC+ (Extender, tranche 1 = Exec 1 = id 100 du faux QLC+)
        core.poster("in", EXT, 0x90, 0x68, 127, 0)        # doigt posé (sinon : garde moteur)
        core.poster("in", EXT, 0xE0, 0x7F, 0x7F, 0)
        assert attendre(lambda: "100|255" in fq.recu), fq.recu[-5:]
        core.poster("in", EXT, 0x90, 0x68, 0, 0)

        # vers l'autre app, puis retour : QLC+ relu (valeur changée sans message) avant que les moteurs partent
        core.demander_bascule("lv1")
        assert attendre(lambda: core.actif == "lv1" and core.bascule is None)
        assert attendre(lambda: h.actif == "lv1"), "trame E : la lumière est cachée"
        fq.vc["pages"][0]["children"][0]["children"][2]["value"] = 255   # Exec 3 à fond, sans message
        li.sent = [[], []]
        core.demander_bascule("lumiere")
        assert attendre(lambda: core.actif == "lumiere" and core.bascule is None)
        assert any("relecture demandée" in l for l in lignes_app), lignes_app
        assert any("relu pour la bascule" in l for l in lignes_app), lignes_app
        assert not any("pas fini" in l for l in lignes_sw), lignes_sw
        assert bytes((0xE0 | 2, 0x7F, 0x7F)) in li.sent[EXT], "moteur de l'Exec 3 à la valeur relue"
        assert attendre(lambda: h.surface and h.surface.get("phase") == "pret"), h.surface

        # l'app s'arrête : la surface passe toute seule à l'autre app
        h.arreter()
        th_app.join(5)
        hub.stop_flag = True
        assert attendre(lambda: not relais.connecte), "Switch voit l'app partie"
        assert attendre(lambda: core.actif == "lv1"), "passage automatique à l'autre app"
        print("test_switch : OK")
    finally:
        core.arreter()
        th_sw.join(5)
        h.arreter()
        hub.stop_flag = True
        lum.arreter()
        fq.fermer()


if __name__ == "__main__":
    main()
