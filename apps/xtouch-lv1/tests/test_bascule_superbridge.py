"""Test (0.9.3) : bascule du super bridge annoncée par la trame E du relais netmidi -> bandeaux du rappel de pistes
« SWITCHING » / « RESCAN » / « WAIT 3, 2, 1 » en orange, puis « READY » en vert, puis les noms.

    py tests/test_bascule_superbridge.py .
"""
import json, socket, sys, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import _commun  # noqa: F401  (code commun du dépôt)
import netmidi
import xtouch_lv1_display as D

ok = True


def check(cond, what):
    global ok
    print(("ok   " if cond else "FAUX ") + what)
    ok = ok and bool(cond)


# ── 1. trame E reçue par l'hôte (vrai RelayHub sur un port libre)
probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
hub = netmidi.RelayHub(port=port, log=lambda *a: None)
hub.start()
c = None
for _ in range(50):
    try:
        c = socket.create_connection(("127.0.0.1", port), timeout=1); break
    except OSError:
        time.sleep(0.05)
c.sendall(netmidi.frame(b"H", json.dumps({"name": "sb", "version": "t", "outs": ["X-TOUCH"], "ins": ["X-TOUCH"]}).encode()))


def wait(pred, t=2.0):
    end = time.time() + t
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


c.sendall(netmidi.frame(b"E", json.dumps({"mode": "lv1", "phase": "rebours", "n": 2}).encode()))
check(wait(lambda: hub.surface == {"mode": "lv1", "phase": "rebours", "n": 2}), "trame E lue : %s" % hub.surface)
c.sendall(netmidi.frame(b"E", b"{pas du json"))
check(wait(lambda: hub.surface is None) and hub.sock is not None, "trame E abîmée : ignorée, relais gardé")
c.sendall(netmidi.frame(b"E", json.dumps({"mode": "lv1", "phase": "pret", "n": None}).encode()))
check(wait(lambda: hub.surface and hub.surface["phase"] == "pret"), "état prêt reçu")
c.close()
check(wait(lambda: hub.surface is None), "relais parti : état oublié")
hub.stop_flag = True

# ── 2. bandeaux du rappel de pistes
s = D.SurfaceSignal()
seq = [(0.0, {"mode": "lv1", "phase": "bascule", "n": None}), (0.3, {"mode": "lv1", "phase": "rescan", "n": None}),
       (0.5, {"mode": "lv1", "phase": "rebours", "n": 3}), (1.5, {"mode": "lv1", "phase": "rebours", "n": 1}),
       (2.6, {"mode": "lv1", "phase": "pret", "n": None}), (2.6 + D.SURFACE_READY + 0.01, {"mode": "lv1", "phase": "pret"})]
got = [s.label(surf, t) for t, surf in seq]
print("  ", got)
check([g and g[0] for g in got] == ["SWITCHING", "RESCAN", "WAIT 3", "WAIT 1", "READY", None], "textes dans l'ordre")
check(got[2][1] == D.SURFACE_WAIT and got[4][1] == D.SURFACE_GO, "orange pendant, vert à la fin")
check(s.label({"mode": "lv1", "phase": "pret"}, 10.0) is None, "pas de READY sans bascule (démarrage)")
s2 = D.SurfaceSignal()
check(s2.label({"mode": "lumiere", "phase": "rebours", "n": 3}, 0.0) is None
      and s2.label({"mode": "lumiere", "phase": "pret"}, 1.0) is None, "bascule vers la lumière : noms inchangés")
s3 = D.SurfaceSignal()
s3.label({"mode": "lv1", "phase": "rebours", "n": 2}, 0.0)
check(s3.label(None, 0.5) is None, "relais perdu pendant la bascule : pas de READY")
check(D.SurfaceSignal().label(None, 0.0) is None, "XTouch-LV1 sans super bridge : rien")

pay = {"cells": [{"name": "Kick", "color": "#112233"}, None], "touched": []}
D.surface_cells(pay, ("WAIT 2", D.SURFACE_WAIT))
check(pay["status"] == ["WAIT 2", D.SURFACE_WAIT] and pay["cells"][0]["name"] == "Kick", "état à part, noms gardés")
pay = {"cells": [{"name": "Kick", "color": "#112233"}]}
check(D.surface_cells(pay, None)["status"] is None, "sans bascule : pas d'état")

# ── 3. dessin Qt (hors écran) : grande case et petit bandeau, avec et sans état, sans erreur
try:
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    import xtouch_overlay_qt as Q
except ImportError as e:
    print("     (PySide6 absent : dessin non vérifié, %s)" % e)
else:
    app = QApplication.instance() or QApplication([])
    cell = {"name": "Kick", "color": "#22aacc", "value": "-6.0", "pos": 0.6, "meters": [-20.0], "meter": -20.0,
            "num": "1", "pan_v": 0.2, "mute": True, "sel": True}
    for h in (400, 80):                                   # grande case, puis petit bandeau
        for st in (None, ["WAIT 3", D.SURFACE_WAIT], ["READY", D.SURFACE_GO]):
            w = Q.StripRecall()
            w.resize(1600, h)
            w.set({"cells": [cell] * 16 + [dict(cell, name="LR")], "touched": [0], "send": None, "status": st,
                   "curve": [[10.0, 1.0], [-60.0, 0.0]]})
            img = w.grab()
            check(not img.isNull(), "dessin %s, état %s" % ("grand" if h > 140 else "petit", st and st[0]))

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
