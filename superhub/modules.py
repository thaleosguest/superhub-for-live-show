"""Les modules du hub et leur gestion : lancer, arrêter, surveiller (étape H1 : les programmes tels quels).

Chaque module est décrit par un dictionnaire (valeurs par défaut ci-dessous, remplaçables dans superhub.json) :
- ``cmd`` / ``cwd`` : commande de lancement ; ``%VARIABLES%`` d'environnement acceptées ;
- ``detect`` : comment savoir qu'il tourne, même lancé hors du hub — ``{"mutex": nom}`` (verrou nommé du programme)
  ou ``{"http": url, "server": début de l'en-tête Server}`` ;
- ``exe`` : son exe, pour retrouver ses processus quand il a été lancé hors du hub ; ``ligne`` : sinon, un morceau
  de sa ligne de commande (super bridge lancé par ``py``) ;
- ``arret`` : arrêt propre avant l'arrêt forcé — ``{"http_post": url}`` ou ``{"evenement": nom}`` ; sans arrêt propre
  connu (super bridge, XTouch-LV1 en H1), arrêt forcé de l'arbre de processus (H2 leur donnera un arrêt propre) ;
- ``journal`` : fichiers de journal (motifs glob), le plus récent est ouvert par le bouton « Log ».
- ``switch`` (apps X-Touch, 2026-12-10) : id du module qui leur prête la X-Touch (Switch, ex-super bridge) ; il est
  démarré avec la 1re d'entre elles et arrêté après la dernière. ``cache`` : module sans carte (Switch).
  ``actions_switch`` : actions de Switch montrées sur la carte de l'app (afficher l'app sur la X-Touch, resync).

Noms de 2026-12-10 (étape 4) : ids ``switch`` (ex ``superbridge``), ``xtouch-lv1`` (ex ``xtouch``), ``push-arena``
(ex ``pxr``) ; ``migrer`` reprend les réglages et profils enregistrés sous les anciens ids. Les verrous de Switch et
de Push – Arena gardent leur ancien nom : une ancienne version lancée à côté est vue comme déjà là (un seul maître
par X-Touch, une seule passerelle sur le Push 2).
"""
import copy
import glob
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from . import winproc

PROGRAMS = r"%LOCALAPPDATA%\Programs"
# Hub lancé depuis les sources : le code des apps est dans le même dépôt (apps\<app>)
APPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps")
SB_SOURCES = os.path.join(APPS, "switch")
XQ_SOURCES = os.path.join(APPS, "xtouch-qlcplus")

