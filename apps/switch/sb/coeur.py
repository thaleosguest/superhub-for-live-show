"""Cœur X-Touch : seul maître des X-Touch, il donne la surface à un mode (LV1, Lumière) et bascule de l'un à l'autre.

- Chaque mode écrit dans sa propre image (``sb.image``), affiché ou non. Le cœur envoie à l'appareil ce qu'écrit
  le mode affiché, et garde l'image de ce qu'il a envoyé à l'appareil (``affiche``).
- SHIFT + DISPLAY (X-Touch principale) bascule. SHIFT est transmis au mode (la LV1 s'en sert : SHIFT + FLIP) ;
  DISPLAY tenu avec SHIFT n'est transmis à personne.
- **Bascule lente et sûre** (demande de Joseph du 2026-12-02 : « une bascule très lente, avec recalcul des
  positions, plutôt que du temps réel », 1 à 2 s) :
  1. gel : dès SHIFT + DISPLAY, la surface ne parle plus à personne (ni faders, ni touches, ni encodeurs) ; les
     touches appuyées dans l'ancien mode y sont relâchées ; l'écran annonce la bascule ;
  2. mains : tant qu'un fader est touché, on attend (« RELEASE THE FADERS »), MAX_MAINS s au plus ;
  3. recalcul : le nouveau mode relit l'état de sa source (``Mode.preparer`` / ``Mode.pret``, MAX_RECALCUL s au plus) ;
  4. moteurs : toute la surface est réécrite (image complète), puis les moteurs une 2e fois, et on attend qu'ils
     soient arrivés (MOTEURS) ;
  5. ouverture : la surface est au nouveau mode. Un fader encore touché (mains trop longues) reste muet jusqu'à son
     relâchement réel, puis son moteur est ramené à la position du mode.
  Vu le 2026-12-02 en bascule instantanée : position d'un doigt posé dans l'autre mode partie vers la LV1 (+30 dB
  sur 3 voies), faders restés à la position de l'autre mode.
- Garde moteur : un fader qui bouge SANS être touché moins de GARDE s après un ordre moteur n'est donné à personne
  (c'est le moteur ou un frottement, pas la main ; même règle que MOTOR_BUSY dans XTouch-LV1). Seulement si la
  X-Touch envoie le toucher (sinon tout geste serait « sans toucher »).
- Paquets perdus : la liaison RTP-MIDI (Wi-Fi, UDP) ne rattrape rien, et les modes n'envoient une position moteur
  que quand elle change (XTouch-LV1 au changement de couche : seulement les tranches qui changent). Vu le
  2026-12-02 : faders qui ne suivent pas sur certains canaux. Donc :
  - rattrapage : chaque ordre moteur du mode affiché est renvoyé RAPPELS s après le dernier ordre de ce fader ;
  - rafraîchissement : toutes les RAFRAICHIR s, position de tous les faders du mode affiché renvoyée, sauf sous le
    doigt ou bougés depuis moins de CALME_GESTE s ; seulement si des paquets perdus ont été vus sur le réseau depuis
    moins de FENETRE_PERTES s (0.6.2 : sinon chaque renvoi fait claquer les moteurs pour rien). Les pertes vues sont
    celles des X-Touch vers le PC ; le Wi-Fi est commun, une perte vue sur une surface rafraîchit toutes celles en
    réseau ;
  - ces renvois ne comptent pas pour la garde moteur (la X-Touch ne renvoie pas ce que fait son moteur) ;
  - surface en USB (``Unit.usb``, 0.6.1) : ni rattrapage ni rafraîchissement — l'USB ne perd rien, et chaque
    position renvoyée fait claquer le moteur (« un bruit toutes les 3 s », Joseph, 2026-12-10) ;
  - les paquets perdus venant des X-Touch sont notés au journal (qualité du Wi-Fi ; ceux vers la X-Touch ne se
    voient pas).
- **Réinitialisation** (« resync », 0.3.9, demande de Joseph du 2026-12-02) : SHIFT + SMPTE/BEATS (X-Touch
  principale) ou l'action « Resync » de SuperHub / de l'icône. Même séquence que la bascule, sans changer de mode
  (et sans ramener sa fenêtre devant) : gel, doigts, le mode relit sa source (QLC+ en Lumière), image complète
  (écrans, LED, moteurs), compte à rebours. Toujours de la source vers la surface, jamais l'inverse. En LV1, l'image
  renvoyée est la dernière écrite par XTouch-LV1 (il ne sait pas tout renvoyer sur demande).
- Un bouton appuyé dans un mode est relâché dans CE mode, et son relâchement réel n'est donné à aucun mode.
- **Modes absents** (Switch, 2026-12-10) : un mode dont l'app n'est pas là (``Mode.disponible``) n'est jamais choisi.
  Une seule app X-Touch lancée : SHIFT + DISPLAY ne fait rien du tout (choix de Joseph). L'app affichée absente depuis
  ABSENCE s alors qu'une autre est là : la surface passe toute seule à l'autre (choix de Joseph), au démarrage aussi.
- Un seul fil (``run``) touche aux images et à l'appareil ; les autres fils passent par ``poster`` (``("appel", f)`` :
  ``f()`` sur le fil du cœur, dans l'ordre des messages déjà postés).
"""
import math
import queue
import time

