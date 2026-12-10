#!/usr/bin/env python3
"""Scènes LV1 <-> marqueurs Reaper : côté pont (le côté Reaper est reaper/lv1_scenes.lua).

Échange par deux fichiers d'une ligne « n°\\tindex\\tnom » dans le dossier du script Lua :
    lv1_to_reaper.txt  : écrit ici à chaque scène rappelée sur la LV1 ;
    reaper_to_lv1.txt  : écrit par Reaper quand la lecture franchit un marqueur de scène -> on rappelle la scène.
LV1 (module Companion + journaux de Joseph) : /Notify/SceneList i:N (i index, s nom)×N, /Notify/CurSceneIndex i,
/Notify/Scene/Name s (scène courante) ; rappel : /Set/CurSceneIndex i (vérifié le 2026-12-09, banc d'essai R0).

Virtual soundcheck (0.9.4, R1, demande de Joseph du 2026-12-09) :
    lv1_state.txt  : écrit ici (au changement, et toutes les 2 s pour dire « je tourne ») : lignes « clé\\tvaleur » :
                     ab A|B|? (entrées de la LV1 sur A ou B, ? = inconnu), bpatch n (canaux hors diagonale B),
                     t secondes depuis 1970 (REAPER tient l'état pour inconnu s'il a plus de 6 s) ;
    reaper_cmd.txt : écrit par REAPER, une ligne « n°\\tcommande » ; « flip » = bouton VSC -> User Key Flip AB.

Touches WRITE / READ / TRIM de la X-Touch (demande de Joseph du 2026-12-09) :
    xtouch_cmd.txt   : écrit ici, une ligne « n°\\tarm|mon|sync » ;
    reaper_state.txt : écrit par REAPER (lv1_scenes.lua) : arm 0|1, mon 0|1 (toutes les pistes LV1 armées / en
                       monitoring : voyants WRITE / READ), msg n°\\ttexte (réponse à la dernière commande), t (dernière
                       ligne : fichier complet). Réécrit toutes les 2 s : inchangé depuis 6 s = REAPER arrêté.
"""
import os
import queue
import sys
import threading
import time

# Dossier d'échange = sous-dossier « exchange » des scripts REAPER (2026-12-09, sécurité : quand REAPER est sur un autre
# PC, seul lui est partagé ; --dossier-reaper désigne alors directement ce partage).
FOLDER = os.path.join((os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))), "reaper", "exchange")
TO_REAPER, TO_LV1 = "lv1_to_reaper.txt", "reaper_to_lv1.txt"
TRACKS_FILE = "lv1_tracks.txt"            # entrées LV1 pour la synchro des pistes (reaper/lv1_sync_tracks.lua)
STATE_FILE, CMD_FILE = "lv1_state.txt", "reaper_cmd.txt"   # virtual soundcheck (0.9.4)
STATE_EVERY = 2.0                         # s : état réécrit même sans changement (REAPER le croit périmé après 6 s)
COMMANDS = ("flip",)                      # commandes acceptées de REAPER
XT_CMD_FILE, RS_FILE = "xtouch_cmd.txt", "reaper_state.txt"   # touches WRITE / READ / TRIM (2026-12-09)
XT_COMMANDS = ("arm", "mon", "sync")
def lv1_session_name(titles):
    """R4 : nom de la session ouverte dans la LV1, lu dans les titres des fenêtres (« eMotion LV1 : Nom* », étoile =
    changements non enregistrés, comme Gain Recall) ; "" si aucune."""
    for title in titles:
        t = (title or "").strip()
        if t.startswith("eMotion LV1"):
            rest = t[len("eMotion LV1"):].strip()
            if rest.startswith(":"):
                name = rest[1:].strip().rstrip("*").strip()
                if name:
                    return name.replace("\t", " ").replace("\n", " ")
    return ""


SEL_ECHO = 3.0                            # s : R3, sélection renvoyée par REAPER après la nôtre = écho
RS_MAX_AGE = 6.0                          # s : reaper_state.txt inchangé depuis plus longtemps = REAPER arrêté

