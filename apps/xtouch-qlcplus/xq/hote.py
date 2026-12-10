"""Hôte du mode Lumière : la X-Touch arrive par Switch (relais ``netmidi``, TCP 9311), comme pour XTouch-LV1.

Switch est le seul maître des X-Touch (bascule lente, garde moteur, rattrapages, resync) : ici, rien de tout ça.
L'hôte fait seulement passer :
- les gestes reçus (Switch ne les donne qu'au mode affiché) -> ``ModeLumiere.entree`` ;
- ce qu'écrit le mode (écrans, LED, moteurs) -> Switch, affiché ou non (Switch garde l'image du mode caché) ;
- l'état de la bascule (trame E) -> ``actif`` (vumètres seulement si affiché) et ``surface`` (bandeau sur QLC+) ;
- la relecture demandée par Switch (trame P) -> ``preparer`` ; réponse R quand ``pret`` (après les écrans / moteurs
  relus, même connexion) ;
- ce que sait l'hôte (trame C) : relecture possible, touches assignées (LED tenues par Switch).

Unités : celles que Switch annonce (« X-TOUCH », « X-TOUCH-EXT »), et le côté de l'Extender (trame H,
« ext_a_gauche ») ; le mode est rattaché quand elles changent. Un seul fil (``run``) touche au mode.
"""
import queue
import time

import netmidi                                    # code commun (dossier commun du dépôt)
from xtouch_mode import Unit

NOTES = range(0x76)
TOUCHES_TOUS = 0.25                               # s : touches assignées recalculées (trame C si elles changent)


class _File:
    """File des gestes du relais (``RelayHub.events``) -> file de l'hôte."""

    def __init__(self, hote):
        self.hote = hote

    def put(self, item):
        unit, st, d1, d2 = item[:4]
        self.hote.poster("in", unit, st, d1, d2, item[4] if len(item) > 4 else 0)


