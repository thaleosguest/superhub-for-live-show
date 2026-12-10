"""Lien avec QLC+ 5.3.1 par son accès web (``qlcplus5.exe -w``, port 9999) : Python standard seulement.

Formats vérifiés dans les sources (tag QLC+_5.3.1, ``webaccess/src/webaccess-qml.cpp``) :
- ``GET /vc.json`` : toute la console virtuelle (pages, frames, widgets : id, type, caption, page, geometry,
  bgColor, value, currentPage, totalPages, steps…).
- WebSocket ``/qlcplusWS``, texte séparé par « | ». Envoi : ``<id>|<0-255>`` (fader ; bouton : >0 appuyé),
  ``<id>|NEXT_PG|PREV_PG|PAGE|n`` (frame), ``<id>|PLAY|STOP|PREV|NEXT`` (cue list), ``GM_VALUE|v``.
  Reçu (diffusé à tous les clients) : ``<id>|SLIDER|v|affichage``, ``<id>|BUTTON|255/127/0``, ``<id>|FRAME|page``,
  ``<id>|CUE|index``, ``GM_VALUE|v|affichage``.

Un fil : connexion WebSocket, lecture de vc.json, puis lecture des messages ; relecture de vc.json toutes les
``RELIRE`` secondes (projet rechargé, noms ou couleurs changés) ; reconnexion automatique. Les événements vont dans
``self.events`` : ("up", vc) / ("vc", vc) / ("msg", texte) / ("down", raison).
"""
import base64
import json
import os
import queue
import socket
import struct
import threading
import time
import urllib.request

RELIRE = 10.0
POLL = 5.0


class WsFerme(Exception):
    pass