# R2 sécurité d'enregistrement (2026-12-10) : seuils des alertes
DISK_WARN_MIN, DISK_CRIT_MIN = 30, 10     # minutes d'enregistrement restantes (pistes armées) : orange / rouge
DISK_WARN_GB = 5                          # rien d'armé : orange sous 5 Go libres
REC_BYTES = 3                             # octets par échantillon (WAV 24 bits, réglage habituel de REAPER)


def recording_health(rs):
    """Lignes « disk », « rec », « audio » de reaper_state.txt -> (niveau, texte) ou None si tout va bien.
    niveau = "rouge" | "orange" (ceux de SuperHub) ; texte en anglais « TÊTE: détail » (bandeau des écrans)."""
    if not rs:
        return None
    audio = rs.get("audio", "1").split("\t")
    if audio[0] == "0":
        name = audio[1].strip() if len(audio) > 1 else ""
        return "rouge", "REAPER AUDIO: device lost%s" % (" (%s)" % name if name else "")
    d = rs.get("disk", "").split("\t")
    try:
        free_mb, ch, sr = int(d[0]), int(d[1]), int(d[2])
    except (IndexError, ValueError):
        return None
    if free_mb < 0:
        return None
    gb = free_mb / 1024.0
    if ch > 0 and sr > 0:
        mins = free_mb * 1048576.0 / (ch * sr * REC_BYTES) / 60.0
        if mins < DISK_WARN_MIN:
            return ("rouge" if mins < DISK_CRIT_MIN else "orange",
                    "REAPER DISK: %d min left (%.1f GB, %d ch)" % (int(mins), gb, ch))
    elif gb < DISK_WARN_GB:
        return "orange", "REAPER DISK: %.1f GB free" % gb
    return None


