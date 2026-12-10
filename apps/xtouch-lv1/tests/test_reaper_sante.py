"""Test : R2 sécurité d'enregistrement REAPER (2026-12-10) : disque presque plein, pilote audio perdu -> alerte sur
les écrans / l'overlay (redite toutes les 20 s), « OK » au retour, et carte SuperHub orange / rouge.
Rien de réel : reaper_state.txt simulé, aucun fichier écrit."""
import os
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reaper_scenes as RS  # noqa: E402
from bridge.reaper import ReaperKeys  # noqa: E402

ok = True


def check(nom, cond, detail=""):
    global ok
    print("%-6s %s %s" % ("ok" if cond else "ÉCHEC", nom, detail))
    ok = ok and cond


def rs(free_mb, ch, sr=48000, audio="1\tSoundGrid"):
    return {"arm": "1", "mon": "0", "t": "1", "disk": "%d\t%d\t%d" % (free_mb, ch, sr), "rec": "1", "audio": audio}


H = RS.recording_health
# 16 canaux à 48 kHz en 24 bits = 2,3 Mo/s -> 138 Mo par minute
check("beaucoup de place : rien", H(rs(500000, 16)) is None)
a = H(rs(138 * 20, 16))
check("20 min restantes : orange", a and a[0] == "orange" and "20 min left" in a[1], a)
a = H(rs(138 * 5, 16))
check("5 min restantes : rouge", a and a[0] == "rouge" and "5 min left" in a[1], a)
check("rien d'armé, 50 Go : rien", H(rs(50 * 1024, 0)) is None)
a = H(rs(3 * 1024, 0))
check("rien d'armé, 3 Go : orange", a and a[0] == "orange" and "3.0 GB free" in a[1], a)
a = H(rs(500000, 16, audio="0\tSoundGrid"))
check("pilote perdu : rouge, nommé", a and a[0] == "rouge" and "device lost (SoundGrid)" in a[1], a)
check("place inconnue (-1) : rien", H(rs(-1, 16)) is None)
check("ancien script (sans disk / audio) : rien", H({"arm": "1", "mon": "0", "t": "1"}) is None)


class FauxScenes:
    def __init__(self):
        self.rs, self.fresh = rs(500000, 16), True
        import queue
        self.messages = queue.Queue()

    def reaper_fresh(self, now=None):
        return self.fresh

    def health(self):
        return RS.recording_health(self.rs) if self.fresh else None


dit = []
sc = FauxScenes()
k = ReaperKeys(None, sc, dit.append)
k.tick(0.0)
check("tout va bien : rien dit", dit == [] and k.alert is None)
sc.rs = rs(138 * 5, 16)
k.tick(1.0)
check("alerte dite tout de suite", len(dit) == 1 and "min left" in dit[0] and k.alert[0] == "rouge", dit)
k.tick(10.0)
check("pas redite avant 20 s", len(dit) == 1)
k.tick(21.5)
check("redite après 20 s", len(dit) == 2)
sc.rs = rs(500000, 16)
k.tick(22.0)
check("fin de l'alerte : OK", dit[-1] == "REAPER RECORDING: OK again" and k.alert is None, dit[-1])
sc.rs = rs(138 * 5, 16)
k.tick(23.0)
sc.fresh = False
n = len(dit)
k.tick(24.0)
check("REAPER muet : alerte effacée sans « OK »", k.alert is None and len(dit) == n)

# carte SuperHub
import xtouch_lv1_display as D  # noqa: E402


class FauxApp:
    state = type("S", (), {"connected": True})()
    link = None
    units = [("X-Touch", 0, 0)]
    wanted = ["X-Touch"]
    xlink = reaper = None
    reaper_keys = type("K", (), {"alert": ("rouge", "REAPER AUDIO: device lost (SoundGrid)")})()


niv, texte, details = D.App.hub_etat(FauxApp())
check("SuperHub : carte rouge avec l'alerte", niv == "rouge" and "device lost" in texte
      and ("REAPER recording", texte) in details, (niv, texte))
FauxApp.reaper_keys.alert = None
niv, texte, _ = D.App.hub_etat(FauxApp())
check("SuperHub : sans alerte, vert", niv == "vert", (niv, texte))

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
