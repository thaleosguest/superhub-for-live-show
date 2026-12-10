"""Côté REAPER de la X-Touch : transport (lecture, arrêt, enregistrement, boucle, marqueurs, jog) et bascule
LV1 <-> REAPER + SAVE (AppControl), touches WRITE / READ / TRIM (ReaperKeys).

Déplacé de `xtouch_lv1_display.py` (étape 8h du refactor, 19/10/2026)."""
import threading
import time

from bridge.journal import JOURNAL
from surface.notes import (NOTE_CLICK, NOTE_CYCLE, NOTE_DISPLAY, NOTE_DOWN, NOTE_DROP, NOTE_ENTER, NOTE_FF,
                           NOTE_LEFT, NOTE_MARKER, NOTE_PLAY, NOTE_RECORD, NOTE_REPLACE, NOTE_REW, NOTE_RIGHT,
                           NOTE_READ_OFF, NOTE_SAVE, NOTE_SCRUB, NOTE_STOP, NOTE_TRIM, NOTE_UP, NOTE_WRITE,
                           NOTE_ZOOM, TRANSPORT_NOTES)


# ─── Transport X-Touch -> REAPER (demande de Joseph, 15/10 : la surface coupée en deux, tranches = LV1,
# transport / navigation = Reaper pour le virtual soundcheck). Notes : surface/notes.py.

class TransportControl:
    """◄◄ ►► ■ ► ● -> transport Reaper (◄◄ / ►► tenus) ; CYCLE = boucle, CLICK = métronome ; DROP / REPLACE =
    In / Out de la boucle (position jouée en lecture).
    MARKER seul = poser un marqueur ; flèches ◄ ► = marqueur précédent / suivant, ▲ ▼ = piste précédente / suivante ;
    ZOOM (bascule) : ◄ ► = zoom horizontal, ▲ ▼ = zoom vertical. Jog -> Reaper hors fader de plugin LV1 :
    déplacement du curseur (SCRUB allumé : pas fin). LED = état renvoyé par Reaper."""

    def __init__(self, reaper):
        self.reaper = reaper
        self.zoom = self.scrub = False
        self.marker_down = self.marker_used = False

    def jog(self, notches):
        import reaper_link as R
        if self.scrub:
            act = R.ACT_SCRUB_FWD if notches > 0 else R.ACT_SCRUB_BACK
        else:
            act = R.ACT_JOG_FWD if notches > 0 else R.ACT_JOG_BACK
        for _ in range(min(abs(notches), 8)):
            self.reaper.action(act)

    def on_midi(self, unit, status, d1, d2, t, entries, surface):
        if (status & 0xF0) != 0x90 or d1 not in TRANSPORT_NOTES or unit != surface.master_unit:
            return False
        down = d2 > 0
        if not self.reaper:
            return True
        import reaper_link as R
        name = {NOTE_REW: "rewind", NOTE_FF: "forward"}.get(d1)
        if name:                                         # tenus : avance / retour rapide tant qu'on appuie
            self.reaper.hold(name, down)
            JOURNAL.mark("XT %s %s -> Reaper" % (name, "appui" if down else "relâché"))
            return True
        if d1 == NOTE_MARKER:
            if down:
                self.marker_down, self.marker_used = True, False
            else:
                if not self.marker_used:
                    self.reaper.action(R.ACT_ADD_MARKER)
                    JOURNAL.mark("XT Marker -> Reaper : marqueur posé")
                self.marker_down = False
            return True
        if not down:
            return True
        if d1 in (NOTE_STOP, NOTE_PLAY, NOTE_RECORD, NOTE_CYCLE, NOTE_CLICK):
            cmd = {NOTE_STOP: "stop", NOTE_PLAY: "play", NOTE_RECORD: "record", NOTE_CYCLE: "repeat",
                   NOTE_CLICK: "click"}[d1]
            self.reaper.trigger(cmd)
            JOURNAL.mark("XT %s -> Reaper" % cmd)
        elif d1 in (NOTE_DROP, NOTE_REPLACE):          # In / Out de la boucle (demande de Joseph, 15/10)
            self.reaper.action(R.ACT_EDIT_TO_PLAY)       # en lecture : à la position jouée (à l'arrêt : sans effet)
            self.reaper.action(R.ACT_LOOP_START if d1 == NOTE_DROP else R.ACT_LOOP_END)
            JOURNAL.mark("XT %s -> Reaper : %s de la boucle" % ("Drop" if d1 == NOTE_DROP else "Replace",
                                                                "In" if d1 == NOTE_DROP else "Out"))
        elif d1 == NOTE_ZOOM:
            self.zoom = not self.zoom
        elif d1 == NOTE_SCRUB:
            self.scrub = not self.scrub
        elif d1 in (NOTE_LEFT, NOTE_RIGHT, NOTE_UP, NOTE_DOWN):
            self.marker_used = True
            if self.zoom:
                act = {NOTE_LEFT: R.ACT_ZOOM_OUT_H, NOTE_RIGHT: R.ACT_ZOOM_IN_H,
                       NOTE_UP: R.ACT_ZOOM_IN_V, NOTE_DOWN: R.ACT_ZOOM_OUT_V}[d1]
            else:
                act = {NOTE_LEFT: R.ACT_PREV_MARKER, NOTE_RIGHT: R.ACT_NEXT_MARKER,
                       NOTE_UP: R.ACT_PREV_TRACK, NOTE_DOWN: R.ACT_NEXT_TRACK}[d1]
            self.reaper.action(act)
            JOURNAL.mark("XT flèche %02X -> Reaper action %d" % (d1, act))
        return True

    def leds(self):
        """{note: allumée} pour les boutons de transport."""
        st = self.reaper.state if self.reaper else {}
        return {NOTE_PLAY: st.get("play", False), NOTE_STOP: st.get("stop", False) and not st.get("play", False),
                NOTE_RECORD: st.get("record", False), NOTE_CYCLE: st.get("repeat", False),
                NOTE_CLICK: st.get("click", False), NOTE_ZOOM: self.zoom, NOTE_SCRUB: self.scrub,
                NOTE_MARKER: self.marker_down}


