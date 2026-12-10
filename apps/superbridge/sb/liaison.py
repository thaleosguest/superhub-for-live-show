"""Liaison du cœur avec les X-Touch : en RTP-MIDI (``rtpmidi.py``, code commun avec XTouch-LV1) ou, depuis
la 0.4.0, en USB (``winmidi.py``, MIDI de Windows, code commun avec XTouch-LV1) ; une liaison par surface au choix.

Ajout : le choix de la carte réseau. ``RtpHubCarte`` reprend ``RtpHub._open`` en liant les sockets UDP à l'adresse
de la carte choisie au lieu de toutes les cartes. Utile quand deux chemins mènent à la même adresse (au studio,
192.168.1.102 existe à la fois sur le réseau local du studio et, par Tailscale, à la maison).
"""
import json
import queue
import random
import socket
import threading
import time

import rtpmidi                                    # code commun (dossier commun\ du dépôt)
from sb import usb_aide

RESEAU, USB = "reseau", "usb"


class RtpHubCarte(rtpmidi.RtpHub):
    def __init__(self, devices, bind_ip="", **kw):
        super().__init__(devices, **kw)
        self.bind_ip = bind_ip or ""

    def _open(self, s):                                   # = RtpHub._open, avec l'adresse de la carte
        for _ in range(50):
            base = random.randrange(40000, 60000, 2)
            c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            d = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                c.bind((self.bind_ip, base))
                d.bind((self.bind_ip, base + 1))          # le piège : données = contrôle + 1
            except OSError:
                c.close()
                d.close()
                continue
            c.setblocking(False)
            d.setblocking(False)
            s.c, s.d = c, d
            return
        raise OSError("aucune paire de ports UDP libre sur %s" % (self.bind_ip or "toutes les cartes"))


class _Tag:
    """File de rtpmidi -> file du cœur, avec le type d'événement devant."""

    def __init__(self, core_events):
        self.q = core_events

    def put(self, item):
        self.q.put(("in",) + tuple(item))


class LiaisonRtp:
    """Une session par appareil ; l'unité du cœur = l'index de l'appareil dans ``devices``."""

    def __init__(self, devices, bind_ip="", log=print):
        self.devices, self.log = devices, log
        self.hub = RtpHubCarte(devices, bind_ip=bind_ip, log=log)
        self.handles = [None] * len(devices)
        self.reported = [False] * len(devices)           # « up » déjà signalé au cœur
        self.started = False

    def verifier(self, core):
        if not self.started:
            self.hub.events = _Tag(core.events)
            self.hub.start()
            self.started = True
        names = {idx - rtpmidi.RTP_BASE for idx, _n in self.hub.list()}
        for i in range(len(self.devices)):
            h = self.handles[i]
            if h is not None and self.hub.stale(h):
                self.handles[i] = None
            if self.handles[i] is None and self.reported[i]:
                self.reported[i] = False
                core.poster("down", i)
            if self.handles[i] is None and i in names:
                try:
                    self.handles[i] = self.hub.open_out(i)
                    self.hub.open_in(i, i)
                except OSError:
                    continue
                self.reported[i] = True
                core.poster("up", i)

    def send(self, unit, msg):
        h = self.handles[unit]
        if h is None:
            return False
        try:
            self.hub.send(h, msg)
            return True
        except OSError:
            self.handles[unit] = None                     # signalé « down » au prochain verifier()
            return False

    def status(self):
        return self.hub.status() if self.started else []

    def fermer(self):
        if self.started:
            time.sleep(0.05)
            self.hub.stop()


def port_usb(ports, kind, nom=""):
    """(index, nom) du port de la surface : ``nom`` donné = 1er port qui le contient (sans casse) ; sinon la règle de
    ``xtouch_probe.pick_ports`` (XTouch-LV1) selon le type, en écartant les 2es ports « MIDIIN2 / MIDIOUT2 (X-Touch) »."""
    for i, n in ports:
        u = n.upper()
        if nom:
            ok = nom.strip().upper() in u
        else:
            u = u.replace("XTOUCH", "X-TOUCH")
            ok = ("X-TOUCH" in u and not u.startswith(("MIDIIN", "MIDIOUT")) and "MINI" not in u
                  and "COMPACT" not in u and ("EXT" in u) == (kind == "ext"))
        if ok:
            return i, n
    return None


