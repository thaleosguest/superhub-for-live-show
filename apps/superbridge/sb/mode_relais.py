"""Mode relais : la surface est prêtée à une app X-Touch (XTouch-LV1, X-Touch – QLC+) par le relais ``netmidi``.

Le cœur se présente comme un relais ``netmidi.Relay`` (le vrai, code commun) dont les « ports MIDI » sont les images
de ce mode : l'app croit parler à une X-Touch + Extender branchées sur un autre PC. Une app = un hôte = un port TCP
(XTouch-LV1 : 9310 ; X-Touch – QLC+ : 9311).

- XTouch-LV1 doit tourner avec ``--attendre --sans-usb --sans-recherche --rtpmidi aucun`` (sinon il prend lui-même les
  X-Touch au cœur).
- Noms annoncés : « X-TOUCH » et « X-TOUCH-EXT » (les apps reconnaissent les unités par ces noms).
- Mode caché : l'app continue d'écrire dans l'image (moteurs, écrans, LED) ; elle ne reçoit rien.
- État de la bascule (``Coeur.surface``) envoyé à l'app (trame E) : overlay de XTouch-LV1, bandeau sur QLC+.
- Une app qui l'annonce (trame C, X-Touch – QLC+) relit sa source à la bascule : trame P, puis on attend sa réponse R
  (``pret``) ; elle donne aussi ses touches assignées (LED tenues). Sinon (XTouch-LV1) : ``touches`` par défaut.
"""
import json
import queue
import socket
import threading
import time

import netmidi                                    # code commun (dossier commun du dépôt)

from .coeur import Mode

VERSION = "superbridge 0.2"
NOMS = {"main": "X-TOUCH", "ext": "X-TOUCH-EXT"}
# Touches dont se sert XTouch-LV1 0.9.3 (surface/notes.py) : LED allumée tant qu'elles sont appuyées (cœur, 0.3.8).
# Tranches (REC / SOLO / MUTE / SELECT) sur les deux unités ; le reste sur la X-Touch principale.
_TRANCHES = list(range(0x00, 0x20))
TOUCHES_LV1 = {"X-TOUCH": frozenset(_TRANCHES + [0x28, 0x29, 0x2A] + list(range(0x2E, 0x3E))
                                    + [0x3F, 0x40, 0x43, 0x45, 0x46, 0x4F, 0x50, 0x53] + list(range(0x54, 0x66))),
               "X-TOUCH-EXT": frozenset(_TRANCHES)}


def pick_ports(ports, main_idx, ext_idx):
    """Repris de xtouch_probe.pick_ports (XTouch-LV1, même règle de noms)."""
    def find(pred):
        for i, name in ports:
            if pred(name.upper()):
                return i
        return None
    if main_idx is None:
        main_idx = find(lambda n: "X-TOUCH" in n.replace("XTOUCH", "X-TOUCH") and "EXT" not in n
                        and "MINI" not in n and "COMPACT" not in n)
    if ext_idx is None:
        ext_idx = find(lambda n: "X-TOUCH" in n.replace("XTOUCH", "X-TOUCH") and "EXT" in n)
    return main_idx, ext_idx


class _Sorties:
    """« Sorties MIDI » du relais : ce qu'envoie l'app va dans les images du mode."""

    def __init__(self, mode):
        self.mode = mode

    def list(self):
        return [(i, NOMS[u.kind]) for i, u in enumerate(self.mode.core.units)]

    def open(self, i):
        return i

    def short(self, h, status, d1, d2=0):
        st = status & 0xFF
        msg = bytes((st, d1 & 0x7F)) if st & 0xF0 in (0xC0, 0xD0) else bytes((st, d1 & 0x7F, d2 & 0x7F))
        self.mode.ecrire_async(h, msg)

    def long(self, h, data):
        self.mode.ecrire_async(h, bytes(data))

    def close(self, h):
        pass


class _Entrees:
    def __init__(self, mode):
        self.mode = mode

    def list(self):
        return [(i, NOMS[u.kind]) for i, u in enumerate(self.mode.core.units)]

    def open(self, i, k):
        self.mode.unite_relais[i] = k                     # notre unité i = entrée n° k du relais

    def close_all(self):
        self.mode.unite_relais.clear()