# ─── Bascule LV1 <-> Reaper et SAVE (demande de Joseph, 15/10) ──────────────────────────────────────────────────────
ACT_REAPER_SAVE_AS = 40022   # File: Save project as...


class AppControl:
    """DISPLAY = bascule du premier plan : LV1 devant -> Reaper ; sinon -> LV1. LED DISPLAY allumée = Reaper devant.
    SAVE : Reaper devant -> « Save project as » ; LV1 devant -> Ctrl+S = enregistre la SESSION (demande de Joseph du
    2026-12-09 ; Gain Recall garde alors les gains X32 avec elle ; pas de User Key : « ça me bouffe une User Key ») ;
    autre fenêtre -> rien. Avant le 2026-12-09 : User Key « Store » (scène), jamais assignée chez Joseph."""

    def __init__(self, state, link, reaper, mixer=1, write=True):
        self.state, self.link, self.reaper, self.mixer, self.write = state, link, reaper, mixer, write
        self.front = "autre"
        self.fixing = False
        self.fix_result = None            # (réussi, message, instant) du dernier ENTER / REALIGN (page Patch)
        self.warned = set()
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        import fenetres
        while True:
            self.front = fenetres.front_app(self.mixer)
            time.sleep(0.4)

    def patch_target(self):
        """(vignette, attendu, n, nom) pour lv1_patch.fix_diagonal, tirés de l'état : vignette du pilote (rang dans la rangée),
        lignes de l'entrée B déjà branchées sur le pilote d'après la base, nombre de voies d'entrée (au plus la taille
        du pilote). Lignes = voies des entrées dans l'ordre (2 par canal stéréo), comme diagonal_problems."""
        with self.state.lock:
            name, tile = self.state.driver
            size, routing = self.state.driver_size, self.state.routing
            expect, row = {}, 0
            for (g, ch), t in sorted(self.state.tracks.items()):
                if g != 0:
                    continue
                legs = 2 if t.get("stereo") else 1
                for k, c in enumerate(routing.get(ch, {}).get("play", [])[:legs]):
                    expect[row + k] = c
                row += legs
        n = min(row, size) if (row and size) else None
        return tile, expect, n, name

    def fix_patch(self, source="XT Enter"):
        """ENTER de la X-Touch ou bouton REALIGN de l'écran : un seul à la fois, sur un fil à part."""
        if self.fixing:
            return False
        self.fixing, self.fix_result = True, None
        threading.Thread(target=self._fix_diagonal, args=(source,), daemon=True).start()
        return True

    def _fix_diagonal(self, source="XT Enter"):
        """Refait la diagonale B par clics (lv1_patch), page Patch > Input B ouverte (sinon refusé, sans clic), sur la
        vignette du pilote (sélectionnée au besoin) et seulement si la grille correspond à la base (19/10)."""
        try:
            import lv1_patch
            tile, expect, n, name = self.patch_target()
            t0 = time.time()
            ok, msg = lv1_patch.fix_diagonal(n=n, log=lambda m: JOURNAL.mark("diagonale B : " + m), tile=tile,
                                             expect=expect, name=name)
            msg += " (%.1f s)" % (time.time() - t0)
            self.fix_result = (ok, msg, time.time())
            JOURNAL.mark("%s -> diagonale B : %s" % (source, msg))
            print("  Diagonale B : %s" % msg)
        except Exception as e:
            self.fix_result = (False, "erreur %r" % e, time.time())
            JOURNAL.mark("%s -> diagonale B : erreur %r" % (source, e))
            print("  Diagonale B : erreur %r" % e)
        finally:
            self.fixing = False

    def _switch(self):
        import fenetres
        target = "lv1" if fenetres.front_app(self.mixer) == "reaper" else "reaper"
        ok = fenetres.bring(target, self.mixer)
        JOURNAL.mark("XT Display -> %s au premier plan : %s" % (target, "ok" if ok else "refusé / introuvable"))
        self.front = fenetres.front_app(self.mixer)

    def on_midi(self, unit, status, d1, d2, t, entries, surface):
        if (status & 0xF0) != 0x90 or d1 not in (NOTE_DISPLAY, NOTE_SAVE, NOTE_ENTER) or unit != surface.master_unit:
            return False
        if not d2:
            return True
        if d1 == NOTE_ENTER:
            self.fix_patch("XT Enter")
            return True
        if d1 == NOTE_DISPLAY:
            threading.Thread(target=self._switch, daemon=True).start()
            return True
        import fenetres
        front = fenetres.front_app(self.mixer)
        if front == "reaper":
            if self.reaper:
                self.reaper.action(ACT_REAPER_SAVE_AS)
                JOURNAL.mark("XT Save -> Reaper : Save project as")
        elif front == "lv1":
            if self.write:
                fenetres.ctrl_s()
                JOURNAL.mark("XT Save -> LV1 : Ctrl+S (session)")
            else:
                JOURNAL.mark("XT Save (LV1) : écriture coupée, rien envoyé")
        else:
            JOURNAL.mark("XT Save ignoré : ni la LV1 ni Reaper au premier plan")
        return True


