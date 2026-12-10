"""Gains liés à la session LV1 (3.3) : titre de la LV1, enregistrement / chargement, question, rappel.

Logique seule (lv1/showsession.py), avec de fausses consoles : aucun fichier de la LV1, aucun réseau.
    py tests/test_lv1_sessions.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lv1 import showsession as S  # noqa: E402

ok, pourquoi = True, []


def check(nom, cond, detail=""):
    global ok
    if not cond:
        pourquoi.append("%s %s" % (nom, detail))
    ok = ok and bool(cond)


# 1. titre de la fenêtre
check("titre", S.parse_title("eMotion LV1 : SpectacleDanseReineDesNeiges*") == ("SpectacleDanseReineDesNeiges", True))
check("titre propre", S.parse_title("eMotion LV1 : Studio-Js") == ("Studio-Js", False))
check("titre sans session", S.parse_title("eMotion LV1") == (None, False))
check("autre fenêtre", S.parse_title("MIXER2") == (None, False) and S.parse_title(None) == (None, False))

# 2. événements
W = S.Watcher(fresh_s=20)
mt = {}
f = lambda n: mt.get(n)                                               # noqa: E731
check("lancé sur une session modifiée : rien", W.feed("eMotion LV1 : Show*", 1000, f) == [])
mt["Show"] = 1005
check("Ctrl+S : enregistrement", W.feed("eMotion LV1 : Show", 1006, f) == [("save", "Show")])
check("rien ne change : rien", W.feed("eMotion LV1 : Show", 1007, f) == [])
mt["Autre"] = 10
check("autre session chargée", W.feed("eMotion LV1 : Autre", 1100, f) == [("load", "Autre")])
check("modifiée", W.feed("eMotion LV1 : Autre*", 1101, f) == [])
mt["Autre 2"] = 1200
check("Save As", W.feed("eMotion LV1 : Autre 2", 1201, f) == [("save", "Autre 2")])
W.feed("eMotion LV1 : Autre 2*", 1300, f)
check("rechargée sans enregistrer : chargement", W.feed("eMotion LV1 : Autre 2", 1400, f) == [("load", "Autre 2")])
mt["Autre 2"] = 1500
check("réenregistrée sans étoile", W.feed("eMotion LV1 : Autre 2", 1501, f) == [("save", "Autre 2")])
check("titre absent un instant : rien oublié", W.feed(None, 1600, f) == [] and W.name == "Autre 2")
check("LV1 fermée (titre absent > 30 s)", W.feed(None, 1640, f) == [] and W.name is None)
check("LV1 rouverte, session déjà modifiée : chargement",
      W.feed("eMotion LV1 : Show*", 1700, f) == [("load", "Show")])
W.feed("eMotion LV1 : Show", 1701, f)
W.feed("eMotion LV1 : Clé USB", 1800, f)
W.feed("eMotion LV1 : Clé USB*", 1801, f)
check("enregistrée hors du dossier des sessions", W.feed("eMotion LV1 : Clé USB", 1802, f) == [("save", "Clé USB")])
W2 = S.Watcher()
check("1re vue, session propre : chargement", W2.feed("eMotion LV1 : Show", 5000, f) == [("load", "Show")])

# 2 bis. relevé réel du 2026-12-09 chez Joseph (enregistreur : titre de la LV1 et écritures des .emo, secondes)
T0 = "eMotion LV1 : STUDIO_PAVJS_TEMPLATE_0"
SJ = "eMotion LV1 : Studio-Js"
emo = {"STUDIO_PAVJS_TEMPLATE_0": 100.0, "Studio-Js": 50.0}
releve = [(1000.0, T0 + "*"), (1093.3, None), (1100.0, T0 + "*"), (1108.5, None), (1110.0, SJ + "*"),
          (1134.2, None), (1136.4, SJ + "*"), (1146.2, None), (1147.6, T0 + "*"), (1196.0, None),
          (1202.9, T0 + "*"), (1213.1, T0, 1213.1), (1240.4, T0 + "*")]
W3 = S.Watcher()
vus = []
for x in releve:
    if len(x) == 3:
        emo["STUDIO_PAVJS_TEMPLATE_0"] = x[2]                # Save : .emo écrit en même temps que l'étoile part
    for now in (x[0], x[0] + 0.5):                           # lu deux fois (boucle de 1 s), comme dans l'appli
        vus += W3.feed(x[1], now, emo.get)
check("relevé réel : Studio-Js chargée, TEMPLATE_0 rechargée, puis Save", vus == [
    ("load", "Studio-Js"), ("load", "STUDIO_PAVJS_TEMPLATE_0"), ("save", "STUDIO_PAVJS_TEMPLATE_0")], vus)
# même chose, mais « Save changes? » -> Yes en quittant TEMPLATE_0 : .emo écrit pendant le chargement de Studio-Js
W4 = S.Watcher()
emo = {"STUDIO_PAVJS_TEMPLATE_0": 100.0, "Studio-Js": 50.0}
vus = W4.feed(T0 + "*", 1000, emo.get) + W4.feed(None, 1108, emo.get)
emo["STUDIO_PAVJS_TEMPLATE_0"] = 1109.0
vus += W4.feed(SJ + "*", 1110, emo.get)
check("Yes à « Save changes? » en partant : la session quittée garde ses gains",
      vus == [("save", "STUDIO_PAVJS_TEMPLATE_0"), ("load", "Studio-Js")], vus)

# 2 ter. fichier à côté de chaque .emo (3.3.0-a3) : dossier temporaire, jamais le vrai dossier des sessions
d2 = tempfile.mkdtemp()
try:
    sess, central = os.path.join(d2, "Sessions"), os.path.join(d2, "scenes", S.SESSIONS_FILE)
    os.makedirs(sess)
    os.makedirs(os.path.dirname(central))
    open(os.path.join(sess, "Concert.emo"), "wb").close()
    S.Store(central).put("Concert", {"gains": {"0": 1.0}})                 # gardée avant la 3.3.0-a3
    st = S.SidecarStore(central, folder=sess)
    check("ancienne fiche encore lue", st.get("Concert")["gains"] == {"0": 1.0})
    st.put("Concert", {"gains": {"0": 5.0}, "routing": []})
    side = os.path.join(sess, "Concert" + S.SIDECAR_EXT)
    check("rangée à côté du .emo", os.path.isfile(side) and st.get("Concert")["gains"] == {"0": 5.0}
          and S.Store(central).get("Concert") is None)
    st.put("Clé USB", {"gains": {"0": 2.0}})                               # .emo pas dans le dossier des sessions
    check("sans .emo dans le dossier : fiche centrale", S.Store(central).get("Clé USB")["gains"] == {"0": 2.0}
          and not os.path.exists(os.path.join(sess, "Clé USB" + S.SIDECAR_EXT)))
    check("noms", st.names() == ["Clé USB", "Concert"], st.names())
    check("nom bizarre : jamais hors du dossier", st.sidecar("..\\x") is None and st.sidecar("a/b") is None)
    check("supprimée", st.delete("Concert") and not os.path.exists(side) and st.get("Concert") is None)
    check("le .emo n'est jamais touché", os.listdir(sess) == ["Concert.emo"])
finally:
    shutil.rmtree(d2, ignore_errors=True)

# 3. lien complet avec de fausses consoles
d = tempfile.mkdtemp()
try:
    con = {"gains": [10.0, 20.0, None], "phantom": [0, 1, None], "routing": {"192.0.2.19": {"/config/routing/IN": "A"}}}
    rappels, journal = [], []
    title = ["eMotion LV1 : Show*"]
    clock = [1000.0]

    def capture():
        if all(g is None for g in con["gains"]):
            return None
        return {"gains": {str(i): g for i, g in enumerate(con["gains"]) if g is not None},
                "phantom": {str(i): p for i, p in enumerate(con["phantom"]) if p is not None},
                "names": {}, "info": {},
                "routing": [{"key": k, "n": 0, "ip": k, "name": "X32", "nodes": dict(v)}
                            for k, v in con["routing"].items()]}

    def current():
        return list(con["gains"]), list(con["phantom"]), {k: dict(v) for k, v in con["routing"].items()}

    def recall(entry, phantom, routing):
        rappels.append((entry["name"], phantom, routing))
        for k, v in entry["gains"].items():
            con["gains"][int(k)] = v
        return {"sent_gain": len(entry["gains"])}

    L = S.SessionLink(S.Store(os.path.join(d, S.SESSIONS_FILE)), lambda: title[0], f, capture, current, recall,
                      log=journal.append, clock=lambda: clock[0], auto=False)
    L.tick()
    check("lien : lancé sur session modifiée", L.status()["offer"] is None and not L.status()["stored"])
    mt["Show"] = clock[0] = 2000.0
    title[0] = "eMotion LV1 : Show"
    L.tick()
    check("lien : enregistré avec la session", L.status()["stored"] and L.store.get("Show")["gains"] == {"0": 10.0, "1": 20.0})
    check("lien : routing gardé", L.store.get("Show")["routing"][0]["nodes"] == {"/config/routing/IN": "A"})
    n = L.status()["notice"]
    check("lien : notification d'enregistrement", n and n["kind"] == "save" and n["ok"] and n["gains"] == 2
          and n["routing_names"] == ["X32"], n)
    L.save(why="by hand")
    check("lien : enregistrement par le menu : pas de 2e notification", L.status()["notice"]["id"] == n["id"])
    # concert suivant : la console a bougé, on recharge « Show »
    con["gains"][0], con["phantom"][1], con["routing"]["192.0.2.19"]["/config/routing/IN"] = 30.0, 0, "B"
    title[0] = "eMotion LV1 : Autre"
    clock[0] = 3000.0
    L.tick()
    title[0] = "eMotion LV1 : Show"
    clock[0] = 4000.0
    L.tick()
    o = L.status()["offer"]
    check("lien : question au chargement", o and o["name"] == "Show" and o["diff"]["gains"] == [0]
          and o["diff"]["phantom_on"] == [1] and o["diff"]["routing"] == ["192.0.2.19"], o)
    check("lien : mauvaise question refusée", not L.answer("xx", True)["ok"])
    r = L.answer(o["id"], True)
    check("lien : rappel", r["ok"] and r["recalled"] and rappels == [("Show", True, True)] and con["gains"][0] == 10.0)
    check("lien : question close", L.status()["offer"] is None)
    # rechargée alors que la console est déjà à jour (gains) : seule la différence restante compte
    con["phantom"][1] = 1
    con["routing"]["192.0.2.19"]["/config/routing/IN"] = "A"
    title[0] = "eMotion LV1 : Autre"
    L.tick()
    title[0] = "eMotion LV1 : Show"
    L.tick()
    check("lien : console déjà à jour -> pas de question", L.status()["offer"] is None)
    # consoles pas encore lues : on attend
    con["gains"] = [None, None, None]
    title[0] = "eMotion LV1 : Autre"
    L.tick()
    title[0] = "eMotion LV1 : Show"
    L.tick()
    check("lien : consoles pas lues -> attente", L.status()["offer"] is None and L.pending_load == "Show")
    con["gains"] = [12.0, 20.0, None]
    L.tick()
    o = L.status()["offer"]
    check("lien : consoles lues -> question", o and o["diff"]["gains"] == [0])
    r = L.answer(o["id"], False)
    check("lien : « Not now » ne rappelle rien", r["ok"] and not r["recalled"] and len(rappels) == 1)
    # plus tard, menu « Recall LV1 session gains… » : même question, puis rappel
    r = L.ask_now()
    o = r.get("offer")
    check("à la demande : question reposée", r["ok"] and o and o["diff"]["gains"] == [0] and L.status()["offer"] == o, r)
    r = L.answer(o["id"], True)
    check("à la demande : rappel", r["recalled"] and len(rappels) == 2 and con["gains"][0] == 10.0)
    r = L.ask_now()
    check("à la demande : console déjà à jour", r["ok"] and r.get("same") and L.status()["offer"] is None, r)
    # session sans gains gardés : rien
    title[0] = "eMotion LV1 : Nouvelle"
    L.tick()
    check("lien : session inconnue -> rien", L.status()["offer"] is None and L.last["stored"] is False)
    check("à la demande, session sans gains : message", not L.ask_now()["ok"])
    # enregistrement sans console : rien gardé
    con["gains"] = [None, None, None]
    check("lien : sans console, rien gardé", not L.save("Nouvelle")["ok"] and L.store.get("Nouvelle") is None)
    # fichier relu
    check("store relu", S.Store(os.path.join(d, S.SESSIONS_FILE)).names() == ["Show"])
finally:
    shutil.rmtree(d, ignore_errors=True)

print("OK" if ok else "ÉCHEC : " + " | ".join(pourquoi))
sys.exit(0 if ok else 1)