from xtouch_image import sysex                    # code commun (dossier commun du dépôt)
from xtouch_mode import Mode, Unit  # noqa: F401  (Mode, Unit : importés d'ici par les modes et les tests)

from .mesure import MesureMoteurs

NOTE_SHIFT, NOTE_DISPLAY = 0x46, 0x34      # SHIFT vérifié le 10/11/2026, DISPLAY = NOTE_DISPLAY de XTouch-LV1
NOTE_SMPTE = 0x35                           # SMPTE/BEATS (NOTE_SMPTE de XTouch-LV1) : avec SHIFT = réinitialisation
NOTE_TOUCH, NOTE_TOUCH_MASTER = 0x68, 0x70  # toucher des faders : 0x68-0x6F tranches 1-8, 0x70 master
BANNER_SECS = 1.2                           # (gardé pour les réglages des tests)
MAX_MAINS = 4.0                             # s : attente des doigts posés sur les faders
MAX_RECALCUL = 1.5                          # s : attente du recalcul du nouveau mode
DECOMPTE = 3.0                              # s : compte à rebours « DON'T TOUCH - READY IN 3, 2, 1 »
CHIFFRES = 3                                # 3, 2, 1 répartis sur DECOMPTE
MOTEURS = (0.6, 2.0)                        # s après l'image complète : 2e et 3e envois des moteurs
PRET_SECS = 0.8                             # s : « READY - GO » affiché à l'ouverture
CC_ASSIGN_L, CC_ASSIGN_R = 0x4B, 0x4A      # grand afficheur 2 chiffres (« assignment ») de la X-Touch
GARDE = 1.5                                 # s après un ordre moteur : fader non touché ignoré
RAPPELS = (0.25, 1.0)                       # s après le dernier ordre moteur d'un fader : ordre renvoyé
RAFRAICHIR = 3.0                            # s : tous les faders du mode affiché renvoyés
CALME_GESTE = 2.0                           # s sans geste reçu avant qu'un fader soit rafraîchi
PERTES = 5.0                                # s : relevé des paquets perdus venant des X-Touch
FENETRE_PERTES = 60.0                       # s après la dernière perte vue : faders en réseau rafraîchis
ABSENCE = 3.0                               # s : app du mode affiché absente -> la surface passe à une autre app
# Phases annoncées aux modes (``Coeur.surface``, trame E vers l'overlay de XTouch-LV1 0.9.3 : « WAIT 3… READY »)
PHASES = {"mains": "bascule", "recalcul": "rescan", "moteurs": "rebours"}


