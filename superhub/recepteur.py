"""Réception des états envoyés par les modules (contrat « mode hub », voir superhub_client.py) : UDP local."""
import json
import socket
import threading
import time

PORT = 9330
FRAIS = 3.0                 # s : un état plus vieux n'est plus affiché (module figé ou arrêté)


class Recepteur:
    def __init__(self, port=PORT, log=print):
        self.log = log
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port))                # local seulement : rien n'arrive du réseau
        self.port = self.sock.getsockname()[1]
        self.derniers = {}                                 # id -> (heure, message)
        self._v = threading.Lock()
        threading.Thread(target=self._boucle, daemon=True, name="recepteur").start()

    @property
    def adresse(self):
        return "127.0.0.1:%d" % self.port

    def _boucle(self):
        while True:
            try:
                data, _ = self.sock.recvfrom(65535)
                msg = json.loads(data.decode("utf-8"))
                if isinstance(msg, dict) and isinstance(msg.get("id"), str):
                    with self._v:
                        self.derniers[msg["id"]] = (time.monotonic(), msg)
            except (OSError, ValueError):
                time.sleep(0.05)

    def dernier(self, mid):
        """Dernier état frais du module, ou None."""
        with self._v:
            t, msg = self.derniers.get(mid, (0, None))
        return msg if msg and time.monotonic() - t < FRAIS else None

    def poser(self, mid, msg):
        """État fabriqué par le hub lui-même (adaptateur d'un module sans contrat)."""
        with self._v:
            self.derniers[mid] = (time.monotonic(), msg)

    def oublier(self, mid):
        with self._v:
            self.derniers.pop(mid, None)
