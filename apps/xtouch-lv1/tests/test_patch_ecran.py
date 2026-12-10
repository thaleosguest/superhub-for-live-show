"""Test : REALIGN (page Patch) accepte la LV1 en plein écran sur un AUTRE écran que le principal (0.9.5, bug de Joseph
du 2026-12-10 : LV1 sur l'écran de gauche, zone client en (-1920, 0) -> « LV1 must be full screen »).
Rien de réel : fenêtre et image de la LV1 simulées."""
import os
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lv1_patch as P  # noqa: E402

ok = True


def check(nom, cond, detail=""):
    global ok
    print("%-6s %s %s" % ("ok" if cond else "ÉCHEC", nom, detail))
    ok = ok and cond


class FausseCible:
    rect = None

    def __init__(self, mixer=1):
        self.hwnd = 1234


class ImageSansPatch:
    source = "test"

    def px(self, x, y):
        return (0, 0, 0)                 # aucun onglet actif : on doit s'arrêter APRÈS le test du plein écran


vraie = P.LC.Target
P.LC.Target = FausseCible
try:
    for rect, attendu in (((0, 0, 1920, 1080), True), ((-1920, 0, 1920, 1080), True), ((1920, 0, 1920, 1080), True),
                          ((-1920, 0, 1280, 720), False), (None, False)):
        FausseCible.rect = rect
        grille, raison = P.read_grid(ImageSansPatch())
        plein = "plein écran" not in (raison or "")
        check("LV1 en %s : %s" % (rect, "acceptée" if attendu else "refusée"), plein == attendu, raison)
finally:
    P.LC.Target = vraie

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