def usb_presents(vid="VID_1397"):
    """Périphériques USB Behringer branchés (X-Touch : PID_00B1, Extender : PID_00B6), vus par Windows sans passer par
    le MIDI (cfgmgr32, 2 ms) ; None si illisible."""
    try:
        import ctypes
        from ctypes import wintypes as wt
        cfg = ctypes.WinDLL("cfgmgr32")
        n, fl = wt.ULONG(), 0x101                         # filtre énumérateur « USB » + présents seulement
        if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(n), "USB", fl) != 0:
            return None
        buf = ctypes.create_unicode_buffer(n.value + 1)
        if cfg.CM_Get_Device_ID_ListW("USB", buf, n, fl) != 0:
            return None
        return frozenset(x.upper() for x in buf[:n.value].split("\0") if vid in x.upper())
    except (OSError, AttributeError):
        return None


PID = {"main": "PID_00B1", "ext": "PID_00B6"}


def lancer_aide(port):
    """Programme d'aide USB : le même exe (compilé) ou le même script, avec ``--usb-aide PORT``, sans fenêtre."""
    import os
    import subprocess
    import sys
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--usb-aide", str(port)]
    else:
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = [sys.executable, "-I", os.path.join(racine, "superbridge.py"), "--usb-aide", str(port)]
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class LiaisonUsb:
    """X-Touch branchées en USB sur ce PC, par le programme d'aide ``sb/usb_aide.py`` (voir pourquoi en tête de ce
    fichier-là). Le super bridge ne touche jamais au MIDI de Windows lui-même : un appel bloqué ne fige plus le cœur.

    Branchement ou débranchement d'une X-Touch (vu par Windows en 2 ms, ``usb_presents``), envoi refusé, aide arrêtée
    ou muette : surfaces « down », aide relancée ``PAUSE`` s plus tard, liste des ports à jour, image complète.
    Surface branchée mais pas encore ouverte (ports MIDI pas encore prêts) : jusqu'à ``ESSAIS`` relances.
    ``lancer`` (port -> processus), ``presents`` et ``horloge`` remplaçables pour les essais."""
    PAUSE, DEMARRAGE, ESSAIS, ENTRE_ESSAIS, REGARD, ENVOI = 1.0, 8.0, 3, 2.0, 1.0, 0.5

    def __init__(self, devices, log=print, lancer=None, presents=usb_presents, horloge=time.monotonic, faux=False):
        self.devices, self.log, self.horloge, self.faux = devices, log, horloge, faux
        self.lancer, self.presents = lancer or lancer_aide, presents
        n = len(devices)
        self.up, self.port, self.dit, self.recu = [False] * n, [None] * n, [None] * n, [False] * n
        self.boite = queue.Queue()                        # fil de lecture -> verifier() (fil du cœur)
        self.verrou = threading.Lock()
        self.gen = 0                                      # n° de l'aide en cours (les messages d'une ancienne ignorés)
        self.srv = self.sock = self.proc = None
        self.lance_a = None
        self.prochain = 0.0                               # lancement de l'aide pas avant cet instant
        self.essais = 0
        self.branchement = None
        self.regard = 0.0
        self.a_finir = []                                 # (processus, instant) : tué s'il traîne
        self.core = None

    def _dire(self, i, texte):
        if self.dit[i] != texte:
            self.dit[i] = texte
            self.log("%s : %s" % (self.devices[i]["name"], texte))

    # -- aide ----------------------------------------------------------------------------------------------------
    def _demarrer(self, now):
        self.gen += 1
        gen = self.gen
        self.recu = [False] * len(self.devices)
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            srv.settimeout(self.DEMARRAGE)
            self.proc = self.lancer(srv.getsockname()[1])
        except OSError as e:
            self.log("USB : programme d'aide pas lancé (%s), nouvel essai dans 5 s" % e)
            self.proc, self.prochain = None, now + 5.0
            return
        self.srv, self.lance_a = srv, now
        threading.Thread(target=self._lire, args=(srv, gen), daemon=True, name="usb-aide").start()

    def _lire(self, srv, gen):
        try:
            sock, _a = srv.accept()
        except OSError:
            self.boite.put((gen, "fin", 0, "programme d'aide muet"))
            return
        finally:
            srv.close()
        sock.settimeout(self.ENVOI)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        init = {"devices": [{"kind": d["kind"], "usb_port": d.get("usb_port", "")} for d in self.devices]}
        if self.faux:
            init["faux"] = True
        try:
            sock.sendall((json.dumps(init) + "\n").encode("utf-8"))
        except OSError as e:
            self.boite.put((gen, "fin", 0, str(e)))
            return
        with self.verrou:
            if gen != self.gen:
                sock.close()
                return
            self.sock = sock
        events = self.core.events
        try:
            while gen == self.gen:
                kind, unit, n = usb_aide.ENTETE.unpack(self._exact(sock, usb_aide.ENTETE.size, gen))
                data = self._exact(sock, n, gen) if n else b""
                if kind == b"I" and len(data) == 3:
                    events.put(("in", unit, data[0], data[1], data[2], time.time()))
                else:
                    self.boite.put((gen, kind.decode("ascii", "replace"), unit, data.decode("utf-8", "replace")))
        except (EOFError, OSError) as e:
            self.boite.put((gen, "fin", 0, str(e) or "programme d'aide arrêté"))

    def _exact(self, sock, n, gen):
        buf = b""
        while len(buf) < n:
            try:
                b = sock.recv(n - len(buf))
            except socket.timeout:
                if gen != self.gen:
                    raise EOFError("aide remplacée")
                continue
            if not b:
                raise EOFError("programme d'aide arrêté")
            buf += b
        return buf

    def _arreter(self, core, now, raison, pause):
        """Surfaces « down », aide fermée (elle referme ses ports), relancée ``pause`` s plus tard."""
        with self.verrou:
            self.gen += 1
            sock, self.sock = self.sock, None
        for s in (sock, self.srv):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        self.srv = None
        if self.proc is not None:
            self.a_finir.append((self.proc, now))
        self.proc, self.lance_a = None, None
        for i in range(len(self.devices)):
            if self.up[i]:
                self.up[i], self.port[i] = False, None
                core.poster("down", i)
        self.prochain = now + pause
        if raison:
            self.log("USB : %s : surfaces refermées, réouverture dans %.0f s" % (raison, pause))

    def _finir(self, now, tout=False):
        reste = []
        for proc, t in self.a_finir:
            try:
                if proc.poll() is None:
                    if tout or now - t > 2.0:
                        proc.kill()
                    else:
                        reste.append((proc, t))
            except OSError:
                pass
        self.a_finir = reste

    # -- liaison -------------------------------------------------------------------------------------------------
    def verifier(self, core):
        self.core = core
        now = self.horloge()
        while True:
            try:
                gen, kind, unit, texte = self.boite.get_nowait()
            except queue.Empty:
                break
            if gen != self.gen:
                continue
            if kind == "U":
                self.up[unit], self.port[unit], self.recu[unit], self.dit[unit] = True, texte, True, None
                self.log("%s : USB « %s »" % (self.devices[unit]["name"], texte))
                core.poster("up", unit)
            elif kind == "A":
                self.recu[unit] = True
                self._dire(unit, texte)
            elif kind == "P":
                self.essais = 0
                self.log("%s : USB perdue (%s)" % (self.devices[unit]["name"], texte))
                self._arreter(core, now, "X-Touch perdue", self.PAUSE)
            elif kind == "fin":
                self._arreter(core, now, "programme d'aide arrêté (%s)" % texte, self.ENTRE_ESSAIS)
        if now >= self.regard:
            self.regard = now + self.REGARD
            p = self.presents()
            if p is not None:
                if self.branchement is not None and p != self.branchement:
                    self.essais = 0
                    self._arreter(core, now, "branchement USB changé", self.PAUSE)
                self.branchement = p
        if self.proc is None and self.lance_a is None and now >= self.prochain:
            self._demarrer(now)
        elif self.lance_a is not None and self.sock is None and now - self.lance_a > self.DEMARRAGE + 1:
            self._arreter(core, now, "programme d'aide sans réponse", self.ENTRE_ESSAIS)
        elif self.proc is not None and all(self.recu) and self.essais < self.ESSAIS and self.branchement:
            manque = [i for i, d in enumerate(self.devices) if not self.up[i] and not d.get("usb_port")
                      and any(PID.get(d["kind"], "?") in x for x in self.branchement)]
            if manque and now - self.lance_a >= self.ENTRE_ESSAIS:
                self.essais += 1
                self._arreter(core, now, "%s branchée mais pas encore ouverte (essai %d/%d)"
                              % (self.devices[manque[0]]["name"], self.essais, self.ESSAIS), self.PAUSE)
        self._finir(now)

    def send(self, unit, msg):
        if not self.up[unit]:
            return False
        sock = self.sock
        if sock is None:
            return False
        try:
            with self.verrou:
                sock.sendall(usb_aide.trame(b"M", unit, msg))
            return True
        except OSError as e:                              # aide figée (envoi bloqué) ou arrêtée : relancée
            self.boite.put((self.gen, "fin", 0, "envoi impossible : %s" % (e or "délai dépassé")))
            return False

    def status(self):
        return [{"name": d["name"], "up": self.up[i], "latency_ms": None, "lost": 0, "late": 0,
                 "usb": self.port[i] or True} for i, d in enumerate(self.devices)]

    def fermer(self):
        if self.core is not None:
            self._arreter(self.core, self.horloge(), None, 0)
        t = time.monotonic() + 2.0
        while time.monotonic() < t and any(p.poll() is None for p, _t in self.a_finir):
            time.sleep(0.05)
        self._finir(0, tout=True)


