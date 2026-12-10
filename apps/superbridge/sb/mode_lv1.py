"""Mode LV1 : la surface est prêtée à XTouch-LV1 (inchangé) par son relais réseau ``netmidi`` (TCP 9310).

Le cœur se présente comme un relais ``netmidi.Relay`` (le vrai, code commun avec XTouch-LV1) dont les « ports
MIDI » sont les images de ce mode : XTouch-LV1 croit parler à une X-Touch + Extender branchées sur un autre PC.

- XTouch-LV1 doit tourner sur le PC de la LV1 avec ``--attendre --sans-usb --sans-recherche --rtpmidi aucun``
  (sinon il prend lui-même les X-Touch au cœur).
- Noms annoncés : « X-TOUCH » et « X-TOUCH-EXT » (XTouch-LV1 les reconnaît par ces noms).
- Mode caché : XTouch-LV1 continue d'écrire dans l'image (moteurs, écrans, LED) ; il ne reçoit rien.
"""
import json
import queue
import socket
import threading
import time

import netmidi                                    # code commun (dossier commun\ du dépôt)

from .coeur import Mode

VERSION = "superbridge 0.1"
NOMS = {"main": "X-TOUCH", "ext": "X-TOUCH-EXT"}
# Touches dont se sert XTouch-LV1 0.9.3 (surface/notes.py) : LED allumée tant qu'elles sont appuyées (cœur, 0.3.8).
# Tranches (REC / SOLO / MUTE / SELECT) sur les deux unités ; le reste sur la X-Touch principale.
TOUCHES_TRANCHES = range(0x00, 0x20)
TOUCHES_MAIN = frozenset([0x28, 0x29, 0x2A] + list(range(0x2E, 0x3E)) + [0x3F, 0x40, 0x43, 0x45, 0x46, 0x4F, 0x50, 0x53]
                         + list(range(0x54, 0x60)) + list(range(0x60, 0x66)))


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
    """« Sorties MIDI » du relais : ce qu'envoie XTouch-LV1 va dans les images du mode."""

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


class ModeLV1(Mode):
    nom, titre = "lv1", "LV1"

    def __init__(self, host, port=netmidi.PORT, log=print):
        super().__init__()
        self.host, self.port, self.log = host, port, log
        self.unite_relais = {}
        self.entrees = queue.Queue()                      # lue par Relay._forward quand il est connecté
        self.stop_evt = threading.Event()
        self.relay = None
        self.thread = None
        self.connecte = None                              # adresse de XTouch-LV1 affichée dans l'image
        self.surface_envoyee = None                       # (connexion, état) déjà annoncé à XTouch-LV1

    def demarrer(self):
        self.relay = netmidi.Relay([self.host], socket.gethostname(), VERSION, _Sorties(self), lambda: _Entrees(self),
                                   pick_ports, self.stop_evt, log=self._log_relais, port=self.port)
        self.thread = threading.Thread(target=self.relay.run, args=(self.entrees,), daemon=True, name="relais-lv1")
        self.thread.start()
        self._attente()

    def _log_relais(self, msg):
        """Le relais répète « injoignable » toutes les 5 s : une seule fois par changement."""
        if msg != getattr(self, "_dernier", None):
            self._dernier = msg
            self.log(msg)

    def arreter(self):
        self.stop_evt.set()
        if self.thread:
            self.thread.join(3)

    def assignee(self, unit, note):
        if note in TOUCHES_TRANCHES:
            return True
        return self.core.units[unit].kind == "main" and note in TOUCHES_MAIN

    def entree(self, unit, st, d1, d2, now):
        k = self.unite_relais.get(unit)
        if k is not None and self.relay is not None and self.relay.sock is not None:
            self.entrees.put((k, st, d1, d2, time.time()))

    def tick(self, now):
        ip = self.relay.connected_to if self.relay else None
        if ip != self.connecte:
            self.connecte = ip
            if ip:
                self.log("LV1 : XTouch-LV1 joint (%s:%d)" % (ip, self.port))
            else:
                self.log("LV1 : XTouch-LV1 absent (%s:%d)" % (self.host, self.port))
                self._attente()
        if not ip:
            while not self.entrees.empty():               # rien d'ancien ne doit partir à la connexion
                try:
                    self.entrees.get_nowait()
                except queue.Empty:
                    break
        self._annoncer()

    def _annoncer(self):
        """État de la bascule (``Coeur.surface``) envoyé à XTouch-LV1 (trame E, 0.9.3 : son overlay montre « WAIT 3 »
        puis « READY » à la place des noms de pistes) ; renvoyé à chaque nouvelle connexion. Ignoré avant 0.9.3."""
        r, surf = self.relay, self.core.surface
        if r is None or surf is None:
            return
        with r.lock:
            sock = r.sock
            if sock is None or self.surface_envoyee == (sock, surf):
                return
            try:
                sock.sendall(netmidi.frame(b"E", json.dumps(surf).encode("utf-8")))
            except OSError:
                return                                    # connexion perdue : le relais la refait, on renverra
            self.surface_envoyee = (sock, dict(surf))

    def _attente(self):
        top = "WAITING FOR XTOUCH-LV1".center(56)
        bot = ("%s:%d" % (self.host, self.port)).center(56)
        for u, unit in enumerate(self.core.units):
            for off, text in ((0, top), (56, bot if unit.kind == "main" else " " * 56)):
                self.ecrire(u, (0xF0, 0, 0, 0x66, unit.dev_id, 0x12, off) + tuple(text.encode("ascii")) + (0xF7,))

    def etat(self):
        return ("XTouch-LV1 %s" % self.connecte) if self.connecte else ("waiting for XTouch-LV1 %s:%d" % (self.host, self.port))
