"""Un seul cœur à la fois : sur ce PC (mutex Windows) et sur le réseau (annonces UDP).

Deux programmes sur les mêmes X-Touch se volent la session RTP-MIDI (coupure toutes les ~20 s, vu le 2026-12-01).
- Ce PC : mutex nommé ; l'ancien ``qlcplus/pont_xtouch.py`` est aussi détecté (même Extender).
- Réseau : chaque cœur annonce (rôle, PC, n° de processus, heure de départ) chaque seconde, en diffusion sur chaque
  carte + vers les ``pairs`` des réglages (Tailscale ne transporte pas la diffusion). Le plus ancien garde la main ;
  un cœur qui en entend un plus ancien s'arrête.
"""
import ctypes
import json
import os
import select
import socket
import sys
import threading
import time

PORT = 9319
MAGIC = "SUPERBRIDGE1"
ERROR_ALREADY_EXISTS = 183
ANCIEN_PONT = "Local\\pavjs_pont_xtouch"


def _k32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    k32.OpenMutexW.restype = ctypes.c_void_p
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    return k32


_held = []


def prendre(nom):
    """True si ce processus est le seul à tenir le mutex ``nom`` (libéré par Windows à la fin du processus)."""
    if sys.platform != "win32":
        return True
    k32 = _k32()
    h = k32.CreateMutexW(None, False, nom)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        k32.CloseHandle(h)
        return False
    _held.append(h)
    return True


def existe(nom):
    if sys.platform != "win32":
        return False
    k32 = _k32()
    h = k32.OpenMutexW(0x00100000, False, nom)            # SYNCHRONIZE
    if h:
        k32.CloseHandle(h)
        return True
    return False


class Annonce(threading.Thread):
    def __init__(self, role, port=PORT, cibles=None, log=print, periode=1.0, bind_ip="", host=None):
        super().__init__(daemon=True, name="annonce-" + role)
        self.role, self.port, self.log, self.periode = role, port, log, periode
        self.cibles = list(cibles or [])                  # [(ip, port)]
        self.moi = {"m": MAGIC, "role": role, "host": host or socket.gethostname(), "pid": os.getpid(),
                    "t0": time.time()}
        self.autres = {}                                  # (host, pid) -> (annonce, vu à)
        self.lock = threading.Lock()
        self.stop_flag = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.bind((bind_ip, port))
        self.sock.setblocking(False)

    @staticmethod
    def _cle(a):
        return (a["t0"], a["host"], a["pid"])

    def plus_ancien(self, age_max=3.5):
        """L'annonce d'un autre cœur de même rôle, plus ancien que nous et entendu récemment ; sinon None."""
        now = time.monotonic()
        with self.lock:
            for a, vu in self.autres.values():
                if a["host"] == self.moi["host"]:
                    continue                              # ce PC : le mutex suffit (et un redémarrage s'entend encore)
                if a["role"] == self.role and now - vu < age_max and self._cle(a) < self._cle(self.moi):
                    return a
        return None

    def attendre(self, secs=2.5):
        """Écoute ``secs`` secondes avant de prendre les X-Touch ; renvoie le cœur plus ancien entendu, ou None."""
        t = time.monotonic() + secs
        while time.monotonic() < t:
            a = self.plus_ancien()
            if a:
                return a
            time.sleep(0.05)
        return self.plus_ancien()

    def run(self):
        t_send = 0.0
        payload = json.dumps(self.moi).encode("utf-8")
        while not self.stop_flag:
            now = time.monotonic()
            if now - t_send >= self.periode:
                t_send = now
                for cible in self.cibles:
                    try:
                        self.sock.sendto(payload, cible)
                    except OSError:
                        pass
            try:
                ready = select.select([self.sock], [], [], 0.1)[0]
            except (OSError, ValueError):
                break
            for _ in range(32 if ready else 0):
                try:
                    data, _addr = self.sock.recvfrom(2048)
                except (BlockingIOError, OSError):
                    break
                try:
                    a = json.loads(data.decode("utf-8"))
                    if a.get("m") != MAGIC or (a["host"], a["pid"]) == (self.moi["host"], self.moi["pid"]):
                        continue
                    float(a["t0"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                with self.lock:
                    self.autres[(a["host"], a["pid"])] = (a, time.monotonic())
        self.sock.close()

    def stop(self):
        self.stop_flag = True
