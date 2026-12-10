"""Liaison RTP-MIDI réelle (``RtpHubCarte``, sockets liées à une carte) avec deux X-Touch simulées en local.

  py -I tests/test_liaison_rtp.py
"""
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import sb  # noqa: E402,F401  (rend visible le code commun)
from fake_rtpmidi import FakeDevice  # noqa: E402
import rtpmidi  # noqa: E402
from sb.coeur import Coeur, Unit  # noqa: E402
from sb.liaison import LiaisonRtp  # noqa: E402
from sb.mode_lumiere import ModeLumiere  # noqa: E402

SILENCE = lambda *a: None  # noqa: E731


def attendre(cond, secs=10.0):
    t = time.monotonic() + secs
    while time.monotonic() < t:
        if cond():
            return True
        time.sleep(0.02)
    return False


def main():
    main_dev, ext_dev = FakeDevice(45108, b"X-Touch"), FakeDevice(45106, b"X-Touch-Ext")
    main_dev.start()
    ext_dev.start()
    li = LiaisonRtp([{"name": "X-TOUCH", "ip": "127.0.0.1", "port": 45108},
                     {"name": "X-TOUCH-EXT", "ip": "127.0.0.1", "port": 45106}], bind_ip="127.0.0.1", log=SILENCE)
    core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=SILENCE)
    core.ajouter(ModeLumiere())
    th = threading.Thread(target=core.run, daemon=True)
    th.start()
    try:
        assert attendre(lambda: core.up == [True, True]), "sessions RTP-MIDI établies"
        assert main_dev.ctrl_addr[0] == "127.0.0.1", "sockets liées à la carte choisie"
        assert attendre(lambda: any(b"EXEC 1" in m for m in ext_dev.midi)), "écran de l'Extender"
        ext_dev.send_midi(rtpmidi.encode_commands([bytes((0xE1, 0x00, 0x50))]))
        assert attendre(lambda: any(bytes((0xE1, 0x00, 0x50)) in m for m in ext_dev.midi)), "écho du fader"
        assert attendre(lambda: core.modes["lumiere"]._niveau(1) == round(0x50 * 128 * 255 / 16383))
        print("test_liaison_rtp : OK")
    finally:
        core.arreter()
        th.join(5)
        main_dev.stop = ext_dev.stop = True
    assert attendre(lambda: main_dev.by >= 1 and ext_dev.by >= 1, 3), "BY envoyé à l'arrêt"


if __name__ == "__main__":
    main()
