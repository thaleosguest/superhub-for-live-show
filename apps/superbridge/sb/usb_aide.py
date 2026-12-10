"""Programme d'aide USB (0.4.0) : tient les ports MIDI Windows des X-Touch pour le super bridge.

Pourquoi un programme à part : dans un programme déjà lancé, le MIDI de Windows (winmm) ne voit ni débranchement ni
rebranchement (liste figée) ; rouvrir la X-Touch rebranchée échoue (« Undefined external error ») ou bloque (essai de
Joseph du 2026-12-08 : cœur figé à 01:21:25). Un programme fraîchement lancé, lui, voit la liste à jour. Le super
bridge (``sb/liaison.py``, ``LiaisonUsb``) relance donc ce programme à chaque branchement / débranchement.

Lancé par ``superbridge.py --usb-aide PORT`` (ou ``SuperBridge.exe --usb-aide PORT``) : il se connecte en TCP à
127.0.0.1:PORT, lit une ligne JSON ``{"devices": [{"kind", "usb_port"}, ...]}``, ouvre les ports trouvés puis relaie.

Trames dans les deux sens : type (1 octet), unité (1 octet), longueur (2 octets, gros-boutiste), données.
  super bridge -> aide : M = message MIDI à envoyer
  aide -> super bridge : U = surface ouverte (nom du port) ; A = pas ouverte (raison) ; P = perdue (envoi refusé) ;
                         I = message MIDI reçu (status, d1, d2)
"""
import json
import queue
import socket
import struct
import threading
import time

ENTETE = struct.Struct(">cBH")


def trame(kind, unit, data=b""):
    return ENTETE.pack(kind, unit, len(data)) + bytes(data)


def lire_exact(sock, n):
    buf = b""
    while len(buf) < n:
        b = sock.recv(n - len(buf))
        if not b:
            raise EOFError("connexion fermée")
        buf += b
    return buf


def lire_trame(sock):
    kind, unit, n = ENTETE.unpack(lire_exact(sock, ENTETE.size))
    return kind, unit, lire_exact(sock, n) if n else b""


class Faux:
    """MIDI simulé (essais seulement : ``"faux": true`` dans la ligne JSON) ; écrit ce qu'il reçoit dans ``recu``."""

    def __init__(self, events=None):
        self.events, self.recu = events, []

    def list(self):
        return [(0, "X-Touch"), (1, "X-Touch-Ext")]

    def open(self, index, unit=None):
        return index

    def close(self, h):
        pass

    def short(self, h, st, d1, d2=0):
        self.events.put((h, st, d1, d2, time.time()))                  # écho : chaque message revient en entrée

    def long(self, h, data):
        self.recu.append(bytes(data))


def principal(port, midi_out=None, midi_in=None):
    """Corps du programme d'aide. ``midi_out`` / ``midi_in`` (fabrique : file -> entrée) remplaçables (essais)."""
    from sb.liaison import port_usb
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(None)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    ligne = b""
    while not ligne.endswith(b"\n"):
        b = sock.recv(1)
        if not b:
            return 0
        ligne += b
    init = json.loads(ligne.decode("utf-8"))
    devices = init["devices"]
    events = queue.Queue()
    if init.get("faux"):
        midi_out = midi_out or Faux(events)
        midi_in = midi_in or (lambda q: midi_out)
    elif midi_out is None:
        from xtlv1 import winmidi
        midi_out, midi_in = winmidi.WinMidiOut(), midi_in or winmidi.WinMidiIn
    inp = midi_in(events)
    verrou = threading.Lock()

    def envoyer(kind, unit, data=b""):
        with verrou:
            sock.sendall(trame(kind, unit, data))

    outs, ins = midi_out.list(), inp.list()
    h_out, h_in = [None] * len(devices), [None] * len(devices)
    for i, d in enumerate(devices):
        nom = d.get("usb_port", "")
        po, pi = port_usb(outs, d["kind"], nom), port_usb(ins, d["kind"], nom)
        if po is None or pi is None:
            envoyer(b"A", i, ("pas de port USB %s" % (("« %s »" % nom) if nom else "X-Touch trouvé")).encode("utf-8"))
            continue
        try:
            h = midi_out.open(po[0])
        except OSError as e:
            texte = ("port USB « %s » déjà ouvert par un autre programme (XTouch-LV1 sans --sans-usb, QLC+, la LV1 ?)"
                     % po[1]) if "déjà ouvert" in str(e) else "port USB « %s » refusé (%s)" % (po[1], e)
            envoyer(b"A", i, texte.encode("utf-8"))
            continue
        try:
            h_in[i] = inp.open(pi[0], i)
        except OSError as e:
            midi_out.close(h)
            envoyer(b"A", i, ("entrée USB « %s » refusée (%s)" % (pi[1], e)).encode("utf-8"))
            continue
        h_out[i] = h
        envoyer(b"U", i, po[1].encode("utf-8"))

    fin = threading.Event()

    def entrees():                                        # MIDI reçu -> super bridge
        while not fin.is_set():
            try:
                unit, st, d1, d2, _t = events.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                envoyer(b"I", unit, bytes((st, d1, d2)))
            except OSError:
                fin.set()
    threading.Thread(target=entrees, daemon=True).start()

    perdu = [False] * len(devices)
    try:
        while not fin.is_set():
            kind, unit, data = lire_trame(sock)
            if kind != b"M" or unit >= len(devices) or h_out[unit] is None or perdu[unit] or not data:
                continue
            try:
                if data[0] == 0xF0:
                    midi_out.long(h_out[unit], data)
                else:
                    midi_out.short(h_out[unit], data[0], data[1] if len(data) > 1 else 0,
                                   data[2] if len(data) > 2 else 0)
            except OSError as e:
                perdu[unit] = True
                envoyer(b"P", unit, (str(e) or "envoi refusé").encode("utf-8"))
    except (EOFError, OSError):
        pass                                              # super bridge arrêté ou aide remplacée : on ferme tout
    finally:
        fin.set()
        for i in range(len(devices)):
            for h, close in ((h_in[i], getattr(inp, "close", None)), (h_out[i], midi_out.close)):
                if h is not None and close is not None:
                    try:
                        close(h)
                    except OSError:
                        pass
        try:
            sock.close()
        except OSError:
            pass
    return 0
