"""Image d'une X-Touch (ou d'un Extender) en mode Mackie Control : tout ce qui s'affiche dessus.

Chaque mode (LV1, Lumière) écrit dans SA propre image, qu'il soit affiché ou non. Le cœur garde aussi l'image de
ce que l'appareil montre vraiment (``affiche``) : basculer = envoyer seulement les différences.

Retenu : écrans (SysEx 0x12, 2 x 56 caractères), couleurs d'écran (SysEx 0x72), LED (notes), moteurs des faders
(pitch bend), couronnes des encodeurs (CC 0x30-0x37) et afficheur 7 segments (CC 0x40-0x4B).
Pas retenu : vumètres (pression 0xD0, passagers : renvoyés en continu par le mode affiché) et autres SysEx.
"""

LCD_LEN = 112                       # 2 lignes de 56 caractères (8 écrans x 7)
NOTES = range(0x00, 0x76)           # toutes les LED Mackie (tranches, fonctions, transport, SMPTE/BEATS...)
TOUCH = range(0x68, 0x71)           # notes de toucher des faders : des entrées, jamais des LED
RINGS = range(0x30, 0x38)
SEGMENTS = range(0x40, 0x4C)
SYSEX_HEAD = (0xF0, 0x00, 0x00, 0x66)
ID_MAIN, ID_EXT = 0x14, 0x15        # identifiant SysEx Mackie : X-Touch / Extender


def sysex(dev_id, body):
    return bytes(SYSEX_HEAD + (dev_id,) + tuple(body) + (0xF7,))


class Image:
    def __init__(self, dev_id):
        self.dev_id = dev_id
        self.lcd = bytearray(b" " * LCD_LEN)
        self.colors = None              # 8 couleurs, ou None (jamais envoyées)
        self.leds = {}                  # note -> vélocité (0 éteinte, 1 clignote, 127 allumée)
        self.faders = {}                # canal 0-8 -> (d1, d2) pitch bend 14 bits
        self.cc = {}                    # couronnes et 7 segments : n° CC -> valeur

    def copy(self):
        c = Image(self.dev_id)
        c.lcd, c.colors, c.leds = bytearray(self.lcd), self.colors, dict(self.leds)
        c.faders, c.cc = dict(self.faders), dict(self.cc)
        return c

    # -- écriture ---------------------------------------------------------------------------------------------
    def apply(self, msg):
        """Retient ``msg`` (bytes) ; True si c'est un message d'affichage retenu."""
        if not msg:
            return False
        st = msg[0]
        kind = st & 0xF0
        if st == 0xF0:
            return self._sysex(msg)
        if len(msg) < 3 and kind not in (0xC0, 0xD0):
            return False
        if kind in (0x90, 0x80):
            if msg[1] in TOUCH:
                return False
            self.leds[msg[1]] = msg[2] if kind == 0x90 else 0
            return True
        if kind == 0xE0 and (st & 0x0F) <= 8:
            self.faders[st & 0x0F] = (msg[1], msg[2])
            return True
        if kind == 0xB0 and (msg[1] in RINGS or msg[1] in SEGMENTS):
            self.cc[msg[1]] = msg[2]
            return True
        return False

    def _sysex(self, msg):
        if len(msg) < 8 or tuple(msg[:4]) != SYSEX_HEAD or msg[-1] != 0xF7:
            return False
        cmd, body = msg[5], msg[6:-1]
        if cmd == 0x12 and body:
            off, text = body[0], body[1:]
            if off >= LCD_LEN:
                return False
            text = text[:LCD_LEN - off]
            self.lcd[off:off + len(text)] = text
            return True
        if cmd == 0x72 and len(body) >= 8:
            self.colors = tuple(body[:8])
            return True
        return False

    # -- lecture ----------------------------------------------------------------------------------------------
    def lcd_lines(self):
        return [sysex(self.dev_id, (0x12, off) + tuple(self.lcd[off:off + 56])) for off in (0, 56)]

    def full(self):
        """Tous les messages pour redessiner l'appareil depuis rien (appareil reconnecté)."""
        out = self.lcd_lines()
        out.append(sysex(self.dev_id, (0x72,) + (self.colors or (7,) * 8)))
        for n in NOTES:
            if n not in TOUCH:
                out.append(bytes((0x90, n, self.leds.get(n, 0))))
        for ch, (d1, d2) in sorted(self.faders.items()):
            out.append(bytes((0xE0 | ch, d1, d2)))
        for c in RINGS:
            out.append(bytes((0xB0, c, self.cc.get(c, 0))))
        if self.dev_id == ID_MAIN:
            for c in SEGMENTS:
                out.append(bytes((0xB0, c, self.cc.get(c, 0x20))))
        return out

    def diff(self, shown, lcd=True):
        """Messages pour passer de ``shown`` (ce que l'appareil montre ; None = inconnu) à cette image."""
        if shown is None:
            return self.full() if lcd else [m for m in self.full() if m[0] != 0xF0 or m[5] != 0x12]
        out = []
        if lcd:
            for off, line in zip((0, 56), self.lcd_lines()):
                if shown.lcd[off:off + 56] != self.lcd[off:off + 56]:
                    out.append(line)
        if self.colors != shown.colors:
            out.append(sysex(self.dev_id, (0x72,) + (self.colors or (7,) * 8)))
        for n in sorted(set(self.leds) | set(shown.leds)):
            v = self.leds.get(n, 0)
            if shown.leds.get(n, 0) != v:
                out.append(bytes((0x90, n, v)))
        for ch, pos in sorted(self.faders.items()):     # position inconnue : le moteur ne bouge pas
            if shown.faders.get(ch) != pos:
                out.append(bytes((0xE0 | ch,) + pos))
        for c in sorted(set(self.cc) | set(shown.cc)):
            blank = 0x20 if c in SEGMENTS else 0
            v = self.cc.get(c, blank)
            if shown.cc.get(c, blank) != v:
                out.append(bytes((0xB0, c, v)))
        return out