# Ordre = ordre de démarrage (Gain Recall avant XTouch-LV1 qui le lit) ; Switch après les apps X-Touch (arrêté avant
# elles par « Stop all » : il efface les écrans des X-Touch).
DEFAUTS = [
    {
        "id": "gainrecall",
        "nom": "X32 Gain Recall",
        "role": "X32 preamp gains and 48V on the LV1",
        "cmd": [PROGRAMS + r"\X32 Gain Recall\XM32_Gain_Recall_LV1.exe"],
        "cwd": PROGRAMS + r"\X32 Gain Recall",
        "exe": PROGRAMS + r"\X32 Gain Recall\XM32_Gain_Recall_LV1.exe",
        "detect": {"http": "http://127.0.0.1:8032/api/state", "server": "X32GainRecall"},
        # Pas de changement dans Gain Recall : le hub lit sa page d'état (déjà lue par XTouch-LV1) et la traduit
        "adaptateur": "gainrecall",
        "actions_hub": [["page", "Open Gain Recall's page"], ["float", "Show the float window"]],
        "arret": {"http_post": "http://127.0.0.1:8032/api/quit"},
        "journal": [r"%APPDATA%\X32 Gain Recall\x32_gain_recall.log"],
        "admin": True,
    },
    {
        "id": "reaper",
        "nom": "VSC – REAPER",
        "role": "REAPER for the LV1: virtual soundcheck, recording, playback (X-Touch transport)",
        "cmd": [PROGRAMS + r"\REAPER LV1\reaper.exe"],
        "cwd": PROGRAMS + r"\REAPER LV1",
        "exe": PROGRAMS + r"\REAPER LV1\reaper.exe",
        "detect": {"exe": True},
        # Comme sa croix ; jamais forcé : un projet non enregistré ferait perdre la session (REAPER pose sa question)
        "arret": {"fenetres": True, "delai": 30, "forcer": False},
        "journal": [],
        "admin": False,
    },
    {
        "id": "xtouch-lv1",
        "nom": "X-Touch – LV1",
        "role": "X-Touch + Extender as the LV1 control surface",
        "cmd": [PROGRAMS + r"\XTouch-LV1\XTouch-LV1.exe"],
        "cwd": PROGRAMS + r"\XTouch-LV1",
        "exe": PROGRAMS + r"\XTouch-LV1\XTouch-LV1.exe",
        "detect": {"mutex": "Local\\XTouchLV1_Bridge"},
        "arret": {"evenement": "Local\\superhub-xtouch-lv1-quit"},           # 0.9.2 et plus ; avant : arrêt forcé
        "journal": [PROGRAMS + r"\XTouch-LV1\xtouch_journal_*.txt"],
        "compagnon": {"nom": "eMotion LV1", "actif": True,
                      "exe": r"C:\Program Files (x86)\Waves\eMotion LV1\eMotion LV1.exe", "args": []},
        "switch": "switch",
        "actions_switch": [["lv1", "X-Touch: show the LV1 (SHIFT + DISPLAY)"], ["resync", "X-Touch: resync"]],
        "admin": True,
    },
    {
        "id": "xtouch-qlcplus",
        "nom": "X-Touch – QLC+",
        "role": "X-Touch + Extender as a QLC+ lighting console (executors, cue list)",
        "cmd": ["py", "-I", os.path.join(XQ_SOURCES, "xtouch_qlcplus.py")],
        "cwd": XQ_SOURCES,
        "exe": "",
        "ligne": "xtouch_qlcplus.py",
        "detect": {"mutex": "Local\\pavjs_xtouch_qlcplus"},
        "arret": {"evenement": "Local\\superhub-xtouch-qlcplus-quit"},
        "journal": [os.path.join(XQ_SOURCES, "journaux", "*.txt")],
        # Application ouverte au Start si elle ne tourne pas (jamais fermée par le hub) : QLC+ avec l'accès web (-w)
        "compagnon": {"nom": "QLC+", "actif": True, "exe": r"C:\QLC+5\qlcplus5.exe",
                      "args": ["-w", "-o", r"C:\superbridge\qlcplus\pavjs_SyncTest_portable.qxw"]},
        "switch": "switch",
        "actions_switch": [["lumiere", "X-Touch: show QLC+ (SHIFT + DISPLAY)"], ["resync", "X-Touch: resync"]],
        "admin": False,
    },
    {
        "id": "switch",
        "nom": "Switch",
        "role": "Lends the X-Touch to the X-Touch apps (SHIFT + DISPLAY); started and stopped with them",
        "cmd": ["py", "-I", os.path.join(SB_SOURCES, "switch.py")],
        "cwd": SB_SOURCES,
        "exe": "",
        "ligne": "switch.py",
        "detect": {"mutex": "Local\\pavjs_superbridge_coeur"},
        "arret": {"evenement": "Local\\superhub-switch-quit"},      # contrat « mode hub » (H2)
        "journal": [os.path.join(SB_SOURCES, "journaux", "*.txt")],
        "cache": True,
        "admin": False,
    },
    {
        "id": "push-arena",
        "nom": "Push – Arena",
        "role": "Push 2 triggers clips and effects in Resolume Arena",
        "cmd": [PROGRAMS + r"\push-arena\Push-Arena.exe"],
        "cwd": PROGRAMS + r"\push-arena",
        "exe": PROGRAMS + r"\push-arena\Push-Arena.exe",
        "detect": {"mutex": "Local\\push-xtouch-resolume"},          # ancien nom gardé (voir en tête)
        "arret": {"evenement": "Local\\push-arena-quit"},
        "journal": [r"%APPDATA%\push-arena\logs\push-arena.log"],
        # Arena sur CE PC seulement (aujourd'hui il tourne sur arena-pc) : désactivé par défaut
        "compagnon": {"nom": "Resolume Arena", "actif": False, "exe": r"C:\Program Files\Resolume Arena\Arena.exe",
                      "args": []},
        "admin": False,
    },
]

