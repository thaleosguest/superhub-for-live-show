"""Gains X32 liés à la session LV1 (3.3, demande de Joseph du 2026-12-09).

« Les gains s'enregistrent avec la session LV1 ; quand je rappelle une session, ça rappelle les gains de la X32 avec
son routing. »

- Session ouverte : lue dans le TITRE de la fenêtre principale de la LV1 (« eMotion LV1 : Nom* », étoile = changements
  non enregistrés ; relevé le 2026-12-09, LV1 V17). Aucun fichier de la LV1 n'est ouvert : seule la date d'un
  ``.emo`` est lue (os.stat, sans l'ouvrir) pour distinguer un enregistrement d'un chargement.
- Enregistrer la session dans la LV1 (étoile qui disparaît, ou « Save As » : nouveau nom dont le ``.emo`` vient d'être
  écrit) -> les gains, 48 V, noms et le routing de toutes les consoles sont gardés sous ce nom
  (3.3.0-a3 : ``<nom>.x32gains.json`` à côté du ``<nom>.emo`` ; ``lv1_sessions.json`` avec les scènes si le .emo
  n'est pas dans le dossier des sessions).
- Charger une session (nouveau nom, ou même nom rechargé : ``.emo`` pas récent) -> si des gains ont été gardés pour
  elle et diffèrent de la console, une question sur le float (« Recall » / « Not now ») ; rien sans confirmation.

Ce module ne connaît ni Qt ni le réseau : ``SessionLink`` reçoit ses fonctions (titre, date du .emo, lecture et
rappel des consoles), testé par ``tests/test_lv1_sessions.py``.
"""
import json
import os
import threading
import time
import uuid
from datetime import datetime

TITLE_PREFIX = "eMotion LV1"
SESSIONS_DIR = r"C:\Users\Public\Waves Audio\eMotion\Sessions"
SESSIONS_FILE = "lv1_sessions.json"
FRESH_S = 20.0            # .emo écrit il y a moins de FRESH_S s = enregistrement (Save / Save As), sinon chargement
ABSENT_S = 30.0          # fenêtre LV1 sans titre « eMotion LV1 : … » plus longtemps = LV1 fermée (chargement : 1 à 7 s)


def parse_title(title):
    """« eMotion LV1 : Nom* » -> ("Nom", True) ; « eMotion LV1 » seul ou autre fenêtre -> (None, False)."""
    t = (title or "").strip()
    if not t.startswith(TITLE_PREFIX):
        return None, False
    rest = t[len(TITLE_PREFIX):].strip()
    if not rest.startswith(":"):
        return None, False
    name = rest[1:].strip()
    dirty = name.endswith("*")
    name = name.rstrip("*").strip()
    return (name or None), (dirty if name else False)


def emo_mtime(name, folder=SESSIONS_DIR):
    """Date d'écriture du .emo de la session (sans l'ouvrir), None s'il n'est pas dans le dossier des sessions."""
    if not name:
        return None
    try:
        return os.stat(os.path.join(folder, name + ".emo")).st_mtime
    except (OSError, ValueError):
        return None


class Watcher:
    """Suit le titre de la LV1 et en tire des événements ("load" | "save", nom)."""

    def __init__(self, fresh_s=FRESH_S, absent_s=ABSENT_S):
        self.fresh_s, self.absent_s = fresh_s, absent_s
        self.name, self.dirty, self.mtime = None, False, None
        self.started = False                     # une session a déjà été vue depuis le lancement de l'appli
        self.absent_since = None

    def feed(self, title, now, mtime_of):
        """title : titre de la fenêtre LV1 (None = pas de fenêtre « eMotion LV1 … ») ; now : time.time() ;
        mtime_of(nom) -> date du .emo.

        Relevé du 2026-12-09 (LV1 V17, enregistreur) : pendant un chargement (et quand la LV1 ouvre certaines
        fenêtres), la fenêtre principale perd son titre 1 à 7 s ; une session chargée arrive souvent déjà avec
        l'étoile ; Save = étoile partie et .emo écrit au même instant ; un chargement n'écrit aucun .emo."""
        name, dirty = parse_title(title)
        if name is None:
            if self.absent_since is None:
                self.absent_since = now
            elif now - self.absent_since > self.absent_s:   # LV1 fermée : la session vue ensuite sera un chargement
                self.name, self.dirty, self.mtime = None, False, None
            return []
        self.absent_since = None
        mt = mtime_of(name)
        fresh = mt is not None and now - mt <= self.fresh_s
        ev = []
        if name != self.name and self.name is None and dirty and not self.started:
            pass                                                 # appli lancée sur une session en cours : rien
        elif name != self.name:
            # « Save changes? » -> Yes en quittant la session précédente : son .emo a été réécrit -> elle garde les
            # gains (la console n'a pas encore bougé : rien n'est rappelé sans question)
            if self.name is not None and self.mtime is not None:
                prev = mtime_of(self.name)
                if prev is not None and prev > self.mtime + 0.5:
                    ev.append(("save", self.name))
            ev.append(("save" if (fresh and not dirty and self.name is not None) else "load", name))
        elif self.dirty and not dirty:
            # étoile partie : Ctrl+S, ou session rechargée (son .emo n'a pas été réécrit) ; .emo hors du dossier des
            # sessions (clé USB…) : Ctrl+S, bien plus courant qu'un rechargement de la même session
            ev.append(("save" if (fresh or mt is None) else "load", name))
        elif not dirty and mt is not None and self.mtime is not None and mt > self.mtime + 0.5:
            ev.append(("save", name))                            # réenregistrée sans étoile avant
        self.name, self.dirty, self.mtime, self.started = name, dirty, mt, True
        return ev


