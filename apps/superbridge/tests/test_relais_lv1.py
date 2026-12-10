"""Mode LV1 contre le VRAI hôte de XTouch-LV1 (``netmidi.RelayHub``, en local sur un port libre).

Vérifie : noms des ports vus par XTouch-LV1, boutons transmis seulement quand le mode LV1 est affiché, écrans /
LED de XTouch-LV1 retenus dans l'image quand il est caché et rejoués à la bascule.

  py -I tests/test_relais_lv1.py
"""
import os
import queue
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sb  # noqa: E402,F401  (rend visible le code commun)
import netmidi  # noqa: E402
from sb import coeur  # noqa: E402
from sb.coeur import Coeur, Unit  # noqa: E402
from sb.liaison import LiaisonFausse  # noqa: E402
from mode_essai import Ecran  # noqa: E402
from sb.mode_relais import ModeRelais, TOUCHES_LV1  # noqa: E402

coeur.RAFRAICHIR = 99.0
coeur.BANNER_SECS = 0.05
SILENCE = lambda *a: None  # noqa: E731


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
    port = port_libre()
    hub = netmidi.RelayHub(port=port, log=SILENCE)        # = XTouch-LV1 sur le PC de la LV1
    hub_in = queue.Queue()
    hub.events = hub_in
    hub.start()

    li = LiaisonFausse(2)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=SILENCE)
    lv1 = ModeRelais("lv1", "LV1", "XTouch-LV1", "127.0.0.1", port, touches=TOUCHES_LV1, log=SILENCE)
    core.ajouter(Ecran())
    core.ajouter(lv1)
    th = threading.Thread(target=core.run, daemon=True)
    th.start()
    try:
        assert attendre(lambda: hub.sock is not None and len(hub.outs) == 2), "relais connecté"
        assert hub.outs == ["X-TOUCH", "X-TOUCH-EXT"] and hub.ins == ["X-TOUCH", "X-TOUCH-EXT"], hub.outs
        assert attendre(lambda: lv1.connecte == "127.0.0.1"), "état « connecté »"
        # état de bascule annoncé à XTouch-LV1 dès la connexion (trame E, overlay 0.9.3)
        assert attendre(lambda: hub.surface == {"mode": "lumiere", "phase": "pret", "n": None}), hub.surface
        vus = []

        def noter():                                      # états successifs vus par XTouch-LV1
            while not fini.is_set():
                s = hub.surface
                if s is not None and (not vus or vus[-1] != s):
                    vus.append(s)
                time.sleep(0.005)
        fini = threading.Event()
        threading.Thread(target=noter, daemon=True).start()
        # XTouch-LV1 ouvre les ports comme une X-Touch branchée (CombinedOut / CombinedIn)
        out = netmidi.CombinedOut(None, hub)
        cin = netmidi.CombinedIn(None, hub, hub_in)
        names = dict((n, i) for i, n in out.list())
        h_main, h_ext = out.open(names["X-TOUCH"]), out.open(names["X-TOUCH-EXT"])
        for i, n in cin.list():
            cin.open(i, 0 if n == "X-TOUCH" else 1)

        # LV1 caché : ce qu'il envoie va dans l'image, pas sur l'appareil
        li.sent = [[], []]
        out.long(h_ext, bytes((0xF0, 0, 0, 0x66, 0x15, 0x12, 0)) + b"Kick   " + b"\xf7")
        out.short(h_main, 0x90, 0x10, 127)
        assert attendre(lambda: lv1.images[0].leds.get(0x10) == 127 and lv1.images[1].lcd[:7] == b"Kick   ")
        assert not any(m[:3] == bytes((0x90, 0x10, 127)) for m in li.sent[0]), "rien sur l'appareil"

        # bouton en mode Lumière : XTouch-LV1 ne reçoit rien
        core.poster("in", 0, 0x90, 0x10, 127, 0)
        core.poster("in", 0, 0x90, 0x10, 0, 0)
        time.sleep(0.3)
        assert hub_in.empty(), "XTouch-LV1 ne doit rien recevoir en mode Lumière"

        # SHIFT + DISPLAY : LV1 affiché, son image rejouée ; SHIFT transmis, puis relâché par le cœur
        li.sent = [[], []]
        core.poster("in", 0, 0x90, 0x46, 127, 0)
        core.poster("in", 0, 0x90, 0x34, 127, 0)
        assert attendre(lambda: core.actif == "lv1")
        assert attendre(lambda: bytes((0x90, 0x10, 127)) in li.sent[0]), "LED de la LV1 rejouée"
        assert attendre(lambda: any(m[0] == 0xF0 and b"Kick" in m for m in li.sent[1])), "écran de la LV1 rejoué"
        core.poster("in", 1, 0xE0, 0x11, 0x22, 0)
        got = []
        assert attendre(lambda: got.append(hub_in.get_nowait()) or len(got) >= 1 if not hub_in.empty() else False)
        assert got[0][:4] == (1, 0xE0, 0x11, 0x22), got
        fini.set()
        etats = [(s["mode"], s["phase"], s["n"]) for s in vus]
        print("  états vus par XTouch-LV1 :", etats)
        assert etats[0] == ("lumiere", "pret", None) and etats[-1] == ("lv1", "pret", None), etats
        assert ("lv1", "bascule", None) in etats and [e[2] for e in etats if e[1] == "rebours"] == [3, 2, 1], etats
        print("test_relais_lv1 : OK")
    finally:
        core.arreter()
        th.join(5)
        hub.stop_flag = True


if __name__ == "__main__":
    main()