MODULES_INSTALLES = {
    # SuperHub installé (exe compilé, H4) : chaque module est dans <dossier de SuperHub>\modules\<dossier>
    "gainrecall": ("gain-recall", "XM32_Gain_Recall_LV1.exe", [], None),
    "xtouch-lv1": ("xtouch-lv1", "XTouch-LV1.exe",
               # relais du super bridge, Gain Recall et REAPER LV1 lancés par le hub
               ["--clic-lv1", "--attendre", "--sans-usb", "--sans-recherche", "--rtpmidi", "aucun",
                "--sans-gain-recall", "--sans-reaper-lv1"], "xtouch_journal_*.txt"),
    "xtouch-qlcplus": ("xtouch-qlcplus", "XTouch-QLCplus.exe", [], r"journaux\*.txt"),
    "switch": ("switch", "Switch.exe", [], r"journaux\*.txt"),
    "push-arena": ("push-arena", "Push-Arena.exe", [], None),
    "reaper": ("vsc-reaper", "reaper.exe", [], None),      # étape 5 : REAPER portable installé par SuperHub
}


def defauts_installes(racine):
    """Les définitions quand SuperHub est installé dans ``racine``. Étape 5 (2026-12-10) : VSC – REAPER dans
    modules\\vsc-reaper (à défaut, le REAPER LV1 de Total Control) ; ``absent`` = app pas installée (pas de carte)."""
    out = copy.deepcopy(DEFAUTS)
    for d in out:
        if d["id"] in MODULES_INSTALLES:
            dossier, exe, args, journal = MODULES_INSTALLES[d["id"]]
            cwd = os.path.join(racine, "modules", dossier)
            if d["id"] != "reaper" or os.path.exists(os.path.join(cwd, exe)):
                d.update(cmd=[os.path.join(cwd, exe)] + args, cwd=cwd, exe=os.path.join(cwd, exe), ligne="")
                if journal:
                    d["journal"] = [os.path.join(cwd, journal)]
        d["absent"] = not os.path.exists(os.path.expandvars(d["exe"]))
    return out


def installes(defs):
    """Sans les apps absentes du disque (SuperHub installé avec une partie des apps)."""
    return [d for d in defs if not d.get("absent")]


if getattr(sys, "frozen", False):
    DEFAUTS = defauts_installes(os.path.dirname(sys.executable))

def dossier_push_arena():
    """Réglages de Push – Arena : %APPDATA%\\push-arena. Étape 4 (2026-12-10) : config.yaml et mapping.yaml de
    l'ancien dossier (%APPDATA%\\push-xtouch-resolume) y sont COPIÉS s'ils manquent (l'ancien ne bouge pas)."""
    base = os.environ.get("APPDATA", "")
    neuf, ancien = os.path.join(base, "push-arena"), os.path.join(base, "push-xtouch-resolume")
    for f in ("config.yaml", "mapping.yaml", "recent_hosts.json"):
        if not os.path.exists(os.path.join(neuf, f)) and os.path.exists(os.path.join(ancien, f)):
            try:
                os.makedirs(neuf, exist_ok=True)
                shutil.copy2(os.path.join(ancien, f), os.path.join(neuf, f))
            except OSError:
                pass
    return neuf


def config_push_arena():
    return os.path.join(dossier_push_arena(), "config.yaml")


# Étape 4 (2026-12-10) : anciens ids -> nouveaux, et dossiers / exes des modules installés renommés
ANCIENS_IDS = {"superbridge": "switch", "xtouch": "xtouch-lv1", "pxr": "push-arena"}
ANCIENS_CHEMINS = ((r"\modules\superbridge\SuperBridge.exe", r"\modules\switch\Switch.exe"),
                   (r"\modules\superbridge", r"\modules\switch"),
                   (r"\modules\pxr\PushXTouchResolume.exe", r"\modules\push-arena\Push-Arena.exe"),
                   (r"\modules\pxr", r"\modules\push-arena"))