class _Renumerote:
    """Le cœur vu par une liaison partielle : ses unités locales 0, 1… -> unités du cœur."""

    def __init__(self, core, unites):
        self.core, self.unites = core, unites
        self.events = self

    def put(self, ev):                                    # ("in", unité locale, ...)
        self.core.events.put((ev[0], self.unites[ev[1]]) + tuple(ev[2:]))

    def poster(self, kind, i):
        self.core.poster(kind, self.unites[i])


class LiaisonMixte:
    """Plusieurs liaisons (réseau, USB) pour un seul cœur : ``parts`` = [(liaison, [unités du cœur]), ...]."""

    def __init__(self, parts, noms):
        self.parts, self.noms = parts, noms
        self.route = {}
        for li, unites in parts:
            for local, u in enumerate(unites):
                self.route[u] = (li, local)
        self.vues = None

    def verifier(self, core):
        if self.vues is None:
            self.vues = [_Renumerote(core, unites) for _li, unites in self.parts]
        for (li, _u), vue in zip(self.parts, self.vues):
            li.verifier(vue)

    def send(self, unit, msg):
        li, local = self.route[unit]
        return li.send(local, msg)

    def status(self):
        out = [{"name": n, "up": False, "latency_ms": None, "lost": 0, "late": 0} for n in self.noms]
        for li, unites in self.parts:
            for local, e in enumerate(getattr(li, "status", list)()):
                out[unites[local]] = e
        return out

    def fermer(self):
        for li, _u in self.parts:
            li.fermer()


