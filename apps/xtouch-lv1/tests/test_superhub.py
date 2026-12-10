"""Test : contrat SuperHub for Live Show (0.9.2).
- état envoyé au hub (App.hub_etat) : démarrage, LV1 attendue, X-Touch perdue, tout connecté, Gain Recall / REAPER ;
- envoi UDP au hub (superhub_client.Rapporteur) ;
- arrêt propre : l'événement Local\\superhub-xtouch-lv1-quit signalé -> STOP (= « Quitter », écrans remis à zéro).

    py tests/test_superhub.py .
"""
import ctypes, json, socket, sys, time
sys.path.insert(0, sys.argv[1])
import _commun  # noqa: F401  (code commun du dépôt)
import superhub_client
import xtouch_lv1_display as D

ok, why = True, []
def check(name, cond):
    global ok
    if not cond: why.append(name)
    ok = ok and cond


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


app = D.App(Obj())
check("démarrage", app.hub_etat() == ("orange", "Starting (waiting for the X-Touch)", []))

app.state = Obj(connected=False)
app.link = Obj(current=None)
app.wanted = ["X-Touch", "Extender"]
app.units = [("X-Touch", 1, 2)]
niveau, texte, det = app.hub_etat()
check("LV1 attendue", niveau == "orange" and texte == "Waiting for the LV1 · 1/2 surfaces")
check("détails", det == [("LV1", "waiting"), ("X-Touch", "connected"), ("Extender", "not connected")])

app.state.connected = True
app.link.current = {"host": "FOH-PC-1"}
check("X-Touch perdue", app.hub_etat()[:2] == ("orange", "LV1 connected · 1/2 surfaces"))
app.units = [("X-Touch", 1, 2), ("Extender", 3, 4)]
app.xlink = Obj(ok=True)
app.reaper = Obj(alive=lambda: False)
niveau, texte, det = app.hub_etat()
check("tout connecté", niveau == "vert" and texte == "LV1 connected · 2/2 surfaces")
check("LV1 nommée", det[0] == ("LV1", "connected (FOH-PC-1)"))
check("Gain Recall / REAPER", det[-2:] == [("Gain Recall", "X32 connected"), ("REAPER", "not answering")])

# envoi au hub
r = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
r.bind(("127.0.0.1", 0))
r.settimeout(2)
rp = superhub_client.Rapporteur("xtouch-lv1", adresse="127.0.0.1:%d" % r.getsockname()[1])
check("envoi", rp.envoyer(*app.hub_etat()))
msg = json.loads(r.recv(65535))
check("message", msg["id"] == "xtouch-lv1" and msg["niveau"] == "vert" and msg["details"][0] == ["LV1", "connected (FOH-PC-1)"])
check("sans hub : rien", not superhub_client.Rapporteur("xtouch-lv1", adresse="").actif)

# arrêt propre par l'événement du hub
if sys.platform == "win32":
    D.STOP.clear()
    check("écoute", superhub_client.ecouter_arret("xtouch-lv1", D.STOP.set))
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenEventW.restype = ctypes.c_void_p
    h = k32.OpenEventW(0x0002, False, superhub_client.nom_evenement("xtouch-lv1"))
    check("événement ouvert", bool(h))
    k32.SetEvent(ctypes.c_void_p(h))
    check("STOP posé", D.STOP.wait(2))
    D.STOP.clear()

print("test_superhub :", "OK" if ok else "ÉCHEC " + ", ".join(why))
sys.exit(0 if ok else 1)