# ─── Touches Automation -> REAPER LV1 (demande de Joseph du 2026-12-09) ──────────────────────────────────────────────
XT_REAPER_KEYS = {NOTE_WRITE: "arm", NOTE_READ_OFF: "mon", NOTE_TRIM: "sync"}
XT_NAMES = {"arm": "ARM ALL", "mon": "MONITOR", "sync": "SYNC"}
XT_ANSWER_WAIT = 3.0          # s : sans réponse de REAPER, on le dit
ALERT_EVERY = 20.0            # s : R2, alerte d'enregistrement redite tant qu'elle dure


class ReaperKeys:
    """WRITE = arm all, READ/OFF = monitor (ON / OFF sur toutes les pistes LV1), TRIM = synchro des pistes, par le
    dossier d'échange (reaper_scenes.SceneBridge : marche aussi avec REAPER sur un autre PC). En B (virtual
    soundcheck), WRITE et READ sont refusés ici même (REAPER refuse aussi). Voyants : WRITE = toutes armées, READ =
    toutes en monitoring (état renvoyé par REAPER) ; la touche clignote en attendant la réponse.
    say(texte) : message sur l'overlay et les écrans (réponse de REAPER, refus, REAPER muet)."""

    def __init__(self, state, scenes, say):
        self.state, self.scenes, self.say = state, scenes, say
        self.alert, self.alert_t = None, 0.0     # R2 : (niveau, texte) de l'alerte d'enregistrement en cours
        self.pending = {}                 # commande -> heure d'envoi (en attente de réponse)

    def on_midi(self, unit, status, d1, d2, t, entries, surface):
        if (status & 0xF0) != 0x90 or d1 not in XT_REAPER_KEYS or unit != surface.master_unit:
            return False
        if not d2:
            return True
        cmd = XT_REAPER_KEYS[d1]
        if self.scenes is None:
            JOURNAL.mark("XT %s : pas de REAPER LV1" % XT_NAMES[cmd])
            self.say("%s: no REAPER" % XT_NAMES[cmd])
            return True
        with self.state.lock:
            on_b = self.state.on_b
        if cmd in ("arm", "mon") and on_b:
            JOURNAL.mark("XT %s refusé : entrées sur B" % XT_NAMES[cmd])
            self.say("%s: refused in B (virtual soundcheck)" % XT_NAMES[cmd])
            return True
        if self.scenes.send_xtouch(cmd):
            self.pending[cmd] = time.monotonic()
        else:
            self.say("%s: REAPER folder unreachable" % XT_NAMES[cmd])
        return True

    def tick(self, now=None):
        """Réponses de REAPER -> say ; commande restée sans réponse -> « no answer »."""
        now = time.monotonic() if now is None else now
        if self.scenes is None:
            return
        self._health(now)
        import queue
        while True:
            try:
                msg = self.scenes.messages.get_nowait()
            except queue.Empty:
                break
            self.pending.clear()
            self.say(msg)
        for cmd, t0 in list(self.pending.items()):
            if now - t0 > XT_ANSWER_WAIT:
                del self.pending[cmd]
                JOURNAL.mark("XT %s : pas de réponse de REAPER" % XT_NAMES[cmd])
                self.say("%s: no answer from REAPER (lv1_scenes not running?)" % XT_NAMES[cmd])

    def _health(self, now):
        """R2 sécurité d'enregistrement : disque presque plein, pilote audio perdu -> bandeau des écrans et overlay,
        redit toutes les ALERT_EVERY s tant que ça dure ; « OK » quand c'est fini. SuperHub le lit dans self.alert."""
        al = self.scenes.health()
        if al and (al != self.alert or now - self.alert_t >= ALERT_EVERY):
            if al != self.alert:
                JOURNAL.mark("REAPER alerte %s : %s" % al)
            self.alert, self.alert_t = al, now
            self.say(al[1])
        elif not al and self.alert:
            JOURNAL.mark("REAPER alerte terminée (%s)" % self.alert[1])
            self.alert = None
            if self.scenes.reaper_fresh():           # REAPER muet (arrêté) : pas de « OK » trompeur
                self.say("REAPER RECORDING: OK again")

    def leds(self, now=None):
        now = time.monotonic() if now is None else now
        sc = self.scenes
        fresh = bool(sc and sc.reaper_fresh())
        blink = int(now * 4) % 2 == 0
        leds = {NOTE_WRITE: fresh and sc.reaper_arm, NOTE_READ_OFF: fresh and sc.reaper_mon, NOTE_TRIM: False}
        for note, cmd in XT_REAPER_KEYS.items():
            if cmd in self.pending:
                leds[note] = blink
        return leds
