"""Un seul cœur sur le réseau : le plus récent entend le plus ancien et renonce ; l'ancien continue.

  py -I tests/test_verrou.py
"""
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sb import cartes, verrou  # noqa: E402


def port_libre():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    pa, pb = port_libre(), port_libre()
    a = verrou.Annonce("coeur", port=pa, cibles=[("127.0.0.1", pb)], host="pc-dell", periode=0.2, log=print)
    a.start()
    time.sleep(0.05)
    b = verrou.Annonce("coeur", port=pb, cibles=[("127.0.0.1", pa)], host="foh-pc-1", periode=0.2, log=print)
    b.start()
    try:
        autre = b.attendre(1.0)
        assert autre and autre["host"] == "pc-dell", "le plus récent entend le plus ancien"
        assert a.attendre(0.6) is None, "le plus ancien garde la main"
        c = verrou.Annonce("push", port=port_libre(), cibles=[("127.0.0.1", pa)], host="pc-x", periode=0.2)
        c.start()
        time.sleep(0.5)
        assert a.plus_ancien() is None, "un autre rôle ne gêne pas"
        c.stop()
        d = verrou.Annonce("coeur", port=port_libre(), cibles=[("127.0.0.1", pa)], periode=0.2)
        d.start()
        time.sleep(0.5)
        d.stop()
        assert a.plus_ancien() is None, "même PC : ignoré (le mutex s'en charge)"
    finally:
        a.stop()
        b.stop()
    assert verrou.prendre("Local\\pavjs_superbridge_test") and not verrou.prendre("Local\\pavjs_superbridge_test")
    assert verrou.existe("Local\\pavjs_superbridge_test") and not verrou.existe("Local\\pavjs_superbridge_absent")
    liste = cartes.lister()
    assert liste and all("ip" in c for c in liste), liste
    assert cartes.ip_de("auto", liste) == "" and cartes.ip_de("carte-inexistante", liste) is None
    print("cartes :", ", ".join("%s=%s/%d" % (c["alias"], c["ip"], c["prefix"]) for c in liste))
    print("diffusion :", cartes.diffusions(liste))
    print("test_verrou : OK")


if __name__ == "__main__":
    main()