class SceneBridge:
    def __init__(self, folder=None, journal=None, poll=0.1):
        self.folder = folder or FOLDER
        try:
            os.makedirs(self.folder, exist_ok=True)
        except OSError:
            pass                             # partage injoignable pour l'instant : les écritures le diront
        self.mark = journal or (lambda _s: None)
        self.seq = int(time.time() * 1000)
        self.requests = queue.Queue()        # noms de scènes à rappeler sur la LV1
        self.commands = queue.Queue()        # commandes de REAPER (bouton VSC : « flip »)
        self.poll = poll
        self.stop_flag = False
        self._tracks_last = None
        self._state_last, self._state_t = None, 0.0
        self.messages = queue.Queue()        # réponses de REAPER aux touches WRITE / READ / TRIM
        self.reaper_arm = self.reaper_mon = False
        self._rs_text, self._rs_seen = None, None
        self.rs = None                       # dernier reaper_state.txt complet (R2 : santé de l'enregistrement)
        self.selections = queue.Queue()      # R3 : entrée LV1 (0-based) sélectionnée dans REAPER, à chaque changement
        self.sel_sent = {}                   # R3 : entrée -> instant où le pont l'a envoyée (écho de REAPER ignoré)
        self._xt_seq = int(time.time() * 1000)
        threading.Thread(target=self._watch, daemon=True).start()

    def send_xtouch(self, cmd):
        """Touche WRITE / READ / TRIM -> xtouch_cmd.txt (« n°\\tarm|mon|sync »), lu par lv1_scenes.lua."""
        if cmd not in XT_COMMANDS:
            return False
        self._xt_seq += 1
        path = os.path.join(self.folder, XT_CMD_FILE)
        for _ in range(20):
            try:
                with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                    f.write("%d\t%s\n" % (self._xt_seq, cmd))
                os.replace(path + ".tmp", path)
                self.mark("-> Reaper touche X-Touch « %s »" % cmd)
                return True
            except OSError:
                time.sleep(0.01)
        self.mark("-> Reaper touche « %s » : fichier %s inaccessible" % (cmd, path))
        return False

    def reaper_fresh(self, now=None):
        """REAPER (lv1_scenes.lua) tourne : reaper_state.txt a changé il y a moins de RS_MAX_AGE s (horloge de CE PC :
        REAPER peut être sur un autre PC)."""
        now = time.monotonic() if now is None else now
        return self._rs_seen is not None and now - self._rs_seen <= RS_MAX_AGE

    def health(self):
        """R2 : (niveau, texte) d'alerte de l'enregistrement REAPER, ou None (tout va bien, ou REAPER muet)."""
        return recording_health(self.rs) if self.reaper_fresh() else None

    def _read_rs(self):
        """reaper_state.txt -> (dict, texte), ou (None, None) s'il manque ou n'est pas complet (« t » en dernier)."""
        try:
            with open(os.path.join(self.folder, RS_FILE), encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            return None, None
        kv = {}
        for line in text.split("\n"):
            k, _, v = line.partition("\t")
            if k:
                kv[k] = v
        return (kv, text) if "t" in kv and "arm" in kv and "mon" in kv else (None, None)

    def write_state(self, ab, bpatch, now=None, sel=-1, show=""):
        """État A/B de la LV1 pour REAPER (lv1_state.txt) : ab = True (B) / False (A) / None (inconnu), bpatch =
        nombre de canaux hors diagonale B, sel = entrée LV1 sélectionnée (0-based, -1 = autre chose ; R3), show = nom
        de la session LV1 (R4, nom du projet REAPER).
        Réécrit au changement, sinon toutes les STATE_EVERY s."""
        now = time.time() if now is None else now
        key = ("?" if ab is None else ("B" if ab else "A"), int(bpatch or 0), int(sel), show or "")
        if key == self._state_last and now - self._state_t < STATE_EVERY:
            return False
        text = "ab\t%s\nbpatch\t%d\nsel\t%d\n%st\t%d\n" % (key[0], key[1], key[2],
                                                         "show\t%s\n" % key[3] if key[3] else "", int(now))
        path = os.path.join(self.folder, STATE_FILE)
        try:
            with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
        except OSError:
            return False
        if key[2] != (self._state_last or (0, 0, None, ""))[2] and key[2] >= 0:
            self.sel_sent[key[2]] = now                  # REAPER va la renvoyer : ce n'est pas un clic dans REAPER
        if key[:2] != (self._state_last or ())[:2]:
            self.mark("-> Reaper état LV1 : entrées sur %s, diagonale B : %d hors place" % key[:2])
        self._state_last, self._state_t = key, now
        return True

    def scene_recalled(self, idx, name):
        """Scène rappelée sur la LV1 -> fichier lu par le script Reaper."""
        self.seq += 1
        path = os.path.join(self.folder, TO_REAPER)
        tmp = path + ".tmp"
        line = "%d\t%d\t%s\n" % (self.seq, idx, (name or "").replace("\t", " ").replace("\n", " "))
        for _ in range(20):                  # le script peut être en train de lire : on réessaie un instant
            try:
                with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                    f.write(line)
                os.replace(tmp, path)
                self.mark("-> Reaper scène %d « %s »" % (idx, name))
                return True
            except OSError:
                time.sleep(0.01)
        self.mark("-> Reaper scène %d : fichier %s inaccessible" % (idx, path))
        return False

    def write_tracks(self, entries):
        """Entrées LV1 [(canal 0-based, nom, (r, g, b) ou None, stéréo)] -> lv1_tracks.txt (synchro des pistes),
        réécrit seulement s'il change. Une ligne par entrée : canal TAB nom TAB r TAB g TAB b TAB stéréo TAB rec TAB
        play (r = -1 : pas de couleur ; rec / play = canaux du pilote, 0-based, séparés par des virgules)."""
        lines = []
        for ent in entries:
            ch, name, rgb, stereo = ent[:4]
            rec, play = (ent[4], ent[5]) if len(ent) > 5 else ([], [])
            r, g, b = rgb if rgb else (-1, -1, -1)
            name = name.replace("\t", " ").replace("\n", " ")
            lines.append("%d\t%s\t%d\t%d\t%d\t%d\t%s\t%s\n" % (ch, name, r, g, b, 1 if stereo else 0,
                                                       ",".join(map(str, rec)), ",".join(map(str, play))))
        text = "".join(lines)
        if not entries or text == self._tracks_last:
            return False
        path = os.path.join(self.folder, TRACKS_FILE)
        try:
            with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
        except OSError:
            return False
        self._tracks_last = text
        self.mark("-> Reaper liste des entrées LV1 (%d)" % len(entries))
        return True

    def _line(self, name):
        try:
            with open(os.path.join(self.folder, name), encoding="utf-8") as f:
                line = f.readline()
        except (OSError, UnicodeDecodeError):
            return None
        if not line.endswith("\n"):          # en cours d'écriture
            return None
        return line.rstrip("\n").split("\t")

    def _read(self):
        """Dernier marqueur de scène franchi : (n°, nom) ou None."""
        parts = self._line(TO_LV1)
        if not parts or len(parts) < 3:
            return None
        return parts[0], "\t".join(parts[2:])

    def _read_cmd(self):
        """Dernière commande de REAPER : (n°, commande) ou None."""
        parts = self._line(CMD_FILE)
        return (parts[0], parts[1].strip().lower()) if parts and len(parts) >= 2 else None

    def _watch(self):
        last = self._read()                  # demande déjà présente au démarrage : ancienne, ignorée
        last = last[0] if last else None
        last_cmd = self._read_cmd()          # idem pour les commandes (un vieux « flip » ne doit jamais repartir)
        last_cmd = last_cmd[0] if last_cmd else None
        rs, _ = self._read_rs()              # réponse déjà là au démarrage : ancienne, pas réaffichée
        last_msg = rs["msg"].split("\t")[0] if rs and "msg" in rs else None
        last_sel = rs.get("sel") if rs else None     # sélection déjà là au démarrage : simple référence
        while not self.stop_flag:
            time.sleep(self.poll)
            rs, text = self._read_rs()
            if rs:
                if text != self._rs_text:        # REAPER le réécrit toutes les 2 s : il tourne
                    self._rs_text, self._rs_seen = text, time.monotonic()
                self.reaper_arm, self.reaper_mon = rs["arm"] == "1", rs["mon"] == "1"
                self.rs = rs
                sel = rs.get("sel")
                if sel is not None and sel != last_sel:
                    echo = time.time() - self.sel_sent.get(int(sel) if sel.lstrip("-").isdigit() else -1, -99) < SEL_ECHO
                    if last_sel is not None and not echo and sel.lstrip("-").isdigit() and int(sel) >= 0:
                        self.selections.put(int(sel))
                        self.mark("<- Reaper : piste sélectionnée = entrée LV1 %d" % (int(sel) + 1))
                    last_sel = sel
                n, _, msg = rs.get("msg", "").partition("\t")
                if n and n != last_msg:
                    last_msg = n
                    if msg:
                        self.messages.put(msg)
                        self.mark("<- Reaper : %s" % msg)
            got = self._read()
            if got and got[0] != last:
                last = got[0]
                self.requests.put(got[1])
                self.mark("<- Reaper : marqueur de scène franchi « %s »" % got[1])
            cmd = self._read_cmd()
            if cmd and cmd[0] != last_cmd:
                last_cmd = cmd[0]
                if cmd[1] in COMMANDS:
                    self.commands.put(cmd[1])
                    self.mark("<- Reaper : commande « %s »" % cmd[1])
                else:
                    self.mark("<- Reaper : commande inconnue « %s » ignorée" % cmd[1])


def scene_index(scenes, name):
    """Index LV1 de la scène de ce nom (le premier si plusieurs), ou None."""
    for idx, n in sorted(scenes.items()):
        if n == name:
            return idx
    return None
