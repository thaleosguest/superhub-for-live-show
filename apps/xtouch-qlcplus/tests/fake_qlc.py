"""Faux QLC+ pour les tests : sert /vc.json et un WebSocket /qlcplusWS qui comprend les messages du mode Lumière
et diffuse les retours comme QLC+ 5.3.1 (``<id>|SLIDER|v|v``, ``<id>|FRAME|p``, ``<id>|CUE|i``, ``GM_VALUE|v|v``)."""
import base64
import hashlib
import json
import socket
import struct
import threading

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def slider(wid, caption, x, y, page=0, value=0, bg="#ff0000"):
    return {"id": wid, "type": "Slider", "caption": caption, "page": page, "value": value, "bgColor": bg,
            "geometry": {"x": x, "y": y, "width": 80, "height": 300}}


def vc_demo():
    """Frame EXECUTORS, 2 pages : page 0 = 16 faders (2 lignes de 8), page 1 = 1 fader ; une cue list à part."""
    enfants = [slider(100 + i, "Exec %d" % (i + 1), 10 + (i % 8) * 90, 40 + (i // 8) * 320, 0, 0,
                      "#00ff00" if i == 0 else "#ff0000") for i in range(16)]
    enfants.append(slider(200, "Page2 A", 10, 40, 1, 77))
    frame = {"id": 50, "type": "Frame", "caption": "EXECUTORS", "page": 0, "multiPageMode": True,
             "currentPage": 0, "totalPages": 2, "geometry": {"x": 0, "y": 0, "width": 800, "height": 700},
             "children": enfants}
    cue = {"id": 60, "type": "Cue list", "caption": "Main", "page": 0, "playbackIndex": -1,
           "geometry": {"x": 900, "y": 0, "width": 200, "height": 300}, "steps": [{"funcName": "Blanc"}, {"funcName": "Rouge"}, {"funcName": "Bleu"}, {"funcName": "Noir"}]}
    autre = slider(70, "Hors frame", 900, 400)
    return {"pages": [{"id": 1, "type": "Frame", "caption": "", "children": [frame, cue, autre]}]}


class FauxQlc:
    def __init__(self, vc=None):
        self.vc = vc or vc_demo()
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        self.clients, self.recu, self.lock = [], [], threading.Lock()
        self.valeurs, self.cue_log = {}, []
        # Cue list comme QLC+ 5.3.1 : NEXT / PREV joués au cycle suivant, un seul gardé par cycle (les autres perdus)
        self.cycle, self.ordre_cue, self.perdus = 0.02, None, []
        self.muet = False                                 # True : ne confirme plus les cues (CUE / CUE_STATE)
        threading.Thread(target=self._accepter, daemon=True).start()

    def fermer(self):
        self.srv.close()
        for c in list(self.clients):
            c.close()

    def couper_clients(self):
        for c in list(self.clients):
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        self.clients.clear()

    def diffuser(self, texte):
        data = texte.encode()
        n = len(data)
        trame = struct.pack("!BB", 0x81, n) + data if n < 126 else struct.pack("!BBH", 0x81, 126, n) + data
        for c in list(self.clients):
            try:
                c.sendall(trame)
            except OSError:
                pass

    def _accepter(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _client(self, c):
        req = b""
        while b"\r\n\r\n" not in req:
            b = c.recv(4096)
            if not b:
                return
            req += b
        ligne = req.split(b"\r\n", 1)[0]
        if ligne.startswith(b"GET /vc.json"):
            corps = json.dumps(self.vc).encode()
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
                      b"Connection: close\r\n\r\n" % len(corps) + corps)
            c.close()
            return
        cle = [l.split(b":", 1)[1].strip() for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")]
        acc = base64.b64encode(hashlib.sha1(cle[0] + GUID).digest())
        c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        self.clients.append(c)
        buf = b""
        while True:
            try:
                b = c.recv(4096)
            except OSError:
                return
            if not b:
                return
            buf += b
            while len(buf) >= 6:
                n = buf[1] & 0x7F
                i = 2
                if n == 126:
                    n, i = struct.unpack("!H", buf[2:4])[0], 4
                if len(buf) < i + 4 + n:
                    break
                m = buf[i:i + 4]
                data = bytes(x ^ m[k % 4] for k, x in enumerate(buf[i + 4:i + 4 + n]))
                buf = buf[i + 4 + n:]
                self._traiter(data.decode())

    def _frame(self):
        return self.vc["pages"][0]["children"][0]

    def _traiter(self, t):
        if t == "POLL":
            return
        with self.lock:
            self.recu.append(t)
        p = t.split("|")
        if p[0] == "GM_VALUE":
            self.diffuser("GM_VALUE|%s|%s" % (p[1], p[1]))
        elif p[0] == "50":
            f = self._frame()
            f["currentPage"] = (f["currentPage"] + (1 if p[1] == "NEXT_PG" else -1)) % f["totalPages"]
            self.diffuser("50|FRAME|%d" % f["currentPage"])
        elif p[0] == "60" and p[1] in ("NEXT", "PREV") and self.cycle:
            with self.lock:
                if self.ordre_cue:
                    self.perdus.append(self.ordre_cue)    # écrasé avant d'être joué
                else:
                    threading.Timer(self.cycle, self._cycle_cue).start()
                self.ordre_cue = p[1]
        elif p[0] == "60":
            self._cue(p)
        elif p[0].isdigit() and len(p) == 2:
            self.valeurs[int(p[0])] = int(p[1])
            self.diffuser("%s|SLIDER|%s|%s" % (p[0], p[1], p[1]))

    def _cycle_cue(self):
        with self.lock:
            ordre, self.ordre_cue = self.ordre_cue, None
        self._cue(["60", ordre])

    def _cue(self, p):
        """Cue list (comportement de VCCueList, QLC+ 5.3.1)."""
        c = self.vc["pages"][0]["children"][1]
        st, idx, n = c.get("playbackStatus", 0), c.get("playbackIndex", -1), len(c["steps"])
        if p[1] == "PLAY":
            if st == 0:
                st, idx = 1, max(idx, 0)
            elif st == 1:
                st = 2
            else:
                st = 1
        elif p[1] == "STOP":
            st = 0
        elif p[1] == "NEXT":
            idx, st = (idx + 1) % n, st or 1
        elif p[1] == "PREV":
            idx = (idx - 1) % n
        elif p[1] == "STEP":
            if st == 0:
                idx = int(p[2])
            else:                                 # QLC+ 5.3.1 : seul l'index affiché change
                self.diffuser("60|CUE|%d" % int(p[2]))
                return
        c["playbackStatus"], c["playbackIndex"] = st, idx
        self.cue_log.append((p[1], st, idx))
        if not self.muet:
            self.diffuser("60|CUE|%d" % idx)
            self.diffuser("60|CUE_STATE|%d|%d|%d|0|1" % (st, idx, (idx + 1) % n))