class Store:
    """lv1_sessions.json : {"version": 1, "sessions": {nom: {gains, phantom, names, info, routing, saved}}}."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.items = {}
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            self.items = dict(d.get("sessions") or {}) if isinstance(d, dict) else {}
        except FileNotFoundError:
            self.items = {}
        except (OSError, ValueError):
            try:
                os.replace(self.path, self.path + ".corrompu-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
            except OSError:
                pass
            self.items = {}

    def _write(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "sessions": self.items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def get(self, name):
        with self.lock:
            e = self.items.get(name)
            return json.loads(json.dumps(e)) if e else None

    def put(self, name, entry):
        e = dict(entry, name=name, saved=datetime.now().isoformat(timespec="seconds"))
        with self.lock:
            self.items[name] = e
            self._write()
        return e

    def delete(self, name):
        with self.lock:
            if self.items.pop(name, None) is None:
                return False
            self._write()
            return True

    def names(self):
        with self.lock:
            return sorted(self.items)


SIDECAR_EXT = ".x32gains.json"


class SidecarStore:
    """3.3.0-a3 (demande de Joseph du 2026-12-09 : « à côté de chaque .emo ») : les gains d'une session sont rangés
    dans ``<nom>.x32gains.json`` à côté de son ``<nom>.emo`` (dossier des sessions de la LV1), pour voyager avec elle
    (copie sur un autre PC, clé USB). On n'y écrit que NOS fichiers ; aucun fichier de la LV1 n'est ouvert.
    Session dont le .emo n'est pas dans ce dossier (enregistrée ailleurs) : ``lv1_sessions.json`` (avec les scènes),
    lu aussi pour les sessions gardées avant la 3.3.0-a3. Même interface que ``Store``."""

    def __init__(self, central_path, folder=SESSIONS_DIR):
        self.central = Store(central_path)
        self.path = central_path                   # copié avec les scènes au changement de dossier
        self.folder = folder
        self.lock = threading.RLock()

    def sidecar(self, name):
        """Chemin du fichier à côté du .emo, None si le .emo n'est pas dans le dossier des sessions."""
        if not name or os.path.basename(name) != name or name in (".", ".."):
            return None
        if not os.path.isfile(os.path.join(self.folder, name + ".emo")):
            return None
        return os.path.join(self.folder, name + SIDECAR_EXT)

    def get(self, name):
        p = self.sidecar(name)
        if p:
            try:
                with open(p, "r", encoding="utf-8-sig") as f:
                    d = json.load(f)
                if isinstance(d, dict) and d.get("gains") is not None:
                    return d
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                try:
                    os.replace(p, p + ".corrompu-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
                except OSError:
                    pass
        return self.central.get(name)

    def put(self, name, entry):
        p = self.sidecar(name)
        if not p:
            return self.central.put(name, entry)
        e = dict(entry, name=name, saved=datetime.now().isoformat(timespec="seconds"), version=1,
                 app="X/M32 Gain Recall")
        with self.lock:
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(e, f, ensure_ascii=False, indent=1)
            os.replace(tmp, p)
        if self.central.get(name):
            self.central.delete(name)              # plus d'ancienne copie qui ferait doublon
        return e

    def delete(self, name):
        done = False
        p = self.sidecar(name)
        if p and os.path.isfile(p):
            try:
                os.remove(p)
                done = True
            except OSError:
                pass
        return self.central.delete(name) or done

    def names(self):
        out = set(self.central.names())
        try:
            for n in os.listdir(self.folder):
                if n.endswith(SIDECAR_EXT):
                    out.add(n[:-len(SIDECAR_EXT)])
        except OSError:
            pass
        return sorted(out)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def diff(entry, gains, phantom, routing_now):
    """Ce qu'un rappel changerait. gains / phantom : listes globales actuelles (None = pas lu) ; routing_now :
    {clé console: {chemin: valeur} ou None}. Renvoie {"gains": [i…], "phantom_on": [i…], "phantom_off": [i…],
    "routing": [clé…], "unread": n} (préamplis globaux, 0-based)."""
    out = {"gains": [], "phantom_on": [], "phantom_off": [], "routing": [], "unread": 0}
    for k, v in (entry.get("gains") or {}).items():
        i = int(k)
        cur = gains[i] if i < len(gains) else None
        if cur is None:
            out["unread"] += 1
        elif abs(cur - float(v)) > 0.05:
            out["gains"].append(i)
    for k, v in (entry.get("phantom") or {}).items():
        i = int(k)
        cur = phantom[i] if i < len(phantom) else None
        if cur is not None and bool(cur) != bool(v):
            out["phantom_on" if v else "phantom_off"].append(i)
    for r in entry.get("routing") or []:
        now = routing_now.get(r.get("key"))
        if now is None:
            continue
        if any(str(now.get(p, "")).split() != str(v).split() for p, v in (r.get("nodes") or {}).items()):
            out["routing"].append(r.get("key"))
    for key in ("gains", "phantom_on", "phantom_off"):
        out[key].sort()
    return out


def has_changes(d):
    return bool(d["gains"] or d["phantom_on"] or d["phantom_off"] or d["routing"])


class SessionLink:
    """Le lien session LV1 <-> consoles. Fonctions données par l'appli :

    - title() -> titre de la fenêtre principale de la LV1, ou None si elle n'est pas ouverte ;
    - mtime_of(nom) -> date du .emo ;
    - capture() -> {"gains": {i: dB}, "phantom": {i: 0/1}, "names": {i: nom}, "info": {...}, "routing":
      [{"key", "ip", "name", "nodes"}]} ou None si aucune console n'est lue (rien n'est gardé alors) ;
    - current() -> (gains, phantom, {clé: nodes}) actuels, pour comparer ;
    - recall(entry, phantom, routing) -> résumé du rappel.
    """

    def __init__(self, store, title, mtime_of, capture, current, recall, log=print, clock=time.time, auto=True):
        self.store, self.title, self.mtime_of = store, title, mtime_of
        self.capture, self.current, self.recall_fn = capture, current, recall
        self.log, self.clock = log, clock
        self.auto = auto                   # rappel sans question au chargement d'une session (3.3.0-a5)
        self.notice = None                 # dernier rappel automatique (notification du float)
        self.watcher = Watcher()
        self.lock = threading.RLock()
        self.offer = None                  # rappel proposé, en attente de réponse
        self.pending_load = None           # session chargée, à comparer quand les consoles auront été lues
        self.last = None                   # dernier événement (affiché par le float)

    # -- boucle (1 s) ----------------------------------------------------------------------------------------------
    def tick(self):
        try:
            t = self.title()
        except Exception as e:                                   # noqa: BLE001 (fenêtre disparue pendant la lecture)
            self.log("Session LV1 : titre illisible (%s)" % e)
            return
        for kind, name in self.watcher.feed(t, self.clock(), self.mtime_of):
            if kind == "save":
                self.save(name, why="LV1 session saved")
            else:
                with self.lock:
                    self.pending_load, self.offer = name, None
        with self.lock:
            name = self.pending_load
        if name:
            self._evaluate(name)

    def _evaluate(self, name):
        entry = self.store.get(name)
        if not entry:
            with self.lock:
                self.pending_load = None
                self.last = {"t": self.clock(), "kind": "load", "name": name, "stored": False}
            return
        gains, phantom, routing = self.current()
        d = diff(entry, gains, phantom, routing)
        if d["unread"] and not d["gains"]:
            return                                               # consoles pas encore lues : on réessaie
        with self.lock:
            self.pending_load = None
            self.last = {"t": self.clock(), "kind": "load", "name": name, "stored": True}
            if not self.auto:
                self.offer = self._make_offer(name, entry, d, "chargée") if has_changes(d) else None
                return
            self.offer = None
        if has_changes(d):
            self._auto_recall(name, entry, d)

    def _auto_recall(self, name, entry, d):
        """3.3.0-a5 (demande de Joseph du 2026-12-09 : « enlever la confirmation quand on change de session, c'est
        plus naturel, mais on garde la notif ») : gains, routing et 48 V qui s'éteint rappelés tout de suite ; un 48 V
        qui s'ALLUMERAIT reste soumis à confirmation (micro ruban / dynamique non protégé : jamais sans question)."""
        on = set(d["phantom_on"])
        sans_on = dict(entry, phantom={k: v for k, v in (entry.get("phantom") or {}).items() if int(k) not in on})
        res = {}
        if d["gains"] or d["routing"] or d["phantom_off"]:
            res = self.recall_fn(sans_on, True, True)
        names = {r.get("key"): r.get("name") or r.get("key") for r in entry.get("routing") or []}
        with self.lock:
            self.notice = {"id": uuid.uuid4().hex[:8], "name": name, "gains": len(d["gains"]),
                           "routing_names": [names.get(k, k) for k in d["routing"]],
                           "phantom_off": len(d["phantom_off"]), "phantom_pending": len(on), "result": res}
            if on:
                only = {"gains": [], "phantom_on": sorted(on), "phantom_off": [], "routing": [], "unread": 0}
                self.offer = self._make_offer(name, entry, only, "chargée, +48 V à confirmer")
        self.log("Session LV1 « %s » chargée : rappel automatique (%d gains, routing %s, +48 V off %d) %s%s" % (
            name, len(d["gains"]), d["routing"] or "-", len(d["phantom_off"]), res,
            ", +48 V à allumer sur %d voies : question" % len(on) if on else ""))

    def _make_offer(self, name, entry, d, why):
        names = {r.get("key"): r.get("name") or r.get("key") for r in entry.get("routing") or []}
        self.log("Session LV1 « %s » %s : %d gains, routing %s, +48 V on %d / off %d -> question" % (
            name, why, len(d["gains"]), d["routing"] or "-", len(d["phantom_on"]), len(d["phantom_off"])))
        return {"id": uuid.uuid4().hex[:8], "name": name, "saved": entry.get("saved"),
                "diff": d, "routing_names": [names.get(k, k) for k in d["routing"]]}

    # -- actions -----------------------------------------------------------------------------------------------------
    def ask_now(self):
        """Menu du float « Recall LV1 session gains… » (3.3.0-a4, demande de Joseph : rappeler après « Not now », ou
        en rechargeant la même session) : repose la question pour la session ouverte."""
        name = self.watcher.name
        if not name:
            return {"ok": False, "error": "No LV1 session open"}
        entry = self.store.get(name)
        if not entry:
            return {"ok": False, "error": "No X32 gains saved with this session yet (save it in the LV1)"}
        gains, phantom, routing = self.current()
        d = diff(entry, gains, phantom, routing)
        if d["unread"] and not d["gains"]:
            return {"ok": False, "error": "Consoles not read yet: try again in a few seconds"}
        if not has_changes(d):
            with self.lock:
                self.offer = None
            return {"ok": True, "same": True, "name": name}
        o = self._make_offer(name, entry, d, "à la demande")
        with self.lock:
            self.offer = o
        return {"ok": True, "offer": o}

    def save(self, name=None, why="saved"):
        name = name or self.watcher.name
        if not name:
            return {"ok": False, "error": "No LV1 session open"}
        snap = self.capture()
        if not snap or not snap.get("gains"):
            self.log("Session LV1 « %s » enregistrée, mais aucune console lue : gains NON gardés" % name)
            with self.lock:
                self.last = {"t": self.clock(), "kind": "save", "name": name, "ok": False}
                if why != "by hand":                  # menu du float : il affiche lui-même sa réponse
                    self.notice = {"id": uuid.uuid4().hex[:8], "kind": "save", "name": name, "ok": False}
            return {"ok": False, "error": "No console read: X32 gains not saved"}
        e = self.store.put(name, snap)
        with self.lock:
            self.last = {"t": self.clock(), "kind": "save", "name": name, "ok": True}
            if self.offer and self.offer["name"] == name:
                self.offer = None
            if why != "by hand":                      # 3.3.0-a6 (Joseph) : notification quand Save garde les gains
                self.notice = {"id": uuid.uuid4().hex[:8], "kind": "save", "name": name, "ok": True,
                               "gains": len(snap["gains"]),
                               "routing_names": [r.get("name") or r.get("key") for r in snap.get("routing") or []]}
        self.log("Session LV1 « %s » (%s) : %d gains, %d routing gardés" % (
            name, why, len(snap["gains"]), len(snap.get("routing") or [])))
        return {"ok": True, "name": name, "saved": e["saved"]}

    def answer(self, offer_id, accept, phantom=True, routing=True):
        with self.lock:
            o = self.offer
            if not o or o["id"] != offer_id:
                return {"ok": False, "error": "Question expired"}
            self.offer = None
        if not accept:
            self.log("Session LV1 « %s » : rappel refusé" % o["name"])
            return {"ok": True, "recalled": False}
        entry = self.store.get(o["name"])
        if not entry:
            return {"ok": False, "error": "Nothing saved for this session"}
        res = self.recall_fn(entry, phantom, routing)
        self.log("Session LV1 « %s » : rappelée (%s)" % (o["name"], res))
        return {"ok": True, "recalled": True, "result": res}

    def status(self):
        with self.lock:
            name = self.watcher.name
            e = self.store.get(name) if name else None
            return {"name": name, "dirty": self.watcher.dirty, "stored": bool(e),
                    "saved": e.get("saved") if e else None, "offer": self.offer, "last": self.last,
                    "notice": self.notice, "auto": self.auto}