class ModeRelais(Mode):
    def __init__(self, nom, titre, appli, host, port, touches=None, extra=None, log=print):
        """``appli`` : nom de l'app (ASCII, affiché sur la X-Touch) ; ``touches`` : {nom d'unité: notes assignées}
        quand l'app ne les annonce pas ; ``extra`` : clés en plus dans la trame H (ex. {"ext_a_gauche": True})."""
        super().__init__()
        self.nom, self.titre, self.appli = nom, titre, appli
        self.host, self.port, self.log = host, port, log
        self.touches_defaut, self.extra = touches or {}, extra
        self.unite_relais = {}
        self.entrees = queue.Queue()                      # lue par Relay._forward quand il est connecté
        self.stop_evt = threading.Event()
        self.relay = None
        self.thread = None
        self.connecte = None                              # adresse de l'app affichée dans l'image
        self.surface_envoyee = None                       # (connexion, état) déjà annoncé à l'app
        self.capacites = {}                               # trame C de l'app (fil du cœur)
        self.demande = self.reponse = 0                   # n° de la dernière relecture demandée / faite

    def demarrer(self):
        self.relay = netmidi.Relay([self.host], socket.gethostname(), VERSION, _Sorties(self), lambda: _Entrees(self),
                                   pick_ports, self.stop_evt, log=self._log_relais, port=self.port, extra=self.extra)
        self.relay.on_frame = self._trame
        self.thread = threading.Thread(target=self.relay.run, args=(self.entrees,), daemon=True,
                                       name="relais-%s" % self.nom)
        self.thread.start()
        self._attente()

    def _log_relais(self, msg):
        """Le relais répète « injoignable » toutes les 5 s : une seule fois par changement."""
        if msg != getattr(self, "_dernier", None):
            self._dernier = msg
            self.log(msg)

    def _trame(self, kind, data):
        """Fil du relais : C / R passent par la file du cœur, APRÈS les écrans / LED / moteurs reçus avant."""
        try:
            obj = json.loads(bytes(data).decode("utf-8"))
        except ValueError:
            return
        if not isinstance(obj, dict):
            return
        if kind == b"C":
            self.core.poster("appel", lambda: setattr(self, "capacites", obj))
        elif kind == b"R" and isinstance(obj.get("id"), int):
            self.core.poster("appel", lambda: setattr(self, "reponse", max(self.reponse, obj["id"])))

    def arreter(self):
        self.stop_evt.set()
        if self.thread:
            self.thread.join(3)

    def disponible(self):
        return bool(self.connecte)

    def assignee(self, unit, note):
        nom = NOMS[self.core.units[unit].kind]
        touches = self.capacites.get("touches")
        return note in (touches.get(nom, ()) if isinstance(touches, dict) else self.touches_defaut.get(nom, ()))

    def preparer(self, now):
        if self.connecte and self.capacites.get("pret"):
            self.demande += 1
            if not self.relay.send_frame(b"P", json.dumps({"id": self.demande}).encode("utf-8")):
                self.reponse = self.demande               # connexion perdue : rien à attendre

    def pret(self, now):
        return not self.connecte or self.reponse >= self.demande

    def entree(self, unit, st, d1, d2, now):
        k = self.unite_relais.get(unit)
        if k is not None and self.relay is not None and self.relay.sock is not None:
            self.entrees.put((k, st, d1, d2, time.time()))

    def tick(self, now):
        ip = self.relay.connected_to if self.relay else None
        if ip != self.connecte:
            self.connecte = ip
            if ip:
                self.log("%s : %s joint (%s:%d)" % (self.titre, self.appli, ip, self.port))
            else:                                         # (sa trame C peut arriver avant qu'on voie la connexion)
                self.capacites, self.reponse = {}, self.demande   # l'app suivante redira ce qu'elle sait
                self.log("%s : %s absent (%s:%d)" % (self.titre, self.appli, self.host, self.port))
                self._attente()
        if not ip:
            while not self.entrees.empty():               # rien d'ancien ne doit partir à la connexion
                try:
                    self.entrees.get_nowait()
                except queue.Empty:
                    break
        self._annoncer()

    def _annoncer(self):
        """État de la bascule (``Coeur.surface``) envoyé à l'app (trame E : overlay de XTouch-LV1 0.9.3, bandeau de
        X-Touch – QLC+) ; renvoyé à chaque nouvelle connexion. Ignoré par XTouch-LV1 avant 0.9.3."""
        r, surf = self.relay, self.core.surface
        if r is None or surf is None:
            return
        with r.lock:
            sock = r.sock
        if sock is None or self.surface_envoyee == (sock, surf):
            return
        if r.send_frame(b"E", json.dumps(surf).encode("utf-8")):
            self.surface_envoyee = (sock, dict(surf))     # sinon : connexion perdue, renvoyé à la suivante

    def _attente(self):
        top = ("WAITING FOR %s" % self.appli.upper()).center(56)[:56]
        bot = ("%s:%d" % (self.host, self.port)).center(56)
        for u, unit in enumerate(self.core.units):
            for off, text in ((0, top), (56, bot if unit.kind == "main" else " " * 56)):
                self.ecrire(u, (0xF0, 0, 0, 0x66, unit.dev_id, 0x12, off) + tuple(text.encode("ascii", "replace"))
                            + (0xF7,))

    def etat(self):
        if self.connecte:
            return "%s %s" % (self.appli, self.connecte)
        return "waiting for %s %s:%d" % (self.appli, self.host, self.port)
