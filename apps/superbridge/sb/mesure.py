"""Mesure (étape 1 du chantier « stabilité des contrôleurs », journal seulement, aucun effet sur les modes).

Question : quand le cœur fait bouger un moteur (bascule, connexion, démarrage, ou ordre d'un mode), la X-Touch
renvoie-t-elle des positions de fader sans qu'on y touche ? Si oui, ces positions partent aujourd'hui vers QLC+
(mode Lumière) ou vers XTouch-LV1 (mode LV1) comme un geste.

- Chaque ordre moteur envoyé à l'appareil est noté (instant, position, cause), sauf l'écho d'un geste (position
  égale, à 16 près, à celle que l'appareil vient d'envoyer : le moteur suit le doigt, il ne roule pas).
- Chaque position reçue SANS toucher (note 0x68-0x6F, 0x70 master) dans les FENETRE s qui suivent un ordre moteur
  est comptée ; l'épisode est écrit au journal quand le fader se tait depuis CALME s.
"""

FENETRE = 1.5          # s après un ordre moteur (comme MOTOR_BUSY de XTouch-LV1)
CALME = 0.4            # s sans position reçue : épisode fini, écrit au journal
ECHO_ECART, ECHO_DELAI = 16, 0.3


def pc(v14):
    return round(v14 * 100 / 16383)


class MesureMoteurs:
    def __init__(self, units, log):
        self.units, self.log = units, log
        self.moteur = {}        # (unité, canal) -> (instant, position 14 bits, cause)
        self.recu = {}          # (unité, canal) -> (instant, position) dernière position reçue de l'appareil
        self.episodes = {}      # (unité, canal) -> épisode en cours (dict)
        self.toucher_vu = False

    def _nom(self, unit, ch):
        return "%s %s" % (self.units[unit].name, "master" if ch == 8 else "fader %d" % (ch + 1))

    def ordre(self, unit, ch, v, cause, now):
        """Ordre moteur envoyé à l'appareil."""
        r = self.recu.get((unit, ch))
        if r and now - r[0] < ECHO_DELAI and abs(r[1] - v) <= ECHO_ECART:
            return                                        # écho d'un geste : le moteur suit le doigt
        self.moteur[(unit, ch)] = (now, v, cause)

    def toucher(self, unit, note):
        if not self.toucher_vu:
            self.toucher_vu = True
            self.log("Mesure : toucher des faders vu (%s, note %02X)" % (self.units[unit].name, note))

    def position(self, unit, ch, v, touche, dest, now):
        """Position reçue de l'appareil ; ``dest`` = ce que le cœur en fait (« données au mode X », « ignorées… »)."""
        cle = (unit, ch)
        self.recu[cle] = (now, v)
        m = self.moteur.get(cle)
        if touche or m is None or now - m[0] >= FENETRE:
            return
        ep = self.episodes.get(cle)
        if ep is None:
            ep = self.episodes[cle] = {"cause": m[2], "cible": m[1], "t_moteur": m[0], "t0": now, "n": 0,
                                       "vmin": v, "vmax": v, "dernier": v, "dest": dest}
        ep["n"] += 1
        ep["vmin"], ep["vmax"], ep["dernier"], ep["t"] = min(ep["vmin"], v), max(ep["vmax"], v), v, now

    def tick(self, now):
        for cle, ep in list(self.episodes.items()):
            if now - ep["t"] < CALME:
                continue
            del self.episodes[cle]
            self.log("Mesure : %s bougé SANS toucher %d ms après un ordre moteur (%s, cible %d %%) : %d positions "
                     "en %d ms, de %d %% à %d %%, la dernière %d %%, %s"
                     % (self._nom(*cle), (ep["t0"] - ep["t_moteur"]) * 1000, ep["cause"], pc(ep["cible"]), ep["n"],
                        (ep["t"] - ep["t0"]) * 1000, pc(ep["vmin"]), pc(ep["vmax"]), pc(ep["dernier"]), ep["dest"]))