def _chemins(v):
    if isinstance(v, str):
        for a, n in ANCIENS_CHEMINS:
            if v.lower().endswith(a.lower()) or (a.lower() + "\\") in v.lower():
                i = v.lower().index(a.lower())
                return v[:i] + n + v[i + len(a):]
        return v
    if isinstance(v, list):
        return [_chemins(e) for e in v]
    if isinstance(v, dict):
        return {k: _chemins(e) for k, e in v.items()}
    return v


def migrer_ids(d):
    """Dictionnaire indexé par id de module : clés des anciens ids renommées (le nouvel id gagne s'il est déjà là),
    chemins des anciens dossiers de modules installés remplacés. Renvoie True si quelque chose a changé."""
    change = False
    for ancien, neuf in ANCIENS_IDS.items():
        if ancien in d:
            v = d.pop(ancien)
            d.setdefault(neuf, _chemins(v))
            change = True
    return change


def migrer(reglages):
    """superhub.json d'avant l'étape 4 : modules, et dans chaque profil actifs / modules / réglages des apps.
    Renvoie True si quelque chose a changé (à enregistrer)."""
    change = migrer_ids(reglages.setdefault("modules", {}))
    for p in (reglages.get("profils") or {}).values():
        if isinstance(p, dict):
            change = migrer_ids(p) | change
            for cle in ("actifs", "modules"):
                if isinstance(p.get(cle), dict):
                    change = migrer_ids(p[cle]) | change
    return change

# États (affichés par la fenêtre ; textes d'écran en anglais, choix de Joseph)
ARRETE, DEMARRAGE, MARCHE, EXTERNE, ARRET, PLANTE, ERREUR = (
    "stopped", "starting", "running", "external", "stopping", "crashed", "error")
TEXTES = {ARRETE: "Stopped", DEMARRAGE: "Starting…", MARCHE: "Running", EXTERNE: "Running (started outside SuperHub)",
          ARRET: "Stopping…", PLANTE: "Stopped unexpectedly", ERREUR: "Could not start"}

DELAI_DEMARRAGE = 20.0     # s : au-delà, un module lancé mais pas encore détecté est compté « en marche » s'il vit
DELAI_ARRET_PROPRE = 6.0   # s : attente après l'arrêt propre avant l'arrêt forcé


def _x(v):
    if isinstance(v, str):
        return os.path.expandvars(v)
    if isinstance(v, list):
        return [_x(e) for e in v]
    if isinstance(v, dict):
        return {k: _x(e) for k, e in v.items()}
    return v


def definitions(reglages=None):
    """Les modules : défauts + remplacements de superhub.json (« modules » : {id: {champ: valeur}})."""
    over = (reglages or {}).get("modules", {})
    out = []
    for d in DEFAUTS:
        m = copy.deepcopy(d)
        m.update(over.get(d["id"], {}))
        m.setdefault("actif", True)
        out.append(_x(m))
    return out


def definitions_demo(python, racine):
    """Mode --demo : les 4 modules remplacés par des faux (superhub.factice), pour essayer la fenêtre sans matériel.
    Push – Arena et Gain Recall ont un arrêt propre (événement), les deux autres sont arrêtés de force, comme les vrais."""
    out = []
    for d in definitions():
        verrou = "Local\\SuperHubDemo_" + d["id"]
        m = dict(d, exe="", ligne="", journal=[], admin=False, cwd=racine, detect={"mutex": verrou}, arret={},
                 compagnon={}, actions_hub=[], adaptateur=None)      # démo : jamais les vraies applications
        m["cmd"] = [python, "-m", "superhub.factice", verrou]
        if d["id"] in ("push-arena", "gainrecall"):
            m["cmd"].append(verrou + "_quit")
            m["arret"] = {"evenement": verrou + "_quit"}
        out.append(m)
    return out


