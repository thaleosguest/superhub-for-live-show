"""Mode Lumière : QLC+ façon grandMA compact, par l'accès web de QLC+ (voir ``qlc.py``). Sorti du super bridge le
2026-12-10 : tourne dans X-Touch – QLC+ (``hote.py``), la surface arrive par Switch.

Executors = faders de la console virtuelle de QLC+ :
- dans le frame dont le nom commence par « EXEC » (ex. « EXECUTORS »), page courante du frame ; sinon, tous les
  faders de la 1re page de la console ;
- rangés en lignes (haut → bas) puis de gauche à droite ; 16 au plus (Extender = 1-8 à gauche, X-Touch = 9-16).

| X-Touch | Action |
|---|---|
| fader | niveau de l'executor (moteur = valeur de QLC+, sauf sous le doigt) |
| SELECT | sélection (LED) |
| MUTE | Go : plein / 0 (LED = executor actif, niveau > 0) |
| SOLO | Flash : plein tant qu'on appuie, puis retour au niveau d'avant |
| REC | Off : niveau 0 |
| fader master | Grand Master |
| ◄ BANK ► | page précédente / suivante du frame EXEC |
| REW / FF / STOP | cue list principale (la 1re de la console) : précédente / suivante / Stop |
| molette | choisit une cue (affichée 3 s sur l'écran de la X-Touch, à droite du 7 segments), sans la jouer |
| PLAY | GO : la cue choisie à la molette, sinon départ / reprise / cue suivante |
| LED de transport | STOP = conduite arrêtée ; PLAY = en lecture, clignote = GO en attente (pause ou cue visée) ;
  FF / REW = appui, et saut en cours (NEXT / PREV) |
| LED ◄ BANK ► | une page existe de ce côté (toujours, si les pages bouclent) ; allumée aussi pendant l'appui |
| LED REC | allumée pendant l'appui (Off) |
| vumètres | niveau réel de l'executor : fader x Grand Master |
| couronnes | niveau de l'executor (remplissage depuis la gauche) — en attendant le programmeur (phase 5) |
| écrans | nom (7 car.) + niveau en % ; couleur = couleur de fond du fader dans QLC+ |
| 7 segments | page (assignment) + bank de mémoires (3 chiffres de gauche) + n° de cue |

Mémoires motorisées (``memoires.py``, 2026-12-10) : la position de tous les faders d'executors (toutes pages).

| X-Touch | Action |
|---|---|
| F1 à F8 | rappeler la mémoire 1 à 8 de la bank : les faders y vont en fondu (moteurs et QLC+) |
| F tenu + molette | temps de fondu de cette mémoire (0,1 s par cran jusqu'à 3 s, puis 0,5 s, puis 1 s) |
| SAVE tenu + F1 à F8 | enregistrer la position actuelle des faders d'executors dans cette mémoire |
| ◄ CHANNEL ► | bank de mémoires précédente / suivante |
| PLAY / REW / FF / STOP | séquence de mémoires (réglage ``transport`` = "memoires", défaut) : GO, GO-, GO sans fondu,
  arrêt du fondu ; la molette vise une mémoire (prochain GO). Avec "cuelist" : cue list de QLC+ (tableau du haut) |
| LED | F = dernière mémoire rappelée ou enregistrée ; ◄ CHANNEL ► = bank possible de ce côté |
"""
import time
import unicodedata

from xtouch_image import sysex                    # code commun (dossier commun du dépôt)
from xtouch_mode import Mode

from xq.memoires import Banque, Memoires, PAR_BANK

NOTE_REC, NOTE_SOLO, NOTE_MUTE, NOTE_SELECT = 0x00, 0x08, 0x10, 0x18
NOTE_TOUCH = 0x68                                       # 0x68-0x6F tranches, 0x70 master
NOTE_BANK_L, NOTE_BANK_R = 0x2E, 0x2F
NOTE_REW, NOTE_FF, NOTE_STOP, NOTE_PLAY = 0x5B, 0x5C, 0x5D, 0x5E
CC_TIMECODE, CC_ASSIGN_L, CC_ASSIGN_R = 0x40, 0x4B, 0x4A
NOTE_F1, NOTE_SAVE = 0x36, 0x50                         # F1-F8 = 0x36-0x3D (vérifié, XTouch-LV1) ; SAVE : norme
#                                                         Mackie, pas encore vu sur la X-Touch de Joseph
NOTE_CH_L, NOTE_CH_R = 0x30, 0x31                       # ◄ CHANNEL ► (vérifié, XTouch-LV1)
NOTES_MEMOIRES = tuple(range(NOTE_F1, NOTE_F1 + PAR_BANK)) + (NOTE_SAVE, NOTE_CH_L, NOTE_CH_R)
ANNONCE = 2.5                                           # s d'affichage d'un message (STORED, RECALL, BANK…)
CC_JOG = 0x3C                                           # molette : 0x01-0x3F horaire, 0x41-0x7F anti-horaire
CC_RING = 0x30                                          # couronne de l'encodeur n : 0x30 + n ; 0x20 | 1-11 = remplissage
VU_MAX, VU_RENVOI = 12, 0.08                            # vumètre 0-12 (0xD0) ; renvoyé sinon il retombe : à 0,25 s
#                                                         (XTouch-LV1) la chute se voit et le niveau fixe clignote
AFFICHE_CURSEUR = 3.0                                   # secondes d'affichage de la cue visée par la molette
STOPPE, JOUE, PAUSE = 0, 1, 2                           # VCCueList::PlaybackStatus de QLC+
SECOURS_SAUT = 0.5                                      # saut : NEXT / PREV suivant sans confirmation de QLC+ au bout de 0,5 s
DEBIT = 0.03                                            # au plus un envoi par fader toutes les 30 ms (le dernier part)
BLANC, ETEINT = 7, 0