class LienQlc:
    def __init__(self, host, port=9999, log=print):
        self.host, self.port, self.log = host, port, log
        self.events = queue.Queue()
        self.stop_evt = threading.Event()
        self.sock = None
        self.lock = threading.Lock()
        self.thread = None
        self.connecte = False
        self.a_relire = threading.Event()                 # relire vc.json tout de suite (bascule vers Lumière)

    # -- commandes (tous fils) ---------------------------------------------------------------------------------
    def demarrer(self):
        self.thread = threading.Thread(target=self._run, daemon=True, name="qlc")
        self.thread.start()

    def arreter(self):
        self.stop_evt.set()
        s = self.sock
        if s is not None:
            try:
                s.close()
            except OSError:
                pass
        if self.thread:
            self.thread.join(3)

    def relire(self):
        """Demande une relecture de vc.json ; réponse : événement ("relu", vc), même s'il n'a pas changé."""
        self.a_relire.set()

    def envoyer(self, texte):
        """Message WebSocket vers QLC+ ; ignoré (False) si QLC+ n'est pas joint."""
        with self.lock:
            s = self.sock
            if s is None:
                return False
            try:
                s.sendall(_trame(1, texte.encode("utf-8")))
                return True
            except OSError:
                return False

    # -- fil -------------------------------------------------------------------------------------------------
    def _run(self):
        delai, dernier = 1.0, None
        while not self.stop_evt.is_set():
            try:
                self._session()
                delai = 1.0
            except (OSError, ValueError, WsFerme) as e:
                if self.stop_evt.is_set():
                    break
                raison = str(e) or e.__class__.__name__
                if self.connecte:
                    self.connecte = False
                    self.events.put(("down", raison))
                if raison != dernier:
                    self.log("QLC+ %s:%d injoignable : %s" % (self.host, self.port, raison))
                    dernier = raison
            finally:
                with self.lock:
                    s, self.sock = self.sock, None
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
            if self.stop_evt.wait(delai):
                break
            delai = min(delai * 2, 5.0)

    def _vc(self):
        url = "http://%s:%d/vc.json" % (self.host, self.port)
        with urllib.request.urlopen(url, timeout=3) as r:
            return json.loads(r.read().decode("utf-8"))

    def _session(self):
        s = socket.create_connection((self.host, self.port), timeout=3)
        cle = base64.b64encode(os.urandom(16)).decode("ascii")
        s.sendall(("GET /qlcplusWS HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (self.host, self.port, cle))
                  .encode("ascii"))
        tampon = b""
        while b"\r\n\r\n" not in tampon:
            bout = s.recv(4096)
            if not bout:
                raise WsFerme("WebSocket refusé")
            tampon += bout
        entete, tampon = tampon.split(b"\r\n\r\n", 1)
        if b" 101 " not in entete.split(b"\r\n", 1)[0]:
            raise WsFerme("WebSocket refusé : %s" % entete.split(b"\r\n", 1)[0].decode("ascii", "replace"))
        with self.lock:
            self.sock = s
        vc = self._vc()                                   # après le WebSocket : aucune mise à jour perdue
        texte_vc = json.dumps(vc, sort_keys=True)
        self.connecte = True
        self.events.put(("up", vc))
        self.log("QLC+ joint (%s:%d)" % (self.host, self.port))
        s.settimeout(0.1)                                 # relecture demandée vue en 0,1 s au plus
        lecteur = _Lecteur(s, tampon)
        t_vc = t_poll = time.monotonic()
        while not self.stop_evt.is_set():
            for op, data in lecteur.lire():
                if op == 1:
                    self.events.put(("msg", data.decode("utf-8", "replace")))
                elif op == 9:
                    with self.lock:
                        s.sendall(_trame(10, data))
                elif op == 8:
                    raise WsFerme("fermé par QLC+")
            now = time.monotonic()
            if now - t_poll >= POLL:                      # QLC+ ignore « POLL » : sert à voir une liaison morte
                t_poll = now
                if not self.envoyer("POLL"):
                    raise WsFerme("liaison perdue")
            demande = self.a_relire.is_set()
            if demande or now - t_vc >= RELIRE:
                self.a_relire.clear()
                t_vc = now
                vc = self._vc()
                nouveau = json.dumps(vc, sort_keys=True)
                if demande:
                    texte_vc = nouveau
                    self.events.put(("relu", vc))
                elif nouveau != texte_vc:
                    texte_vc = nouveau
                    self.events.put(("vc", vc))


def _trame(op, data):
    """Trame client (masquée, obligatoire côté client)."""
    n = len(data)
    if n < 126:
        tete = struct.pack("!BB", 0x80 | op, 0x80 | n)
    elif n < 65536:
        tete = struct.pack("!BBH", 0x80 | op, 0x80 | 126, n)
    else:
        tete = struct.pack("!BBQ", 0x80 | op, 0x80 | 127, n)
    masque = os.urandom(4)
    return tete + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(data))


class _Lecteur:
    """Trames du serveur (non masquées) ; recolle les fragments."""

    def __init__(self, s, debut=b""):
        self.s, self.buf, self.frag, self.frag_op = s, bytearray(debut), bytearray(), None

    def lire(self):
        try:
            bout = self.s.recv(65536)
        except socket.timeout:
            bout = None
        if bout == b"":
            raise WsFerme("fermé par QLC+")
        if bout:
            self.buf += bout
        out = []
        while True:
            t = self._trame()
            if t is None:
                return out
            fin, op, data = t
            if op == 0:                                   # suite d'un message fragmenté
                self.frag += data
                if fin:
                    out.append((self.frag_op, bytes(self.frag)))
                    self.frag, self.frag_op = bytearray(), None
            elif op in (1, 2) and not fin:
                self.frag, self.frag_op = bytearray(data), op
            else:
                out.append((op, data))

    def _trame(self):
        b = self.buf
        if len(b) < 2:
            return None
        fin, op, masque, n, i = b[0] & 0x80, b[0] & 0x0F, b[1] & 0x80, b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = struct.unpack("!H", b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = struct.unpack("!Q", b[2:10])[0], 10
        cle = None
        if masque:
            if len(b) < i + 4:
                return None
            cle, i = b[i:i + 4], i + 4
        if len(b) < i + n:
            return None
        data = bytes(b[i:i + n])
        if cle:
            data = bytes(x ^ cle[k % 4] for k, x in enumerate(data))
        del b[:i + n]
        return bool(fin), op, data