def detecte(m, timeout=0.5):
    """Le module tourne-t-il (lancé par le hub ou non) ?"""
    det = m.get("detect") or {}
    if det.get("exe"):
        return bool(winproc.pids_de(m.get("exe")))
    if "mutex" in det:
        return winproc.mutex_existe(det["mutex"])
    if "http" in det:
        t, vu = m.get("_http", (0.0, False))
        if time.monotonic() - t < 1.0:                     # au plus une lecture par seconde (page d'état lourde)
            return vu
        vu, etat = False, None
        try:
            with urllib.request.urlopen(det["http"], timeout=timeout) as r:
                vu = r.headers.get("Server", "").startswith(det.get("server", ""))
                if vu and m.get("adaptateur"):
                    etat = json.loads(r.read().decode("utf-8"))
        except Exception:                                  # noqa: BLE001 — injoignable = ne tourne pas
            vu = False
        m["_http"] = (time.monotonic(), vu)
        if etat is not None:
            m["_etat"] = (time.monotonic(), etat)
        return vu
    return False


def etat_gainrecall(s):
    """Page d'état de Gain Recall (/api/state, 3.1 et 3.2) -> (niveau, texte, détails) du contrat « mode hub ».
    Vert : toutes les consoles X32 connectées ; orange sinon (console attendue, mode démo)."""
    consoles = s.get("consoles") or [{"name": (s.get("info") or {}).get("name"), "ip": s.get("ip"),
                                      "connected": s.get("connected"), "trying": s.get("trying")}]
    details, n = [], 0
    for i, c in enumerate(consoles):
        nom = c.get("name") or ("X32" if len(consoles) == 1 else "X32 #%d" % (i + 1))
        if c.get("connected"):
            n += 1
            details.append((nom, "connected (%s)" % c.get("ip")))
        else:
            details.append((nom, "%s %s" % ("trying" if c.get("trying") else "not connected", c.get("ip") or "")))
    lv1 = s.get("lv1") or {}
    if lv1:
        ch = lv1.get("session_channels") or 0
        details.append(("LV1 patch", ("%d channels%s" % (ch, " (live session)" if lv1.get("live") else ""))
                        if ch else "not read"))
    if s.get("demo"):
        details.append(("Mode", "demo (no console)"))
    if s.get("error"):
        details.append(("Error", s["error"]))
    tous = n == len(consoles) and not s.get("demo")
    texte = ("X32 connected" if len(consoles) == 1 else "%d/%d consoles connected" % (n, len(consoles))) if n \
        else "Waiting for the X32"
    return ("vert" if tous else "orange"), texte, details


ADAPTATEURS = {"gainrecall": etat_gainrecall}


def action_hub(d, nom, log=print):
    """Actions faites par le hub pour un module sans contrat (Gain Recall : sa page, son float par /api/show)."""
    base = (d.get("detect") or {}).get("http", "").split("/api/")[0]
    if nom == "page" and base:
        winproc.ouvrir(base + "/")
    elif nom == "float" and base:
        try:
            req = urllib.request.Request(base + "/api/show", data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=2):
                pass
        except Exception as e:                             # noqa: BLE001
            log("%s : « %s » refusé (%s)." % (d.get("nom"), nom, e))


def journal_recent(m):
    fichiers = [f for motif in m.get("journal", []) for f in glob.glob(motif)]
    return max(fichiers, key=os.path.getmtime) if fichiers else None