def construire(devices, bind_ip="", log=print, **usb):
    """Liaison des surfaces actives (unité du cœur = index dans ``devices``) selon leur « liaison » (défaut réseau)."""
    reseau = [i for i, d in enumerate(devices) if d.get("liaison", RESEAU) != USB]
    usb_i = [i for i, d in enumerate(devices) if d.get("liaison", RESEAU) == USB]
    rtp = lambda: LiaisonRtp([{"name": devices[i]["name"], "ip": devices[i]["ip"], "port": devices[i]["port"]}  # noqa: E731
                              for i in reseau], bind_ip=bind_ip, log=log)
    if not usb_i:
        return rtp()
    lu = LiaisonUsb([{"name": devices[i]["name"], "kind": devices[i]["kind"], "usb_port": devices[i].get("usb_port", "")}
                     for i in usb_i], log=log, **usb)
    if not reseau:
        return lu
    return LiaisonMixte([(rtp(), reseau), (lu, usb_i)], [d["name"] for d in devices])


class LiaisonFausse:
    """Pour les tests : appareils simulés ; ``sent[unit]`` = messages reçus par l'appareil."""

    def __init__(self, n):
        self.ok = [True] * n
        self.known = [False] * n
        self.sent = [[] for _ in range(n)]

    def verifier(self, core):
        for i, ok in enumerate(self.ok):
            if ok != self.known[i]:
                self.known[i] = ok
                core.poster("up" if ok else "down", i)

    def send(self, unit, msg):
        if not self.known[unit]:
            return False
        self.sent[unit].append(bytes(msg))
        return True

    def fermer(self):
        pass