def ascii7(texte, n=7):
    t = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode("ascii")
    return t[:n]


def couleur_mc(nom):
    """« #rrggbb » (ou « #aarrggbb ») de QLC+ -> couleur d'écran Mackie (bits R=1, V=2, B=4) ; blanc par défaut."""
    h = (nom or "").lstrip("#")
    if len(h) == 8:
        h = h[2:]
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return BLANC
    m = max(r, g, b)
    if m < 40:
        return BLANC                                    # fond noir ou très sombre : blanc, lisible
    s = m * 0.55                                        # relatif : #2e7d32 = vert, #1565c0 = bleu, #ff8f00 = jaune
    return (r >= s) | (g >= s) << 1 | (b >= s) << 2


def seg_codes(texte, largeur):
    """Repris de XTouch-LV1 (``surface/display.py``) : texte -> codes 7 segments, aligné à droite."""
    out = []
    for c in texte.upper():
        if c == "." and out:
            out[-1] |= 0x40
            continue
        o = ord(c)
        if 0x40 <= o <= 0x5F:
            out.append(o - 0x40)
        elif 0x20 <= o <= 0x3F and c != "+":
            out.append(o)
        else:
            out.append(0x20)
    out = out[-largeur:]
    return [0x20] * (largeur - len(out)) + out


def _est(w, mot):
    return mot in str(w.get("type", "")).lower()


def _ordre(widgets):
    """En lignes (haut -> bas), puis de gauche à droite."""
    ws = sorted(widgets, key=lambda w: (w.get("geometry", {}).get("y", 0), w.get("geometry", {}).get("x", 0)))
    lignes = []
    for w in ws:
        g = w.get("geometry", {})
        y, h = g.get("y", 0), max(g.get("height", 0), 1)
        if lignes and abs(y - lignes[-1][0]) < h / 2:
            lignes[-1][1].append(w)
        else:
            lignes.append((y, [w]))
    return [w for _, ligne in lignes for w in sorted(ligne, key=lambda w: w.get("geometry", {}).get("x", 0))]


def _parcourir(w, cb):
    cb(w)
    for c in w.get("children", ()):
        _parcourir(c, cb)


def _faders_visibles(frame):
    """Faders de la page courante d'un frame (et de ses sous-frames, page courante aussi)."""
    out = []
    cur = frame.get("currentPage", 0) if frame.get("multiPageMode") or frame.get("totalPages", 1) > 1 else None
    for c in frame.get("children", ()):
        if cur is not None and c.get("page", 0) != cur:
            continue
        if _est(c, "slider"):
            out.append(c)
        elif c.get("children"):
            out += _faders_visibles(c)
    return out