class Module:
    def __init__(self, d, dossier_sorties, log, recepteur=None):
        self.d = d
        self.recepteur = recepteur  # états envoyés par le module (contrat « mode hub »), ou None
        self.id = d["id"]
        self.proc = None            # processus lancé par le hub
        self.etat = ARRETE
        self.detail = ""
        self.t_lance = 0.0
        self.arret_demande = False
        self.dossier_sorties = dossier_sorties
        self.log = log
        self.verrou = threading.Lock()

    @property
    def actif(self):
        return self.d.get("actif", True)

    # -- surveillance ------------------------------------------------------------------------------------------
    def rafraichir(self):
        """Recalcule l'état (appelé toutes les ~0,5 s, hors du fil de l'interface)."""
        self._rafraichir_etat()
        self._adapter()

    def _adapter(self):
        """Module sans contrat mais avec une page d'état (Gain Recall) : le hub la traduit en état du contrat."""
        nom = self.d.get("adaptateur")
        if not nom or self.recepteur is None or not self.en_marche():
            return
        t, etat = self.d.get("_etat", (0.0, None))
        if etat is None or time.monotonic() - t > 3.0:
            return
        try:
            niveau, texte, details = ADAPTATEURS[nom](etat)
        except Exception as e:                             # noqa: BLE001 — page d'état d'une autre version
            niveau, texte, details = "orange", "status not understood (%s)" % type(e).__name__, []
        self.recepteur.poser(self.id, {"v": 1, "id": self.id, "niveau": niveau, "texte": texte,
                                       "details": [[l, v] for l, v in details]})

    def _rafraichir_etat(self):
        with self.verrou:
            vu = detecte(self.d)
            vivant = self.proc is not None and self.proc.poll() is None
            if self.etat == ARRET:
                return
            if self.proc is not None and not vivant:
                code = self.proc.returncode
                self.proc = None
                if self.arret_demande:
                    self.etat, self.detail = ARRETE, ""
                elif vu:                                   # le lanceur a passé la main (exe onefile…) : il tourne
                    self.etat, self.detail = MARCHE, ""
                else:
                    self.etat, self.detail = PLANTE, "exit code %s" % code
                    self.log("%s : arrêté tout seul (code %s)." % (self.d["nom"], code))
                return
            if vivant:
                if vu or time.monotonic() - self.t_lance > DELAI_DEMARRAGE:
                    self.etat = MARCHE
                else:
                    self.etat = DEMARRAGE
                return
            if vu:
                if self.etat not in (MARCHE,):
                    self.etat = EXTERNE
                return
            if self.etat in (MARCHE, EXTERNE, DEMARRAGE):
                self.etat, self.detail = ARRETE, ""

    def en_marche(self):
        return self.etat in (DEMARRAGE, MARCHE, EXTERNE)

    def rapport(self):
        """Dernier état envoyé par le module lui-même (frais, et seulement s'il tourne), ou None."""
        if self.recepteur is None or not self.en_marche():
            return None
        return self.recepteur.dernier(self.id)

    def environnement(self):
        env = winproc.env_propre()
        if self.recepteur is not None:
            env["SUPERHUB_ETAT"] = self.recepteur.adresse
            env["SUPERHUB_ID"] = self.id
        return env

    # -- démarrage / arrêt ---------------------------------------------------------------------------------------
    def ouvrir_compagnon(self):
        """Ouvre l'application qui va avec le module (QLC+, LV1…) si elle ne tourne pas. Jamais fermée par le hub.
        Renvoie True si elle a été lancée."""
        c = self.d.get("compagnon") or {}
        exe = c.get("exe")
        if not (c.get("actif") and exe):
            return False
        if winproc.pids_nom(exe):
            return False                                   # déjà ouverte : on n'y touche pas
        if not os.path.exists(exe):
            self.log("%s : %s introuvable (%s)." % (self.d["nom"], c.get("nom", exe), exe))
            return False
        cmd = [exe] + list(c.get("args") or [])
        try:                                               # détachée (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
            with winproc.sans_dll_hub():                   # sinon elle garde les DLL du hub (installeur bloqué)
                subprocess.Popen(cmd, cwd=os.path.dirname(exe), close_fds=True, env=winproc.env_propre(),
                                 creationflags=(0x00000008 | 0x00000200) if winproc.WIN else 0)
        except OSError as e:
            self.log("%s : %s pas lancé (%s)." % (self.d["nom"], c.get("nom", exe), e))
            return False
        self.log("%s : %s ouvert (%s)." % (self.d["nom"], c.get("nom", exe), subprocess.list2cmdline(cmd)))
        return True

    def demarrer(self):
        if not self.en_marche():
            self.ouvrir_compagnon()
        with self.verrou:
            if self.en_marche() or self.etat == ARRET or detecte(self.d):
                return False
            sortie = os.path.join(self.dossier_sorties, "%s_sortie.txt" % self.id)
            try:
                os.makedirs(self.dossier_sorties, exist_ok=True)
                f = open(sortie, "w", encoding="utf-8", errors="replace")
                with winproc.sans_dll_hub():
                    self.proc = subprocess.Popen(self.d["cmd"], cwd=self.d.get("cwd") or None, stdout=f,
                                                 env=self.environnement(),
                                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                                 creationflags=winproc.CREATE_NO_WINDOW if winproc.WIN else 0)
                f.close()
            except OSError as e:
                self.proc = None
                self.etat = ERREUR
                self.detail = ("needs administrator rights" if getattr(e, "winerror", None) == 740
                               else (e.strerror or str(e)))
                self.log("%s : lancement impossible (%s) : %s" % (self.d["nom"], e, self.d["cmd"]))
                return False
            self.t_lance = time.monotonic()
            self.arret_demande = False
            self.etat, self.detail = DEMARRAGE, ""
            self.log("%s : lancé (pid %d) : %s" % (self.d["nom"], self.proc.pid, subprocess.list2cmdline(self.d["cmd"])))
            return True

    def attendre_demarrage(self, delai):
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            self.rafraichir()
            if self.etat in (MARCHE, EXTERNE, PLANTE, ERREUR, ARRETE):
                return self.etat
            time.sleep(0.2)
        return self.etat

    def _tourne(self):
        return detecte(self.d) or (self.proc is not None and self.proc.poll() is None)

    def arreter(self):
        """Arrêt propre si le module en a un, puis arrêt forcé de ce qui reste. Bloquant (quelques secondes)."""
        with self.verrou:
            if not (self._tourne() or self.d.get("exe") and winproc.pids_de(self.d["exe"])):
                self.etat = ARRETE
                return
            self.etat, self.arret_demande = ARRET, True
        nom, arret = self.d["nom"], self.d.get("arret") or {}
        propre = False
        if "http_post" in arret:
            try:
                req = urllib.request.Request(arret["http_post"], data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=2):
                    propre = True
            except Exception as e:                         # noqa: BLE001
                self.log("%s : arrêt propre refusé (%s)." % (nom, e))
        elif "evenement" in arret:
            propre = winproc.signaler(arret["evenement"])
        elif arret.get("fenetres"):
            pids = set(winproc.pids_de(self.d.get("exe")))
            if self.proc is not None and self.proc.poll() is None:
                pids.add(self.proc.pid)
            propre = winproc.fermer_fenetres(pids) > 0
        if propre:
            self.log("%s : arrêt propre demandé." % nom)
            fin = time.monotonic() + arret.get("delai", DELAI_ARRET_PROPRE)
            while time.monotonic() < fin and self._tourne():
                time.sleep(0.2)
        if not arret.get("forcer", True) and self._tourne():
            with self.verrou:
                self.etat = MARCHE if self.proc is not None else EXTERNE
                self.detail = "did not close — check for a question in its window"
                # arret_demande reste vrai : s'il se ferme ensuite (question répondue), c'est un arrêt, pas un plantage
            self.log("%s : toujours ouvert (pas d'arrêt forcé : question en attente dans sa fenêtre ?)." % nom)
            return
        if self._tourne() or (self.d.get("exe") and winproc.pids_de(self.d["exe"])):
            pids = set(winproc.pids_de(self.d.get("exe")))
            if not pids and self.proc is None and self.d.get("ligne"):
                pids = set(winproc.pids_ligne(self.d["ligne"]))
            if self.proc is not None and self.proc.poll() is None:
                pids.add(self.proc.pid)
            for pid in pids:
                winproc.tuer_arbre(pid)
            self.log("%s : arrêt forcé (pid %s)." % (nom, ", ".join(map(str, sorted(pids))) or "aucun"))
            fin = time.monotonic() + 3
            while time.monotonic() < fin and self._tourne():
                time.sleep(0.2)
        with self.verrou:
            if self.proc is not None:
                try:
                    self.proc.wait(1)
                except subprocess.TimeoutExpired:
                    pass
                self.proc = None
            reste = detecte(self.d)
            if self.recepteur is not None:
                self.recepteur.oublier(self.id)
            if reste:
                self.etat, self.detail, self.arret_demande = EXTERNE, "could not be stopped", False
            else:
                self.etat, self.detail = ARRETE, ""
            self.log("%s : %s." % (nom, "toujours en marche après l'arrêt" if reste else "arrêté"))