class Coeur:
    def __init__(self, units, liaison, log=print):
        self.units, self.liaison, self.log = list(units), liaison, log
        n = len(self.units)
        self.events = queue.Queue()
        self.modes, self.ordre, self.actif = {}, [], None
        self.apres_bascule = None                         # (nom du mode) -> appelée au début de chaque bascule
        self.affiche = [None] * n                         # image de ce qu'a reçu l'appareil (None = inconnu)
        self.up = [False] * n
        self.held = [set() for _ in range(n)]             # notes tenues physiquement
        self.allumees = [set() for _ in range(n)]         # touches tenues dont la LED est forcée allumée
        self.muets = [{} for _ in range(n)]               # canal du fader -> positions ignorées (tenu à l'ouverture)
        self.rappels = {}                                 # (unité, canal) -> instants où renvoyer sa position
        self.geste = {}                                   # (unité, canal) -> instant du dernier mouvement reçu
        self.renvoi = False                               # True : ordres renvoyés (pas comptés pour la garde)
        self.t_rafraichi = self.t_pertes = time.monotonic()
        self.pertes = {}                                  # nom de l'appareil -> paquets perdus déjà notés
        self.t_perte_vue = None                           # dernière perte vue (None : aucune -> pas de rafraîchissement)
        self.pressed = {}                                 # mode -> {(unit, note)} appuis transmis à ce mode
        self.bascule = None                               # bascule en cours : {"phase", "t", "t0", ...}
        self.texte_bandeau = None                         # ligne du bas affichée pendant la bascule
        self.surface = None                               # état de la bascule annoncé aux modes (_bandeaux)
        self.banner_until = 0.0
        self.stop_flag = False
        self.mesure = MesureMoteurs(self.units, log)     # journal des faders bougés sans toucher
        self.cause = None                                 # cause des ordres moteur en cours (None = ordre du mode)
        self.t_absent = None                              # depuis quand l'app du mode affiché est absente

    # -- mise en place / commandes (tous fils) --------------------------------------------------------------
    def ajouter(self, mode, actif=False):
        mode.attacher(self)
        self.modes[mode.nom] = mode
        self.ordre.append(mode.nom)
        self.pressed[mode.nom] = set()
        if actif or self.actif is None:
            self.actif = mode.nom
        self.surface = {"mode": self.actif, "phase": "pret", "n": None}

    def poster(self, *ev):
        self.events.put(ev)

    def demander_bascule(self, nom):
        self.poster("cmd", "basculer", nom)

    def demander_resync(self):
        self.poster("cmd", "resync")

    def arreter(self):
        self.poster("cmd", "stop")

    def etat(self):
        return {"actif": self.actif, "up": list(self.up), "units": [u.name for u in self.units],
                "bascule": self.bascule["phase"] if self.bascule else None,
                "modes": {n: self.modes[n].etat() for n in self.ordre}}

    # -- sorties (fil du cœur) ------------------------------------------------------------------------------
    def ecrire(self, mode, unit, msg):
        if not 0 <= unit < len(self.units):
            return
        mode.images[unit].apply(msg)
        if mode.nom != self.actif:
            return
        if self.bascule is not None and self.bascule["phase"] != "moteurs":
            return                                        # gel / recalcul : l'image complète partira après
        if self.bascule is not None and msg[0] == 0xB0 and msg[1] in (CC_ASSIGN_L, CC_ASSIGN_R):
            return                                        # grand afficheur : compte à rebours (rendu à l'ouverture)
        if self._is_lcd(msg) and time.monotonic() < self.banner_until:
            return                                        # l'écran montre la bannière : rattrapé à sa fin
        if len(msg) == 3 and msg[0] == 0x90 and msg[1] in self.allumees[unit]:
            return                                        # touche tenue : allumée, son état part au relâchement
        self._send(unit, msg)
        if len(msg) == 3 and msg[0] & 0xF0 == 0xE0:
            self._rappeler(unit, msg[0] & 0x0F)           # rattrapage d'un paquet perdu

    def _rappeler(self, unit, ch):
        if getattr(self.units[unit], "usb", False):
            return                                        # USB : rien de perdu, rien à rattraper
        t = time.monotonic()
        self.rappels[(unit, ch)] = [t + d for d in RAPPELS]

    @staticmethod
    def _is_lcd(msg):
        return len(msg) > 6 and msg[0] == 0xF0 and msg[5] == 0x12

    def _send(self, unit, msg):
        if not self.up[unit]:
            return                                        # rejoué en entier à la reconnexion
        if len(msg) == 3 and msg[0] & 0xF0 == 0xE0 and not self.renvoi:
            self.mesure.ordre(unit, msg[0] & 0x0F, msg[1] | msg[2] << 7,
                              self.cause or "ordre du mode %s" % self.modes[self.actif].titre, time.monotonic())
        if self.liaison.send(unit, msg) and self.affiche[unit] is not None:
            self.affiche[unit].apply(msg)

    def _redraw(self, unit):
        img = self.modes[self.actif].images[unit]
        msgs = img.diff(self.affiche[unit], lcd=time.monotonic() >= self.banner_until)
        full = self.affiche[unit] is None
        for m in msgs:
            self._send(unit, m)
        for note in sorted(self.allumees[unit]):          # touches tenues : restent allumées
            self._send(unit, bytes((0x90, note, 0x7F)))
        if full and self.up[unit]:
            self.affiche[unit] = img.copy()
            if time.monotonic() < self.banner_until:
                self._banner_unit(unit)

    def _touche(self, unit, ch):
        return (NOTE_TOUCH_MASTER if ch == 8 else NOTE_TOUCH + ch) in self.held[unit]

    def _moteurs(self, unit, ch=None):
        """Renvoie la position du mode affiché aux moteurs (tous, ou le canal ``ch``), sauf sous le doigt."""
        if not self.up[unit]:
            return
        faders = self.modes[self.actif].images[unit].faders
        for c in sorted(faders) if ch is None else [ch]:
            pos = faders.get(c)
            if pos is not None and not self._touche(unit, c):
                self._send(unit, bytes((0xE0 | c,) + tuple(pos)))

    # -- bascule -------------------------------------------------------------------------------------------
    def suivant(self):
        """Mode suivant dont l'app est là (None : aucun autre)."""
        i = self.ordre.index(self.actif)
        for k in range(1, len(self.ordre)):
            nom = self.ordre[(i + k) % len(self.ordre)]
            if self.modes[nom].disponible():
                return nom
        return None

    def basculer(self, nom, now, resync=False):
        """Début de la bascule lente (la suite : ``_avancer``, à chaque tour de boucle). ``resync`` : même séquence
        vers le mode affiché (réinitialisation)."""
        if self.bascule is not None or nom not in self.modes or (nom == self.actif) != resync:
            return
        old = self.modes[self.actif]
        for unit, note in sorted(self.pressed[old.nom]):  # relâcher dans l'ancien mode ce qui y était appuyé
            old.entree(unit, 0x90, note, 0, now)
        self.pressed[old.nom].clear()
        for m in self.muets:                              # refait à l'ouverture (moteurs tous renvoyés d'ici là)
            m.clear()
        old.visible(False, now)
        self.actif = nom
        new = self.modes[nom]
        if resync:
            self.log("Resync %s : surface gelée, tout sera relu et renvoyé" % new.titre)
        else:
            self.log("Bascule -> %s : surface gelée" % new.titre)
            if self.apres_bascule:                        # fenêtre du mode au premier plan (superbridge.py)
                self.apres_bascule(nom)
        t = time.monotonic()
        self.bascule = {"phase": "mains", "t": t, "t0": t, "resync": resync}
        self.banner_until = float("inf")
        self.texte_bandeau = None
        self._bandeaux(t)
        new.visible(True, now)                            # image du mode à jour (rien ne part encore)

    def _doigts(self):
        return [(u, n - NOTE_TOUCH) for u in range(len(self.units)) for n in sorted(self.held[u])
                if NOTE_TOUCH <= n <= NOTE_TOUCH_MASTER]

    def _texte(self, now):
        """Ligne du bas pendant la bascule, et chiffre du compte à rebours (ou None)."""
        b = self.bascule
        if b is None:
            return "READY - GO", None
        if b["phase"] == "mains":
            mot = "RESYNC" if b.get("resync") else "SWITCHING"
            return (mot + " - RELEASE THE FADERS" if self._doigts() else mot + "..."), None
        if b["phase"] == "recalcul":
            return "RESCAN - DON'T TOUCH", None
        n = max(1, int(math.ceil(CHIFFRES * (DECOMPTE - (now - b["t"])) / DECOMPTE)))
        return "DON'T TOUCH - READY IN %d" % n, n

    def _bandeaux(self, now):
        texte, n = self._texte(now)
        if texte == self.texte_bandeau:
            return
        self.texte_bandeau = texte
        b = self.bascule
        self.surface = {"mode": self.actif, "n": n,       # pour l'overlay de XTouch-LV1 (trame E, mode_lv1)
                        "phase": PHASES.get(b["phase"]) if b else "pret"}
        if b and b.get("resync"):                         # bandeau sur QLC+ : « RESYNC » (XTouch-LV1 l'ignore)
            self.surface["resync"] = True
        for u in range(len(self.units)):
            self._banner_unit(u)
            if self.units[u].kind == "main":              # grand afficheur « assignment » : le chiffre
                code = 0x30 + n if n is not None and n < 10 else 0x20
                self._send(u, bytes((0xB0, CC_ASSIGN_L, 0x20)))
                self._send(u, bytes((0xB0, CC_ASSIGN_R, code)))

    def _avancer(self, now):
        b, new = self.bascule, self.modes[self.actif]
        if b["phase"] == "mains":
            self._bandeaux(now)
            doigts = self._doigts()
            if doigts and now - b["t"] < MAX_MAINS:
                return
            if doigts:
                self.log("Bascule : doigts encore posés après %.0f s (%s), ils resteront muets"
                         % (MAX_MAINS, ", ".join(self._nom_fader(u, c) for u, c in doigts)))
            b["tenus"] = set(doigts)                      # laissés tels quels : pas de nouvelle attente pour eux
            if b.get("recalcule"):                        # doigt posé pendant le rebours : moteurs à refaire
                b["phase"] = "recalcul"
            else:
                b["phase"], b["t"] = "recalcul", now
                new.preparer(now)
        if b["phase"] == "recalcul":
            if not b.get("recalcule") and not new.pret(now):
                if now - b["t"] < MAX_RECALCUL:
                    self._bandeaux(now)
                    return
                self.log("Bascule : recalcul du mode %s pas fini en %.1f s, état connu gardé"
                         % (new.titre, MAX_RECALCUL))
            b["phase"], b["t"], b["moteurs"], b["recalcule"] = "moteurs", now, 0, True
            self.cause = "%s %s" % ("resync" if b.get("resync") else "bascule ->", new.titre)
            for u in range(len(self.units)):              # image complète : écrans (sous la bannière), LED, moteurs
                self.affiche[u] = None
                self._redraw(u)
            self.cause = None
            self.texte_bandeau = None                     # bannière et chiffre redessinés par-dessus
        if b["phase"] == "moteurs":
            doigts = [d for d in self._doigts() if d not in b.get("tenus", ())]
            if doigts and now - b["t"] < DECOMPTE and now - b["t0"] < 2 * MAX_MAINS + DECOMPTE:
                self.log("Bascule : fader touché pendant le compte à rebours (%s), on attend et on recommence"
                         % ", ".join(self._nom_fader(u, c) for u, c in doigts))
                b["phase"], b["t"] = "mains", now
                self._bandeaux(now)
                return
            self._bandeaux(now)
            for i, d in enumerate(MOTEURS):               # moteurs renvoyés pendant le rebours
                if b["moteurs"] == i and now - b["t"] >= d:
                    b["moteurs"] = i + 1
                    self.cause = "%s %s (envoi %d)" % ("resync" if b.get("resync") else "bascule ->", new.titre, i + 2)
                    for u in range(len(self.units)):
                        self._moteurs(u)
                    self.cause = None
            if now - b["t"] < DECOMPTE:
                return
            self._ouvrir(now)

    def _ouvrir(self, now):
        new, duree = self.modes[self.actif], time.monotonic() - self.bascule["t0"]
        resync = self.bascule.get("resync")
        self.bascule = None
        for u, ch in self._doigts():                      # doigts restés posés : muets jusqu'au relâchement
            if ch not in self.muets[u]:
                self.muets[u][ch] = 0
                self.log("%s encore touché : ignoré jusqu'à son relâchement" % self._nom_fader(u, ch))
        self.log("%s %s : prête (%.1f s)" % ("Resync" if resync else "Bascule ->", new.titre, duree))
        for u in range(len(self.units)):                  # grand afficheur rendu au mode
            if self.units[u].kind == "main":
                cc = new.images[u].cc
                for c in (CC_ASSIGN_L, CC_ASSIGN_R):
                    self._send(u, bytes((0xB0, c, cc.get(c, 0x20))))
        self.texte_bandeau = None
        self._bandeaux(now)                               # « READY - GO » un instant, puis l'écran du mode
        self.banner_until = time.monotonic() + PRET_SECS

    def _banner_unit(self, unit):
        title = self.modes[self.actif].titre
        top = (">> %s <<" % title).center(56).encode("ascii", "replace")
        bot = (self.texte_bandeau or "").center(56).encode("ascii")
        for off, text in ((0, top), (56, bot)):
            self._send(unit, sysex(self.units[unit].dev_id, (0x12, off) + tuple(text)))

    def _end_banner(self):
        self.banner_until = 0.0
        img_mode = self.modes[self.actif]
        for u in range(len(self.units)):
            img, shown = img_mode.images[u], self.affiche[u]
            for off, line in zip((0, 56), img.lcd_lines()):
                if shown is None or shown.lcd[off:off + 56] != img.lcd[off:off + 56]:
                    self._send(u, line)

    # -- entrées -------------------------------------------------------------------------------------------
    def _nom_fader(self, unit, ch):
        return "%s %s" % (self.units[unit].name, "master" if ch == 8 else "fader %d" % (ch + 1))

    def _fin_muet(self, unit, ch, pourquoi):
        n = self.muets[unit].pop(ch)
        pos = self.modes[self.actif].images[unit].faders.get(ch)
        if pos is not None:                               # le moteur reprend la position du mode affiché
            self._send(unit, bytes((0xE0 | ch,) + tuple(pos)))
            self._rappeler(unit, ch)                      # et encore un peu après (ordre ignoré sous le doigt)
        self.log("%s %s : %d position(s) ignorée(s), moteur ramené à la position du mode %s"
                 % (self._nom_fader(unit, ch), pourquoi, n, self.modes[self.actif].titre))

    def entree(self, unit, st, d1, d2, now):
        kind = st & 0xF0
        titre = self.modes[self.actif].titre
        if kind == 0xE0:
            ch, v = st & 0x0F, d1 | d2 << 7
            self.geste[(unit, ch)] = now
            touche = self._touche(unit, ch)
            if self.bascule is not None:
                dest = "ignorées (bascule en cours)"
            elif ch in self.muets[unit]:
                dest = "ignorées (doigt posé avant la bascule)"
                self.muets[unit][ch] += 1
            else:
                m = self.mesure.moteur.get((unit, ch))
                garde = not touche and self.mesure.toucher_vu and m is not None and now - m[0] < GARDE
                dest = "ignorées (garde moteur)" if garde else "données au mode %s" % titre
            self.mesure.position(unit, ch, v, touche, dest, now)
            if not dest.startswith("données"):
                return
        if kind in (0x90, 0x80):
            vel = d2 if kind == 0x90 else 0
            if NOTE_TOUCH <= d1 <= NOTE_TOUCH_MASTER:
                if vel:
                    self.mesure.toucher(unit, d1)
                if d1 - NOTE_TOUCH in self.muets[unit] and self.bascule is None:
                    if not vel:                           # relâchement réel : rien pour le mode (posé ailleurs)
                        self.held[unit].discard(d1)
                        self._fin_muet(unit, d1 - NOTE_TOUCH, "relâché")
                        return
                    # posé à nouveau sans relâchement reçu (perdu en route) : nouveau geste, donné au mode
                    self._fin_muet(unit, d1 - NOTE_TOUCH, "touché à nouveau (relâchement perdu)")
            (self.held[unit].add if vel else self.held[unit].discard)(d1)
            self._led_appui(unit, d1, vel)
            if self.bascule is not None:
                return                                    # gel : tenu / relâché suivi, donné à personne
            if vel and d1 == NOTE_DISPLAY and self.units[unit].kind == "main" and NOTE_SHIFT in self.held[unit]:
                cible = self.suivant()                    # une seule app là : rien (DISPLAY donné à personne)
                if cible:
                    self.basculer(cible, now)
                return
            if vel and d1 == NOTE_SMPTE and self.units[unit].kind == "main" and NOTE_SHIFT in self.held[unit]:
                self.basculer(self.actif, now, resync=True)
                return
            pressed, key = self.pressed[self.actif], (unit, d1)
            if vel:
                pressed.add(key)
            elif key in pressed:
                pressed.discard(key)
            else:
                return                                    # appuyé avant la bascule : déjà relâché ailleurs
        if self.bascule is not None:
            return                                        # gel : encodeurs, molette… à personne
        self.modes[self.actif].entree(unit, st, d1, d2, now)

    def _led_appui(self, unit, note, vel):
        """Retour visuel (demande de Joseph du 2026-12-02 : « dès que j'appuie sur un bouton, au moins la LED qui
        s'allume, sur les touches assignées ») : LED allumée tant que la touche est tenue, puis l'état du mode."""
        if NOTE_TOUCH <= note <= NOTE_TOUCH_MASTER:
            return
        tenues = self.allumees[unit]
        if vel:
            main = self.units[unit].kind == "main"
            coeur = main and (note in (NOTE_SHIFT, NOTE_DISPLAY) or (note == NOTE_SMPTE and NOTE_SHIFT in self.held[unit]))
            if coeur or self.modes[self.actif].assignee(unit, note):
                tenues.add(note)
                self._send(unit, bytes((0x90, note, 0x7F)))
        elif note in tenues:
            tenues.discard(note)
            self._send(unit, bytes((0x90, note, self.modes[self.actif].images[unit].leds.get(note, 0))))

    def _up(self, unit, now):
        self.up[unit], self.affiche[unit] = True, None
        self.log("%s connectée" % self.units[unit].name)
        if self.bascule is not None and self.bascule["phase"] != "moteurs":
            self._banner_unit(unit)                       # l'image complète partira à la phase « moteurs »
            return
        self.cause = "connexion de %s" % self.units[unit].name
        self._redraw(unit)
        self.cause = None

    def _down(self, unit, now):
        if not self.up[unit]:
            return
        self.up[unit], self.affiche[unit] = False, None
        self.held[unit].clear()
        self.allumees[unit].clear()
        self.muets[unit].clear()                          # reconnexion : tout est rejoué, moteurs compris
        self.log("%s déconnectée" % self.units[unit].name)
        mode = self.modes[self.actif]
        for u, note in sorted(k for k in self.pressed[mode.nom] if k[0] == unit):
            self.pressed[mode.nom].discard((u, note))
            mode.entree(u, 0x90, note, 0, now)

    # -- boucle --------------------------------------------------------------------------------------------
    def traiter(self, ev, now):
        kind = ev[0]
        if kind == "in":
            self.entree(ev[1], ev[2], ev[3], ev[4], now)
        elif kind == "out":
            mode = self.modes.get(ev[1])
            if mode is not None:
                self.ecrire(mode, ev[2], ev[3])
        elif kind == "up":
            self._up(ev[1], now)
        elif kind == "down":
            self._down(ev[1], now)
        elif kind == "appel":
            ev[1]()
        elif kind == "cmd":
            if ev[1] == "stop":
                self.stop_flag = True
            elif ev[1] == "basculer":
                nom = ev[2] if len(ev) > 2 and ev[2] else self.suivant()
                if nom in self.modes and nom != self.actif and not self.modes[nom].disponible():
                    self.log("Bascule vers %s demandée : son app n'est pas là, rien" % self.modes[nom].titre)
                elif nom:
                    self.basculer(nom, now)
            elif ev[1] == "resync":
                self.basculer(self.actif, now, resync=True)

    def step(self, timeout=0.02):
        """Un tour de boucle (aussi appelé par les tests)."""
        self.liaison.verifier(self)
        try:
            ev = self.events.get(timeout=timeout)
            for _ in range(256):
                self.traiter(ev, time.monotonic())
                ev = self.events.get_nowait()
        except queue.Empty:
            pass
        now = time.monotonic()
        for nom in self.ordre:                            # avant la bascule : le recalcul arrive par tick
            self.modes[nom].tick(now)
        if self.bascule is None:
            self._absence(now)
        if self.bascule is not None:
            self._avancer(now)
        elif self.banner_until and now >= self.banner_until:
            self._end_banner()
        if self.bascule is None:
            self._renvois(now)
        if now - self.t_pertes >= PERTES:
            self.t_pertes = now
            self._noter_pertes(now)
        self.mesure.tick(now)

    def _absence(self, now):
        """App du mode affiché absente depuis ABSENCE s, une autre là : la surface passe à l'autre."""
        if self.actif is None or self.modes[self.actif].disponible():
            self.t_absent = None
            return
        if self.t_absent is None:
            self.t_absent = now
            return
        cible = self.suivant()
        if cible and now - self.t_absent >= ABSENCE:
            self.log("%s absent depuis %.0f s : la surface passe à %s"
                     % (self.modes[self.actif].titre, ABSENCE, self.modes[cible].titre))
            self.t_absent = None
            self.basculer(cible, now)

    def _renvois(self, now):
        """Rattrapage (ordres récents renvoyés) et rafraîchissement (tous les faders) : paquets perdus en Wi-Fi."""
        self.renvoi = True
        try:
            for cle in [k for k, ts in self.rappels.items() if ts[0] <= now]:
                ts = self.rappels[cle]
                ts.pop(0)
                if not ts:
                    del self.rappels[cle]
                self._moteurs(*cle)
            if now - self.t_rafraichi >= RAFRAICHIR:
                self.t_rafraichi = now
                if self.t_perte_vue is None or now - self.t_perte_vue > FENETRE_PERTES:
                    return                                # réseau propre : rien à rafraîchir (moteurs au calme)
                for u in range(len(self.units)):
                    if getattr(self.units[u], "usb", False):
                        continue                          # USB : pas de rafraîchissement (bruit des moteurs)
                    for ch in sorted(self.modes[self.actif].images[u].faders):
                        if now - self.geste.get((u, ch), 0.0) >= CALME_GESTE and (u, ch) not in self.muets_cles():
                            self._moteurs(u, ch)
        finally:
            self.renvoi = False

    def muets_cles(self):
        return {(u, ch) for u in range(len(self.units)) for ch in self.muets[u]}

    def _noter_pertes(self, now):
        status = getattr(self.liaison, "status", None)
        if status is None:
            return
        try:
            etats = status()
        except Exception:
            return
        for e in etats:
            nom, perdus = e.get("name", "?"), int(e.get("lost") or 0) + int(e.get("late") or 0)
            avant = self.pertes.get(nom, 0)
            if perdus < avant:                            # session refaite : compteurs remis à zéro
                avant = 0
            if perdus > avant:
                if self.t_perte_vue is None or now - self.t_perte_vue > FENETRE_PERTES:
                    self.log("Pertes sur le réseau : positions des faders rafraîchies toutes les %g s pendant %g s"
                             % (RAFRAICHIR, FENETRE_PERTES))
                self.t_perte_vue = now
                self.log("RTP-MIDI : %d paquet(s) perdu(s) ou en retard venant de %s (%d depuis sa connexion)"
                         % (perdus - avant, nom, perdus))
            self.pertes[nom] = perdus

    def run(self):
        self.cause = "démarrage"
        for nom in self.ordre:
            self.modes[nom].demarrer()
        self.modes[self.actif].visible(True, time.monotonic())
        self.cause = None
        try:
            while not self.stop_flag:
                self.step()
        finally:
            for nom in self.ordre:
                try:
                    self.modes[nom].arreter()
                except Exception as e:                    # ne jamais laisser les X-Touch allumées sur une erreur
                    self.log("Arrêt du mode %s : %s" % (nom, e))
            for u in range(len(self.units)):
                if self.up[u]:
                    dev = self.units[u].dev_id
                    self.liaison.send(u, sysex(dev, (0x12, 0) + (0x20,) * 112))
                    self.liaison.send(u, sysex(dev, (0x72,) + (7,) * 8))
            self.liaison.fermer()