class ModeLumiere(Mode):
    nom, titre = "lumiere", "LIGHTS"

    def __init__(self, ext_a_gauche=True, lien=None, log=None, banque=None, fondu=0.0, transport="memoires"):
        super().__init__()
        self.transport = transport                        # "memoires" : séquence de mémoires ; "cuelist" : QLC+
        self.ext_a_gauche, self.lien = ext_a_gauche, lien
        self.log = log or (lambda *a: None)
        self.strips = []                                  # n° d'executor -> (unité, tranche)
        self.vc, self.en_ligne = None, False
        self.frame, self.cuelist, self.cue = None, None, -1
        self.statut, self.curseur, self.t_curseur = STOPPE, None, 0.0   # cue list : état, cue visée (molette)
        self.file_cue, self.t_cue = [], 0.0               # saut en cours : NEXT / PREV restant à envoyer
        self.attente, self.cue_envoi = None, -1           # saut : confirmation attendue de QLC+ ("cue" / "lecture")
        self.sens_saut = None                             # "NEXT" / "PREV" du saut en cours (LED FF / REW)
        self.tenus, self.phase = set(), None              # touches de transport / BANK tenues ; phase du clignotement
        self.rec_tenus = set()                            # n° d'executor dont REC (Off) est tenu
        self.vu = {}                                      # (unité, tranche) -> (niveau 0-12 envoyé, instant)
        self.execs = []                                   # n° -> widget fader (dict) ou None
        self.val = {}                                     # id du fader -> 0-255 (dernier connu)
        self.gm = 255
        self.sel = None
        self.touche = set()                               # (unité, tranche) sous le doigt (tranche 8 = master)
        self.sous_doigt = {}                              # id du fader -> dernier niveau reçu de QLC+ sous le doigt
        self.flash = {}                                   # n° -> niveau d'avant le flash
        self.a_envoyer, self.t_envoi = {}, {}
        self.libre = {}                                   # fader local (sans QLC+) : n° -> 0-255
        self.dirty, self.t_render = True, 0.0
        self.relu = True                                  # bascule : relecture de QLC+ demandée et reçue
        self.annonce, self.t_annonce = "", 0.0            # message sur l'écran de la X-Touch (mémoires)
        self.mem = Memoires(banque or Banque(), self._faders_exec, self._regler_id, self._touche_id, fondu,
                            annoncer=self._annoncer, log=self.log)

    # -- cycle de vie --------------------------------------------------------------------------------------
    def attacher(self, core):
        super().attacher(core)
        units = list(range(len(core.units)))
        units.sort(key=lambda u: (core.units[u].kind == "main") == self.ext_a_gauche)
        self.strips = [(u, ch) for u in units for ch in range(8)]
        self.execs = [None] * len(self.strips)
        self.touche.clear()                               # rattaché (autres unités) : rien sous le doigt, tout redit
        self.vu.clear()
        if self.vc is not None:
            self._executors()

    def demarrer(self):
        if self.lien:
            self.lien.demarrer()
        self.render(force=True)

    def arreter(self):
        if self.lien:
            self.lien.arreter()

    def visible(self, oui, now):
        self.vu.clear()                                   # vumètres renvoyés en entier au retour
        if oui:
            self.render(force=True)

    def preparer(self, now):
        """Bascule vers Lumière : relire toute la console de QLC+ (niveaux, page, cue) avant de rendre la surface."""
        self.relu = not (self.lien and self.en_ligne)
        if not self.relu:
            self.lien.relire()

    def pret(self, now):
        return self.relu

    def _faders_exec(self):
        """Mémoires : {id: (niveau, nom)} de tous les faders d'executors (toutes les pages du frame EXEC ; sans
        frame EXEC, ceux de la 1re page de la console)."""
        out, racine = {}, self.frame
        if racine is None:
            pages = (self.vc or {}).get("pages", ())
            racine = pages[0] if pages else None
        if racine is None or not self.en_ligne:
            return out

        def cb(w):
            if _est(w, "slider") and w is not racine:
                out[w["id"]] = (self.val.get(w["id"], 0), w.get("caption", ""))
        _parcourir(racine, cb)
        return out

    def _regler_id(self, wid, v):
        """Mémoires : un fader (même hors de la page affichée) -> QLC+, débit limité ; le moteur suit."""
        if self.val.get(wid) != v:
            self.val[wid] = v
            self.a_envoyer[wid] = v
            self.dirty = True

    def _annoncer(self, texte):
        self.annonce, self.t_annonce, self.dirty = texte, time.monotonic(), True
        self.log("Lumière : %s" % texte)

    def notification(self, now):
        """Message pour l'écran du PC (``notif.py``) : celui de l'écran de la X-Touch, ou None. Lu depuis le fil
        de tkinter (lectures simples)."""
        if self.transport == "memoires" and self.t_curseur and now - self.t_curseur < AFFICHE_CURSEUR:
            cur, vise = self.mem.dernier, self.mem.curseur
            if vise:
                return "MEMORY %s   >> GO : %d.%d" % (("%d.%d" % cur if cur else "-",) + vise)
        if self.t_annonce and now - self.t_annonce < ANNONCE:
            return self.annonce
        return None

    def etat(self):
        if not self.lien:
            return "no QLC+ configured"
        if not self.en_ligne:
            return "waiting for QLC+ %s:%d" % (self.lien.host, self.lien.port)
        page = ""
        if self.frame:
            page = ", page %d/%d" % (self.frame.get("currentPage", 0) + 1, self.frame.get("totalPages", 1))
        mem = ", last memory %d.%d" % self.mem.dernier if self.mem.dernier else ""
        return "QLC+ %s, %d executors%s, bank %d%s" % (self.lien.host, sum(1 for e in self.execs if e), page,
                                                       self.mem.bank, mem)

    # -- QLC+ -> surface -----------------------------------------------------------------------------------
    def tick(self, now):
        if self.lien:
            while True:
                try:
                    ev = self.lien.events.get_nowait()
                except Exception:
                    break
                self._evenement(ev)
        for wid, v in list(self.a_envoyer.items()):        # dernier niveau en attente (débit limité)
            if now - self.t_envoi.get(wid, 0) >= DEBIT:
                self._envoyer_niveau(wid, v, now)
        if self.file_cue and self.lien and self.cuelist and (self.attente is None or now - self.t_cue >= SECOURS_SAUT):
            if self.attente:
                self.log("Lumière : saut sans confirmation de QLC+ depuis %.1f s, ordre suivant quand même" % SECOURS_SAUT)
            self.t_cue, self.attente, self.cue_envoi = now, "cue", self.cue
            self.lien.envoyer("%d|%s" % (self.cuelist["id"], self.file_cue.pop(0)))
        phase = int(now * 2) % 2 if self._go_en_attente() else None
        if phase != self.phase:                           # clignotement de PLAY (2 Hz)
            self.phase, self.dirty = phase, True
        if self.sens_saut and not self.file_cue and self.attente is None:
            self.sens_saut, self.dirty = None, True       # saut fini : FF / REW s'éteignent
        self.mem.tick(now)
        if self.mem.change:
            self.mem.change, self.dirty = False, True
        if self.t_annonce and now - self.t_annonce >= ANNONCE:
            self.t_annonce, self.dirty = 0.0, True
        if self.t_curseur and now - self.t_curseur >= AFFICHE_CURSEUR:
            self.t_curseur = 0.0                          # fin de l'affichage de la cue visée
            self.dirty = True
        if self.dirty and now - self.t_render >= 0.04:
            self.t_render = now
            self.render()
        self._vumetres(now)

    def _evenement(self, ev):
        kind = ev[0]
        if kind in ("up", "vc", "relu"):
            self.en_ligne = True
            self._charger(ev[1])
            if kind == "relu":
                self.relu = True
                self.log("Lumière : état de QLC+ relu pour la bascule")
        elif kind == "down":
            self.en_ligne = False
            self.relu = True                              # plus rien à attendre
            self.flash.clear()
            self.file_cue, self.attente = [], None
            self.mem.arreter()
        elif kind == "msg":
            self._message(ev[1])
        self.dirty = True

    def _charger(self, vc):
        self.vc = vc
        frames, faders, cues = [], [], []

        def cb(w):
            t = str(w.get("type", "")).lower()
            if "frame" in t and ascii7(w.get("caption", ""), 99).strip().upper().startswith("EXEC"):
                frames.append(w)
            if "slider" in t:
                faders.append(w)
                self.val.setdefault(w["id"], int(w.get("value", 0)))
            if "cue" in t:
                cues.append(w)

        for page in vc.get("pages", ()):
            _parcourir(page, cb)
        for w in faders:                                  # vc.json fait foi pour les niveaux (sauf sous le doigt)
            if not self._touche_id(w["id"]):
                self.val[w["id"]] = int(w.get("value", 0))
        self.frame = frames[0] if frames else None
        self.cuelist = cues[0] if cues else None
        self.cue = int(self.cuelist.get("playbackIndex", -1)) if self.cuelist else -1
        self.statut = int(self.cuelist.get("playbackStatus", STOPPE)) if self.cuelist else STOPPE
        self._executors()

    def _executors(self):
        if self.frame:
            liste = _ordre(_faders_visibles(self.frame))
        else:
            pages = (self.vc or {}).get("pages", ())
            liste = _ordre(_faders_visibles(pages[0])) if pages else []
        liste = liste[:len(self.strips)]
        self.execs = liste + [None] * (len(self.strips) - len(liste))
        self.flash.clear()

    def _message(self, texte):
        p = texte.split("|")
        if p[0] == "GM_VALUE" and len(p) > 1:
            if (0, 8) not in self.touche:
                self.gm = _int(p[1], self.gm)
            return
        if len(p) < 3 or not p[0].isdigit():
            return
        wid, quoi = int(p[0]), p[1]
        if quoi == "SLIDER":
            if self._touche_id(wid):
                self.sous_doigt[wid] = _int(p[2], 0)      # pris au relâchement (QLC+ fait foi)
            else:
                self.val[wid] = _int(p[2], 0)
        elif quoi == "FRAME" and self.frame and wid == self.frame["id"]:
            self.frame["currentPage"] = _int(p[2], 0)
            self._executors()
        elif quoi == "CUE" and self.cuelist and wid == self.cuelist["id"]:
            self.cue = _int(p[2], -1)
            self.log("Lumière : QLC+ cue en cours = %d" % (self.cue + 1))
            if self.curseur == self.cue:
                self.curseur = None
            self._confirmer()
        elif quoi == "CUE_STATE" and self.cuelist and wid == self.cuelist["id"] and len(p) > 3:
            self.statut, self.cue = _int(p[2], STOPPE), _int(p[3], self.cue)
            self.log("Lumière : QLC+ conduite %s, cue %d" % (("arrêtée", "en lecture", "en pause")[self.statut % 3],
                                                             self.cue + 1))
            self._confirmer()

    def _confirmer(self):
        """Saut : QLC+ a joué l'ordre précédent (la cue a changé, ou la lecture a repris) ; le suivant part au
        prochain tick. QLC+ 5.3.1 ne garde qu'un ordre par cycle : sans cette attente, des NEXT se perdraient ;
        avec un écart fixe (0,1 s autrefois), chaque cue intermédiaire restait assez longtemps pour se voir."""
        if (self.attente == "cue" and self.cue != self.cue_envoi
                or self.attente == "lecture" and self.statut == JOUE):
            self.attente = None

    def _touche_id(self, wid):
        for n, w in enumerate(self.execs):
            if w and w["id"] == wid:
                return self.strips[n] in self.touche
        return False

    def assignee(self, unit, note):
        """Touches qui servent en Lumière (LED allumée tant qu'elles sont appuyées, ``Coeur._led_appui``) : REC /
        SOLO / MUTE / SELECT des tranches qui ont un executor, ◄ BANK ►, REW / FF / STOP / PLAY."""
        if note < 0x20:
            n = self._n(unit, note & 0x07)
            return n is not None and n < len(self.execs) and self.execs[n] is not None
        main = self.core.units[unit].kind == "main"
        return main and note in (NOTE_REW, NOTE_FF, NOTE_STOP, NOTE_PLAY, NOTE_BANK_L, NOTE_BANK_R) + NOTES_MEMOIRES

    # -- surface -> QLC+ -----------------------------------------------------------------------------------
    def _n(self, unit, ch):
        try:
            return self.strips.index((unit, ch))
        except ValueError:
            return None

    def _niveau(self, n):
        w = self.execs[n] if n is not None and n < len(self.execs) else None
        if w is None:
            return self.libre.get(n)
        return self.val.get(w["id"], 0)

    def _regler(self, n, v, now, tout_de_suite=False):
        w = self.execs[n]
        if w is None:
            self.libre[n] = v
            return
        self.val[w["id"]] = v
        if tout_de_suite:
            self._envoyer_niveau(w["id"], v, now)
        else:
            self.a_envoyer[w["id"]] = v

    def _envoyer_niveau(self, wid, v, now):
        self.a_envoyer.pop(wid, None)
        self.t_envoi[wid] = now
        if self.lien:
            self.lien.envoyer("%d|%d" % (wid, v))

    def entree(self, unit, st, d1, d2, now):
        kind, ch = st & 0xF0, st & 0x0F
        main = self.core.units[unit].kind == "main"
        if kind == 0xE0:
            v14 = d1 | d2 << 7
            v = round(v14 * 255 / 16383)
            self.ecrire(unit, (st, d1, d2))               # écho : le moteur garde la position du doigt
            if ch == 8 and main:
                self.gm = v
                if self.lien:
                    self.lien.envoyer("GM_VALUE|%d" % v)
            else:
                n = self._n(unit, ch)
                if n is not None:
                    self._regler(n, v, now)
            self.dirty = True
            return
        if kind == 0xB0:
            self.log("Lumière : CC %02X = %02X (%s)" % (d1, d2, self.core.units[unit].name))
            if d1 == CC_JOG and main:
                pas = -(d2 & 0x3F or 1) if d2 & 0x40 else (d2 & 0x3F or 1)
                f = [n for n in range(NOTE_F1, NOTE_F1 + PAR_BANK) if n in self.tenus]
                if f:                                     # F tenu + molette : fondu de cette mémoire
                    self.mem.regler_fondu(f[0] - NOTE_F1 + 1, pas)
                elif self.transport == "memoires":
                    if self.mem.viser(pas):
                        self.t_curseur, self.t_annonce, self.dirty = now, 0.0, True
                else:
                    self._molette(pas, now)
            return
        if kind != 0x90:
            return
        appui = d2 > 0
        if NOTE_TOUCH <= d1 <= NOTE_TOUCH + 8:            # toucher des faders
            cle = (unit, d1 - NOTE_TOUCH)
            if appui:
                self.touche.add(cle)
            else:
                self.touche.discard(cle)
                n = self._n(*cle)
                w = self.execs[n] if n is not None else None
                if w is not None and w["id"] in self.sous_doigt and w["id"] not in self.a_envoyer:
                    self.val[w["id"]] = self.sous_doigt.pop(w["id"])
                self.dirty = True                         # le moteur reprend la valeur de QLC+
            return
        if d1 < 0x20:
            groupe, n = d1 & 0x18, self._n(unit, d1 & 0x07)
            if n is None:
                return
            if groupe == NOTE_SELECT and appui:
                self.sel = None if self.sel == n else n
            elif groupe == NOTE_MUTE and appui:          # Go : plein / 0
                self._regler(n, 0 if (self._niveau(n) or 0) > 0 else 255, now, True)
            elif groupe == NOTE_SOLO:                    # Flash
                if appui and n not in self.flash:
                    self.flash[n] = self._niveau(n) or 0
                    self._regler(n, 255, now, True)
                elif not appui and n in self.flash:
                    self._regler(n, self.flash.pop(n), now, True)
            elif groupe == NOTE_REC and appui:           # Off
                self.rec_tenus.add(n)
                self.flash.pop(n, None)
                self._regler(n, 0, now, True)
            elif groupe == NOTE_REC:
                self.rec_tenus.discard(n)
            self.dirty = True
            return
        if main and d1 in NOTES_MEMOIRES:
            (self.tenus.add if appui else self.tenus.discard)(d1)
            self.dirty = True
            if appui:
                self.log("Lumière : touche %02X (mémoires)" % d1)
                self._touche_memoire(d1, now)
            return
        if main and d1 in (NOTE_REW, NOTE_FF, NOTE_STOP, NOTE_PLAY, NOTE_BANK_L, NOTE_BANK_R):
            (self.tenus.add if appui else self.tenus.discard)(d1)
            self.dirty = True
        if appui:
            self.log("Lumière : touche %02X (%s)" % (d1, self.core.units[unit].name))
        if not appui or not self.lien:
            return
        if d1 in (NOTE_BANK_L, NOTE_BANK_R) and self.frame:
            self.lien.envoyer("%d|%s" % (self.frame["id"], "PREV_PG" if d1 == NOTE_BANK_L else "NEXT_PG"))
        elif self.transport == "memoires" and d1 in (NOTE_PLAY, NOTE_FF, NOTE_REW, NOTE_STOP):
            self.t_curseur = 0.0
            if d1 == NOTE_STOP:
                self.mem.stop()
            elif not self.en_ligne:
                self._annoncer("QLC+ OFFLINE - nothing done")
            else:
                self.mem.go(now, -1 if d1 == NOTE_REW else 1, fondu=d1 != NOTE_FF)
        elif self.cuelist and d1 == NOTE_PLAY:
            self._go()
        elif self.cuelist and d1 in (NOTE_REW, NOTE_FF, NOTE_STOP):
            cmd = {NOTE_REW: "PREV", NOTE_FF: "NEXT", NOTE_STOP: "STOP"}[d1]
            self.curseur, self.file_cue, self.attente = None, [], None
            self.lien.envoyer("%d|%s" % (self.cuelist["id"], cmd))

    def _touche_memoire(self, d1, now):
        if NOTE_F1 <= d1 < NOTE_F1 + PAR_BANK:
            if not self.en_ligne:
                self._annoncer("QLC+ OFFLINE - nothing done")
            elif NOTE_SAVE in self.tenus:
                self.mem.enregistrer(d1 - NOTE_F1 + 1)
            else:
                self.mem.rappeler(d1 - NOTE_F1 + 1, now)
        elif d1 in (NOTE_CH_L, NOTE_CH_R):
            self.mem.changer_bank(-1 if d1 == NOTE_CH_L else 1)

    # -- cue list : molette + GO ---------------------------------------------------------------------------
    def _nb_cues(self):
        return len(self.cuelist.get("steps", ())) if self.cuelist else 0

    def _nom_cue(self, i):
        steps = self.cuelist.get("steps", ()) if self.cuelist else ()
        if not 0 <= i < len(steps):
            return ""
        st = steps[i]
        return st.get("note") or st.get("funcName") or ""

    def _molette(self, pas, now):
        """La molette déplace la cue visée (sans rien déclencher) ; GO (PLAY) y va."""
        n = self._nb_cues()
        if not n:
            return
        depart = self.curseur if self.curseur is not None else self.cue          # 1er cran : depuis la cue en cours
        self.curseur = max(0, min(n - 1, depart + pas))
        self.t_curseur = now or time.monotonic()
        self.log("Lumière : molette %+d -> cue visée %d (%s)" % (pas, self.curseur + 1, self._nom_cue(self.curseur)))
        self.dirty = True

    def _go(self):
        """GO façon grandMA. Cue visée à la molette : y aller. Conduite arrêtée : STEP + PLAY (départ à cette cue).
        En lecture : autant de NEXT / PREV que nécessaire (chemin le plus court, la conduite boucle), chacun dès que
        QLC+ a confirmé le précédent (``_confirmer``, secours SECOURS_SAUT) : les cues intermédiaires ne durent
        qu'un aller-retour avec QLC+. Pas de « pause, STEP, reprise » : dans QLC+ 5.3.1 la reprise écrase le saut
        (Chaser::setPause).
        Sans cue visée : départ, reprise après pause, ou cue suivante."""
        cid = self.cuelist["id"]
        self.log("Lumière : GO (conduite %s, cue %d, visée %s)" % (("arrêtée", "en lecture", "en pause")[self.statut % 3],
                 self.cue + 1, "-" if self.curseur is None else self.curseur + 1))
        n = self._nb_cues()
        if self.file_cue:                                 # saut pas fini : GO = une cue de plus
            self.file_cue.append("NEXT")
        elif self.curseur is not None and self.curseur == self.cue and self.statut == JOUE:
            self.log("Lumière : cue %d déjà en cours, rien à faire" % (self.cue + 1))
        elif self.curseur is not None:
            if self.statut == STOPPE or self.cue < 0 or not n:
                self.lien.envoyer("%d|STEP|%d" % (cid, self.curseur))
                self.lien.envoyer("%d|PLAY" % cid)
            else:
                self.attente = None
                if self.statut == PAUSE:
                    self.lien.envoyer("%d|PLAY" % cid)    # reprise : le 1er NEXT / PREV attend qu'elle soit jouée
                    self.attente, self.t_cue = "lecture", time.monotonic()
                d = (self.curseur - self.cue) % n
                self.file_cue = ["NEXT"] * d if d <= n - d else ["PREV"] * (n - d)
                self.sens_saut = self.file_cue[0] if self.file_cue else None
                self.log("Lumière : saut %d -> %d : %s" % (self.cue + 1, self.curseur + 1,
                                                          " ".join(self.file_cue) or "rien"))
        elif self.statut == JOUE:
            self.lien.envoyer("%d|NEXT" % cid)
        else:
            self.lien.envoyer("%d|PLAY" % cid)
        self.curseur, self.t_curseur = None, 0.0
        self.dirty = True

    # -- affichage -----------------------------------------------------------------------------------------
    def render(self, force=False):
        self.dirty = False
        for u, unit in enumerate(self.core.units):
            top, bot, cols = "", "", []
            for ch in range(8):
                n = self._n(u, ch)
                w = self.execs[n] if n is not None else None
                v = self._niveau(n)
                if w is not None:
                    top += ascii7(w.get("caption", "")).center(7)
                    cols.append(couleur_mc(w.get("bgColor")))
                else:
                    top += ("EXEC %d" % (n + 1) if not self.en_ligne else "").center(7)
                    cols.append(BLANC if not self.en_ligne else ETEINT)
                bot += ("" if v is None and self.en_ligne else "  --" if v is None
                        else "%3d %%" % round(v * 100 / 255)).center(7)
                self._led(u, NOTE_SELECT + ch, n == self.sel and w is not None, force)
                self._led(u, NOTE_MUTE + ch, w is not None and (v or 0) > 0, force)
                self._led(u, NOTE_SOLO + ch, n in self.flash, force)
                self._led(u, NOTE_REC + ch, n in self.rec_tenus, force)
                if (u, ch) not in self.touche:
                    self._moteur(u, ch, v or 0, force)
                pos = round((v or 0) * 11 / 255) if w is not None else 0
                self._cc(u, CC_RING + ch, 0x20 | pos if pos else 0, force)
            if not self.en_ligne and unit.kind == "main" and self.lien:
                bot = ("QLC+ OFFLINE %s:%d" % (self.lien.host, self.lien.port)).center(56)[:56]
            elif unit.kind == "main" and self.transport == "memoires" and self.t_curseur and self.mem.curseur:
                cur = "%d.%d" % self.mem.dernier if self.mem.dernier else "-"
                bot = ("MEMORY %s   >> GO : %d.%d" % ((cur,) + self.mem.curseur)).center(56)[:56]
            elif unit.kind == "main" and self.t_annonce:
                bot = self.annonce.center(56)[:56]
            elif unit.kind == "main" and self.t_curseur and self.curseur is not None:
                now_txt = ("%d %s" % (self.cue + 1, ascii7(self._nom_cue(self.cue), 16))) if self.cue >= 0 else "-"
                bot = ("CUE %s   >> GO : %d %s" % (now_txt, self.curseur + 1,
                                                    ascii7(self._nom_cue(self.curseur), 16))).center(56)[:56]
            for off, text in ((0, top), (56, bot)):
                line = text.encode("ascii")[:56].ljust(56)
                if force or bytes(self.images[u].lcd[off:off + 56]) != line:
                    self.ecrire(u, sysex(unit.dev_id, (0x12, off) + tuple(line)))
            if force or self.images[u].colors != tuple(cols):
                self.ecrire(u, sysex(unit.dev_id, (0x72,) + tuple(cols)))
            if unit.kind == "main":
                if (u, 8) not in self.touche:
                    self._moteur(u, 8, self.gm, force)
                self._segments(u, force)
                self._transport(u, force)
                self._banks(u, force)
                self._memoires(u, force)

    def _banks(self, u, force):
        """◄ BANK ► allumées quand une page existe de ce côté du frame EXEC (ou pendant l'appui)."""
        f = self.frame if self.en_ligne else None
        tot, cur = (f.get("totalPages", 1), f.get("currentPage", 0)) if f else (1, 0)
        boucle = bool(f and f.get("pagesLoop")) and tot > 1
        self._led(u, NOTE_BANK_L, boucle or cur > 0 or NOTE_BANK_L in self.tenus, force)
        self._led(u, NOTE_BANK_R, boucle or cur < tot - 1 or NOTE_BANK_R in self.tenus, force)

    def _memoires(self, u, force):
        m = self.mem
        for i in range(PAR_BANK):
            self._led(u, NOTE_F1 + i, m.dernier == (m.bank, i + 1) or NOTE_F1 + i in self.tenus, force)
        self._led(u, NOTE_SAVE, NOTE_SAVE in self.tenus, force)
        self._led(u, NOTE_CH_L, m.bank > 1 or NOTE_CH_L in self.tenus, force)
        self._led(u, NOTE_CH_R, m.banque.plus_loin(m.bank) or NOTE_CH_R in self.tenus, force)

    def _vumetres(self, now):
        """Vumètre de chaque tranche = niveau réel de l'executor (fader x Grand Master), seulement si affiché."""
        if self.core is None or self.core.actif != self.nom:
            return
        for n, (u, ch) in enumerate(self.strips):
            v = self._niveau(n) if self.execs[n] is not None and self.en_ligne else 0
            lvl = round((v or 0) * self.gm * VU_MAX / (255 * 255))
            prev = self.vu.get((u, ch))
            if prev is None or prev[0] != lvl or (lvl > 0 and now - prev[1] >= VU_RENVOI):
                self.ecrire(u, (0xD0, ch << 4 | lvl))
                self.vu[(u, ch)] = (lvl, now)

    def _cc(self, u, cc, v, force):
        if force or self.images[u].cc.get(cc) != v:
            self.ecrire(u, (0xB0, cc, v))

    def _go_en_attente(self):
        """GO a autre chose à faire que « cue suivante » : reprise après pause, ou saut vers la cue visée."""
        if self.transport == "memoires":
            return bool(self.en_ligne and self.mem.curseur)
        return bool(self.en_ligne and self.cuelist and (self.statut == PAUSE or self.curseur is not None))

    def _transport(self, u, force):
        """LED de transport = état de la conduite (cue list principale)."""
        if self.transport == "memoires":                  # PLAY : fondu en cours (clignote : mémoire visée)
            allume = {
                NOTE_STOP: NOTE_STOP in self.tenus,
                NOTE_PLAY: (self.phase == 0) if self._go_en_attente() else self.mem.fondu is not None,
                NOTE_FF: NOTE_FF in self.tenus,
                NOTE_REW: NOTE_REW in self.tenus,
            }
            for note, oui in allume.items():
                self._led(u, note, oui, force)
            return
        cl = bool(self.en_ligne and self.cuelist)
        allume = {
            NOTE_STOP: cl and self.statut == STOPPE or NOTE_STOP in self.tenus,
            NOTE_PLAY: (self.phase == 0) if self._go_en_attente() else (cl and self.statut == JOUE),
            NOTE_FF: cl and self.sens_saut == "NEXT" or NOTE_FF in self.tenus,
            NOTE_REW: cl and self.sens_saut == "PREV" or NOTE_REW in self.tenus,
        }
        for note, oui in allume.items():
            self._led(u, note, oui, force)

    def _led(self, u, note, allumee, force):
        v = 127 if allumee else 0
        if force or self.images[u].leds.get(note, 0) != v:
            self.ecrire(u, (0x90, note, v))

    def _moteur(self, u, ch, v, force):
        cur = self.images[u].faders.get(ch)
        if cur is not None and round((cur[0] | cur[1] << 7) * 255 / 16383) == v:
            if force:                                     # même niveau 8 bits : garder la position fine du doigt
                self.ecrire(u, (0xE0 | ch,) + tuple(cur))
            return
        v14 = round(v * 16383 / 255)
        self.ecrire(u, (0xE0 | ch, v14 & 0x7F, v14 >> 7))

    def _segments(self, u, force):
        page = (self.frame.get("currentPage", 0) + 1) if self.frame else 1
        if self.transport == "memoires":                  # mémoire en cours (n.n), visée à droite
            cue = "%d.%d" % self.mem.dernier if self.mem.dernier else ""
            if self.mem.curseur:
                cue = _seg_gauche(cue, 3) + _seg_droite("%d.%d" % self.mem.curseur, 4)
        else:
            cue = "%d" % (self.cue + 1) if self.cuelist and self.cue >= 0 else ""
            if self.curseur is not None:                  # cue en cours à gauche, cue visée à droite
                cue = "%-3s %3d" % (cue, self.curseur + 1)
        cue = "%3d" % self.mem.bank + _seg_droite(cue, 7)  # 3 chiffres de gauche : bank de mémoires
        a = seg_codes("%2d" % page, 2)
        codes = [(CC_ASSIGN_L, a[0]), (CC_ASSIGN_R, a[1])]
        t = seg_codes(cue, 10)
        codes += [(CC_TIMECODE + i, t[9 - i]) for i in range(10)]
        for cc, v in codes:
            if force or self.images[u].cc.get(cc) != v:
                self.ecrire(u, (0xB0, cc, v))


def _chiffres(texte):
    """Nombre de chiffres du 7 segments : un « . » se pose sur le chiffre d'avant."""
    return len(texte) - sum(1 for i, c in enumerate(texte) if c == "." and i > 0)


def _seg_droite(texte, n):
    return " " * max(0, n - _chiffres(texte)) + texte


def _seg_gauche(texte, n):
    return texte + " " * max(0, n - _chiffres(texte))


def _int(s, defaut):
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return defaut