class Gestionnaire:
    """Les modules, dans l'ordre de démarrage ; les actions longues tournent dans des fils à part."""

    def __init__(self, defs, dossier_sorties, log, recepteur=None):
        self.modules = [Module(d, dossier_sorties, log, recepteur) for d in defs]
        self.par_id = {m.id: m for m in self.modules}
        self.log = log
        self._fil = None

    def rafraichir(self):
        for m in self.modules:
            m.rafraichir()

    def occupe(self):
        return self._fil is not None and self._fil.is_alive()

    def _lancer_fil(self, cible, nom):
        if self.occupe():
            return False
        self._fil = threading.Thread(target=cible, daemon=True, name=nom)
        self._fil.start()
        return True

    # -- Switch : prête la X-Touch aux apps X-Touch, démarré avec la 1re, arrêté après la dernière ---------------
    def switch_de(self, m):
        return self.par_id.get(m.d.get("switch") or "")

    def _avec_switch(self, m):
        """Démarre ``m`` ; d'abord son Switch s'il ne tourne pas (fil des actions)."""
        sw = self.switch_de(m)
        if sw is not None and not sw.en_marche():
            sw.demarrer()
        return m.demarrer()

    def _switch_seul(self, sw):
        """Arrête Switch quand plus aucune app X-Touch ne tourne (fil des actions)."""
        if sw is not None and sw.en_marche() and not any(
                x.d.get("switch") == sw.id and x.en_marche() for x in self.modules):
            self.log("%s : plus d'app X-Touch, arrêt." % sw.d["nom"])
            sw.arreter()

    def demarrer(self, mid):
        return self._lancer_fil(lambda: self._avec_switch(self.par_id[mid]), "demarrer-" + mid)

    def arreter(self, mid):
        m = self.par_id[mid]

        def suite():
            m.arreter()
            self._switch_seul(self.switch_de(m))
        return self._lancer_fil(suite, "arreter-" + mid)

    def redemarrer(self, mid):
        m = self.par_id[mid]

        def suite():
            m.arreter()
            self._avec_switch(m)
        return self._lancer_fil(suite, "redemarrer-" + mid)

    def redemarrer_plusieurs(self, ids):
        """Redémarre ceux de ces modules qui tournent (après un profil), dans l'ordre de démarrage."""
        def suite():
            for m in self.modules:
                if m.id in ids and m.en_marche():
                    m.arreter()
                    self._avec_switch(m)
                    m.attendre_demarrage(15.0)
        return self._lancer_fil(suite, "redemarrer-profil")

    def demarrer_tous(self, delai=15.0):
        def suite():
            self.log("Démarrage des modules actifs.")
            for m in self.modules:
                if m.actif and not m.d.get("cache") and self._avec_switch(m):
                    m.attendre_demarrage(delai)
        return self._lancer_fil(suite, "demarrer-tous")

    def arreter_tous(self, seulement_actifs=False):
        def suite():
            self.log("Arrêt des modules.")
            for m in reversed(self.modules):
                if not seulement_actifs or m.actif:
                    m.arreter()
            for m in self.modules:                         # Switch d'une app restée en marche (désactivée)
                if m.d.get("cache"):
                    self._switch_seul(m)
        return self._lancer_fil(suite, "arreter-tous")

    def etat_global(self):
        """'vert' : tous les modules actifs tournent ; 'orange' : certains ; 'rouge' : un plantage ; 'gris' : aucun."""
        actifs = [m for m in self.modules if m.actif and not m.d.get("cache")]
        niveaux = [(m.rapport() or {}).get("niveau") for m in actifs]
        if any(m.etat in (PLANTE, ERREUR) for m in actifs) or "rouge" in niveaux:
            return "rouge"
        if any(m.d.get("cache") and m.etat in (PLANTE, ERREUR) for m in self.modules):
            return "rouge"                                 # Switch planté : X-Touch perdue
        n = sum(m.en_marche() for m in actifs)
        if actifs and n == len(actifs):
            return "orange" if "orange" in niveaux else "vert"
        return "orange" if n else "gris"