class Hote:
    def __init__(self, hub=None, units=None, actif=None, sortie=None, log=print):
        """``hub`` : ``netmidi.RelayHub`` (None : essais, avec ``units``, ``actif`` fixes et ``sortie(unit, msg)``)."""
        self.hub, self.log, self.sortie = hub, log, sortie
        self.units = list(units or [])
        self.actif = actif                                # mode affiché par Switch (trame E), None sans Switch
        self.surface = None                               # dernière trame E (bandeau)
        self.modes, self.mode = {}, None
        self.events = queue.Queue()
        self.stop_flag = False
        self.gen = None                                   # connexion vue (RelayHub.gen)
        self.sorties = {}                                 # unité -> poignée du relais
        self.disposition = None                           # (noms des unités, ext_a_gauche) du rattachement
        self.demande = None                               # relecture en cours (id de la trame P)
        self.t_touches = 0.0
        if hub is not None:
            hub.events = _File(self)

    # -- mise en place (tous fils) ---------------------------------------------------------------------------------
    def ajouter(self, mode):
        self.mode = mode
        self.modes[mode.nom] = mode
        mode.attacher(self)

    def poster(self, *ev):
        self.events.put(ev)

    def arreter(self):
        self.stop_flag = True

    @property
    def connecte(self):
        """Adresse de Switch, ou None."""
        hub = self.hub
        if hub is None:
            return None
        with hub.lock:
            return hub.peer[0] if hub.sock is not None and hub.peer else None

    # -- sorties (fil de l'hôte) -----------------------------------------------------------------------------------
    def ecrire(self, mode, unit, msg):
        if not 0 <= unit < len(self.units):
            return
        mode.images[unit].apply(msg)
        if self.sortie is not None:
            self.sortie(unit, msg)
        h = self.sorties.get(unit)
        if h is None:
            return                                        # Switch absent : tout est redit à sa connexion
        try:
            if msg[0] == 0xF0:
                self.hub.long(h, msg)
            else:
                self.hub.short(h, msg[0], msg[1] if len(msg) > 1 else 0, msg[2] if len(msg) > 2 else 0)
        except OSError:
            self.sorties = {}                             # connexion perdue : refaite au prochain tour

    # -- relais ----------------------------------------------------------------------------------------------------
    def _connexion(self, now):
        """Nouvelle connexion de Switch (ou ports changés) : unités, poignées, tout redit."""
        hub = self.hub
        with hub.lock:
            gen, sock = hub.gen, hub.sock
            outs, ins, client = list(hub.outs), list(hub.ins), dict(hub.client)
        if gen == self.gen:
            return
        self.gen, self.sorties = gen, {}
        if sock is None:
            return
        noms = [n for n in outs if "X-TOUCH" in n.upper()]
        ext_g = client.get("ext_a_gauche", getattr(self.mode, "ext_a_gauche", True))
        if (noms, ext_g) != self.disposition and noms:
            self.disposition = (noms, ext_g)
            self.units = [Unit(n, "ext" if "EXT" in n.upper() else "main") for n in noms]
            if hasattr(self.mode, "ext_a_gauche"):
                self.mode.ext_a_gauche = bool(ext_g)
            self.mode.attacher(self)
            self.log("Switch : %s (Extender %s)" % (" + ".join(noms), "à gauche" if ext_g else "à droite"))
        try:
            for port, nom in enumerate(outs):
                if nom in noms:
                    self.sorties[noms.index(nom)] = hub.open_out(port)
            for port, nom in enumerate(ins):
                if nom in noms:
                    hub.open_in(port, noms.index(nom))
        except OSError as e:                              # déjà reparti : refait à la connexion suivante
            self.log("Switch : ports du relais : %s" % e)
            self.sorties = {}
            return
        self.t_touches = 0.0
        if hasattr(self.mode, "render"):
            self.mode.vu.clear()
            self.mode.render(force=True)                  # Switch reçoit l'image complète du mode

    def _bascule(self, now):
        with self.hub.lock:
            surf, demande = self.hub.surface, self.hub.demande
        self.surface = surf
        actif = surf.get("mode") if isinstance(surf, dict) else None
        if actif != self.actif:
            self.actif = actif
            self.mode.visible(actif == self.mode.nom, now)
        if demande is not None and demande != self.demande:
            self.demande = demande
            self.log("Switch : relecture demandée (%s)" % ("resync" if surf and surf.get("resync") else "bascule"))
            self.mode.preparer(now)

    def _repondre(self, now):
        if self.demande is not None and self.mode.pret(now):
            self.hub.repondre(b"R", {"id": self.demande})
            with self.hub.lock:
                if self.hub.demande == self.demande:
                    self.hub.demande = None
            self.demande = None

    def _touches(self, now):
        if now - self.t_touches < TOUCHES_TOUS:
            return
        self.t_touches = now
        touches = {u.name: [n for n in NOTES if self.mode.assignee(i, n)] for i, u in enumerate(self.units)}
        self.hub.annoncer({"pret": True, "touches": touches})

    # -- boucle ----------------------------------------------------------------------------------------------------
    def step(self, timeout=0.02):
        """Un tour de boucle (aussi appelé par les tests)."""
        now = time.monotonic()
        if self.hub is not None:
            self._connexion(now)
            self._bascule(now)
        try:
            ev = self.events.get(timeout=timeout)
            for _ in range(256):
                self._traiter(ev, time.monotonic())
                ev = self.events.get_nowait()
        except queue.Empty:
            pass
        now = time.monotonic()
        self.mode.tick(now)
        if self.hub is not None:
            self._repondre(now)
            self._touches(now)

    def _traiter(self, ev, now):
        if ev[0] == "in":
            if 0 <= ev[1] < len(self.units):
                self.mode.entree(ev[1], ev[2], ev[3], ev[4], now)
        elif ev[0] == "out":
            mode = self.modes.get(ev[1])
            if mode is not None:
                self.ecrire(mode, ev[2], ev[3])

    def run(self):
        self.mode.demarrer()
        try:
            while not self.stop_flag:
                self.step()
        finally:
            try:
                self.mode.arreter()
            except Exception as e:                        # noqa: BLE001
                self.log("Arrêt du mode Lumière : %s" % e)


def hub(port=netmidi.PORT_QLC, log=print):
    """Hôte du relais de Switch (thread démarré)."""
    h = netmidi.RelayHub(port=port, log=log)
    h.start()
    return h
