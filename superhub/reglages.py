"""Fenêtre « Settings » d'un module (PySide6) : onglet du module (s'il en a un) + onglet « Program » pour tous.

- Onglet du module : le hub lit et écrit les réglages du module avec le code du module lui-même quand il est sans
  dépendance (super bridge : ``sb/config.py``, ``sb/cartes.py`` chargés depuis son dossier) → mêmes valeurs par
  défaut, mêmes contrôles que sa propre fenêtre.
- Onglet « Program » : exe, arguments, dossier de lancement → remplacements dans ``superhub.json``.
- Apps X-Touch (X-Touch – LV1, X-Touch – QLC+) : onglet « X-Touch » en plus, le même pour les deux = réglages de Switch
  (switch.json, repris de superbridge.json : surfaces, réseau / USB, côté de l'Extender…) ; Switch redémarré s'ils changent et qu'il tourne.
Textes d'écran en anglais (choix de Joseph), code en français.
"""
import copy
import os
import runpy
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from . import modules as M, winproc


# ── onglet « Program » (tous les modules) ─────────────────────────────────────────────────────────────────────────
class PageProgramme(QWidget):
    titre = "Program"

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        f = QFormLayout(self)
        cmd = mod.d.get("cmd") or [""]
        self.exe = QLineEdit(cmd[0])
        parcourir = QPushButton("Browse…")
        parcourir.clicked.connect(self._parcourir)
        ligne = QHBoxLayout()
        ligne.addWidget(self.exe, 1)
        ligne.addWidget(parcourir)
        f.addRow("Program", ligne)
        self.args = QLineEdit(subprocess.list2cmdline(cmd[1:]))
        f.addRow("Arguments", self.args)
        self.cwd = QLineEdit(mod.d.get("cwd") or "")
        f.addRow("Start in", self.cwd)
        defaut = QPushButton("Back to default")
        defaut.clicked.connect(self._defaut)
        f.addRow("", defaut)
        note = QLabel("Used the next time SuperHub starts this module.")
        note.setObjectName("role")
        f.addRow("", note)
        # application compagnon (QLC+, LV1, Arena) : ouverte au Start si elle ne tourne pas, jamais fermée par le hub
        self.comp = None
        c = mod.d.get("compagnon") or {}
        if c.get("exe") or [x for x in M.DEFAUTS if x["id"] == mod.id and x.get("compagnon")]:
            nom = c.get("nom") or "the app"
            self.comp = QCheckBox("When starting, also open %s if it isn't running (never closed by SuperHub)" % nom)
            self.comp.setChecked(bool(c.get("actif")))
            f.addRow("Companion", self.comp)
            self.comp_exe = QLineEdit(c.get("exe") or "")
            f.addRow("%s program" % nom, self.comp_exe)
            self.comp_args = QLineEdit(subprocess.list2cmdline(c.get("args") or []))
            f.addRow("%s arguments" % nom, self.comp_args)
            self.comp_nom = nom

    def _parcourir(self):
        chemin, _ = QFileDialog.getOpenFileName(self, "Program", os.path.dirname(self.exe.text()),
                                                "Programs (*.exe *.cmd *.bat);;All files (*)")
        if chemin:
            self.exe.setText(os.path.normpath(chemin))

    def _defaut(self):
        d = [x for x in M.definitions() if x["id"] == self.mod.id][0]
        self.exe.setText(d["cmd"][0])
        self.args.setText(subprocess.list2cmdline(d["cmd"][1:]))
        self.cwd.setText(d.get("cwd") or "")
        if self.comp is not None:
            c = d.get("compagnon") or {}
            self.comp.setChecked(bool(c.get("actif")))
            self.comp_exe.setText(c.get("exe") or "")
            self.comp_args.setText(subprocess.list2cmdline(c.get("args") or []))

    def valider(self):
        return [] if self.exe.text().strip() else ["Program: empty"]

    def appliquer(self, reglages):
        """Écrit les remplacements dans superhub.json (seulement ce qui diffère du défaut) et dans le module."""
        cmd = [self.exe.text().strip()] + winproc.decouper_ligne(self.args.text())
        cwd = self.cwd.text().strip()
        defaut = [x for x in M.DEFAUTS if x["id"] == self.mod.id][0]
        over = reglages.setdefault("modules", {}).setdefault(self.mod.id, {})
        for cle in ("cmd", "cwd", "exe"):
            over.pop(cle, None)
        if cmd != M._x(defaut["cmd"]):
            over["cmd"] = cmd
            if defaut.get("exe") and cmd[0].lower().endswith(".exe"):
                over["exe"] = cmd[0]                       # pour retrouver ses processus lancés hors du hub
        if cwd != M._x(defaut.get("cwd") or ""):
            over["cwd"] = cwd
        self.mod.d["cmd"], self.mod.d["cwd"] = cmd, cwd
        over.pop("compagnon", None)
        if self.comp is not None:
            comp = {"nom": self.comp_nom, "actif": self.comp.isChecked(), "exe": self.comp_exe.text().strip(),
                    "args": winproc.decouper_ligne(self.comp_args.text())}
            if comp != M._x(defaut.get("compagnon") or {}):
                over["compagnon"] = comp
            self.mod.d["compagnon"] = comp
        if "exe" in over:
            self.mod.d["exe"] = over["exe"]
        elif defaut.get("exe"):
            self.mod.d["exe"] = M._x(defaut["exe"])


# ── onglet « X-Touch » des apps X-Touch : réglages de Switch (switch.json) ───────────────────────────────────────
class PageSuperBridge(QWidget):
    titre = "X-Touch"
    AUTO_TXT = "Automatic (Windows route)"

    def __init__(self, mod):
        super().__init__()
        self.mod, self.change = mod, False                 # mod : Switch (module sans carte)
        dossier = mod.d.get("cwd") or M.SB_SOURCES
        self.chemin = self._fichier(mod.d.get("cmd") or [], dossier)
        v = QVBoxLayout(self)
        try:
            self.C = runpy.run_path(os.path.join(dossier, "sb", "config.py"))
            self.K = runpy.run_path(os.path.join(dossier, "sb", "cartes.py"))
            self.cfg = self.C["charger"](self.chemin)
        except (OSError, ValueError, KeyError) as e:
            self.cfg = None
            v.addWidget(QLabel("X-Touch settings can't be read:\n%s" % e))
            return
        self.cartes = self.K["lister"]()
        self.ch = {}
        self.liaisons = {}                                 # super bridge 0.4.0 et plus : réseau ou USB par surface
        usb = "liaison" in (self.C["DEFAUT"]["xtouch"]["devices"] or [{}])[0]

        g = QGroupBox("X-Touch (Mackie Control, RTP-MIDI over Ethernet%s)" % (" or USB on this PC" if usb else ""))
        gl = QGridLayout(g)
        cols = ("On", "Device") + (("Connection",) if usb else ()) + ("IP address", "Port", "Route")
        for col, t in enumerate(cols):
            lab = QLabel(t)
            lab.setObjectName("role")
            gl.addWidget(lab, 0, col)
        c = 3 if usb else 2                                # colonne de l'adresse IP
        for i, d in enumerate(self.cfg["xtouch"]["devices"]):
            on = QCheckBox()
            on.setChecked(bool(d["actif"]))
            ip = QLineEdit(str(d["ip"]))
            ip.textChanged.connect(self._routes)
            port = QSpinBox()
            port.setRange(1, 65535)
            try:
                port.setValue(int(d["port"]))
            except (TypeError, ValueError):
                port.setValue(5004)
            route = QLabel()
            route.setObjectName("role")
            gl.addWidget(on, i + 1, 0)
            gl.addWidget(QLabel("X-Touch" if d["kind"] == "main" else "X-Touch Extender"), i + 1, 1)
            if usb:
                li = QComboBox()
                li.addItem("Network", "reseau")
                li.addItem("USB", "usb")
                li.setCurrentIndex(1 if d.get("liaison") == "usb" else 0)
                li.currentIndexChanged.connect(self._routes)
                gl.addWidget(li, i + 1, 2)
                self.liaisons[i] = li
            gl.addWidget(ip, i + 1, c)
            gl.addWidget(port, i + 1, c + 1)
            gl.addWidget(route, i + 1, c + 2)
            self.ch["dev%d" % i] = (on, ip, port, route)
        r = len(self.cfg["xtouch"]["devices"]) + 1
        gl.addWidget(QLabel("Network card"), r, 1)
        self.carte = QComboBox()
        self.carte.addItem(self.AUTO_TXT, self.K["AUTO"])
        for c in self.cartes:
            self.carte.addItem("%s — %s" % (c["alias"], c["ip"]), c["alias"])
        actuelle = self.cfg["xtouch"]["carte"]
        i = self.carte.findData(actuelle)
        if i < 0 and actuelle not in (self.K["AUTO"], ""):
            self.carte.addItem("%s — (absent)" % actuelle, actuelle)
            i = self.carte.count() - 1
        self.carte.setCurrentIndex(max(i, 0))
        self.carte.currentIndexChanged.connect(self._routes)
        gl.addWidget(self.carte, r, 2, 1, len(cols) - 2)
        self.ext_gauche = QCheckBox("Extender on the left")
        self.ext_gauche.setChecked(bool(self.cfg["xtouch"]["ext_a_gauche"]))
        gl.addWidget(self.ext_gauche, r + 1, 2, 1, len(cols) - 2)
        gl.addWidget(QLabel("Start in"), r + 2, 1)
        self.depart = QComboBox()
        self.depart.addItem("Lights", "lumiere")
        self.depart.addItem("LV1", "lv1")
        self.depart.setCurrentIndex(1 if self.cfg["mode_depart"] == "lv1" else 0)
        gl.addWidget(self.depart, r + 2, 2)
        v.addWidget(g)

        g2 = QGroupBox("X-Touch apps (relay: PC and port where each app waits for the X-Touch)")
        f2 = QGridLayout(g2)
        for row, (cle, texte) in enumerate((("lv1", "X-Touch – LV1 (PC of the LV1)"),
                                            ("lumiere", "X-Touch – QLC+"))):
            ip = QLineEdit(str(self.cfg[cle]["ip"]))
            port = QSpinBox()
            port.setRange(1, 65535)
            port.setValue(int(self.cfg[cle]["port"]))
            f2.addWidget(QLabel(texte), row, 0)
            f2.addWidget(ip, row, 1)
            f2.addWidget(port, row, 2)
            self.ch[cle] = (ip, port)
        v.addWidget(g2)

        fd = self.cfg.get("fenetre_devant")                # super bridge 0.3.5 et plus
        self.fd = None
        if isinstance(fd, dict):
            g4 = QGroupBox("On SHIFT + DISPLAY (mode switch)")
            f4 = QGridLayout(g4)
            self.fd = QCheckBox("Bring the window of the mode to the front")
            self.fd.setChecked(bool(fd.get("actif")))
            f4.addWidget(self.fd, 0, 0, 1, 2)
            self.fd_exe = {}
            for row, (cle, texte) in enumerate((("lv1", "LV1 mode: program"), ("lumiere", "Lights mode: program")), 1):
                f4.addWidget(QLabel(texte), row, 0)
                e = QLineEdit(str(fd.get(cle) or ""))
                e.setPlaceholderText("e.g. eMotion LV1.exe" if cle == "lv1" else "e.g. qlcplus5.exe")
                f4.addWidget(e, row, 1)
                self.fd_exe[cle] = e
            v.addWidget(g4)

        g3 = QGroupBox("Only one core on the network")
        f3 = QVBoxLayout(g3)
        f3.addWidget(QLabel("Other PCs to warn (IPs, comma separated, e.g. over Tailscale)"))
        self.pairs = QLineEdit(", ".join(self.cfg["verrou"]["pairs"]))
        f3.addWidget(self.pairs)
        v.addWidget(g3)
        fichier = QLabel("File: %s" % self.chemin)
        fichier.setObjectName("role")
        v.addWidget(fichier)
        v.addStretch(1)
        self._routes()

    @staticmethod
    def _fichier(cmd, dossier):
        if "--config" in cmd and cmd.index("--config") + 1 < len(cmd):
            return cmd[cmd.index("--config") + 1]
        return os.path.join(dossier, "switch.json")

    def _routes(self):
        bind = self.K["ip_de"](self.carte.currentData(), self.cartes)
        for cle, (_on, ip, port, route) in ((k, w) for k, w in self.ch.items() if k.startswith("dev")):
            i = int(cle[3:])
            usb = i in self.liaisons and self.liaisons[i].currentData() == "usb"
            ip.setEnabled(not usb)
            port.setEnabled(not usb)
            if usb:
                nom = self.cfg["xtouch"]["devices"][i].get("usb_port", "")
                route.setText(("USB port « %s »" % nom) if nom else "USB port found automatically")
            elif bind is None:
                route.setText("card absent")
            elif bind:
                route.setText("from %s" % bind)
            else:
                via = self.K["route_vers"](ip.text().strip()) if ip.text().strip() else None
                route.setText(("via %s" % via) if via else "no route")

    def lire(self):
        cfg = copy.deepcopy(self.cfg)
        for i, d in enumerate(cfg["xtouch"]["devices"]):
            on, ip, port, _ = self.ch["dev%d" % i]
            d["actif"], d["ip"], d["port"] = on.isChecked(), ip.text().strip(), port.value()
            if i in self.liaisons:
                d["liaison"] = self.liaisons[i].currentData()
                d.setdefault("usb_port", "")
        cfg["xtouch"]["carte"] = self.carte.currentData()
        cfg["xtouch"]["ext_a_gauche"] = self.ext_gauche.isChecked()
        cfg["mode_depart"] = self.depart.currentData()
        for cle in ("lv1", "lumiere"):
            ip, port = self.ch[cle]
            cfg[cle]["ip"], cfg[cle]["port"] = ip.text().strip(), port.value()
        cfg["verrou"]["pairs"] = [p.strip() for p in self.pairs.text().split(",") if p.strip()]
        if self.fd is not None:
            cfg["fenetre_devant"] = {"actif": self.fd.isChecked(),
                                     **{k: e.text().strip() for k, e in self.fd_exe.items()}}
        return cfg

    def valider(self):
        return ["settings can't be read"] if self.cfg is None else self.C["verifier"](self.lire())

    def appliquer(self, _reglages):
        if self.cfg is not None:
            cfg = self.lire()
            if cfg != self.cfg:
                self.C["enregistrer"](self.chemin, cfg)
                self.cfg, self.change = cfg, True


# ── page de X-Touch – QLC+ (xtouch_qlcplus.json) ───────────────────────────────────────────────────────────────────
class PageQlc(QWidget):
    titre = "QLC+"

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        dossier = mod.d.get("cwd") or M.XQ_SOURCES
        cmd = mod.d.get("cmd") or []
        self.chemin = cmd[cmd.index("--config") + 1] if "--config" in cmd and cmd.index("--config") + 1 < len(cmd) \
            else os.path.join(dossier, "xtouch_qlcplus.json")
        v = QVBoxLayout(self)
        try:
            self.C = runpy.run_path(os.path.join(dossier, "xq", "config.py"))
            ancien = os.path.join(os.path.dirname(dossier), "superbridge", "superbridge.json")
            if not os.path.exists(ancien):                 # étape 4 : switch.json, copie de superbridge.json
                ancien = os.path.join(os.path.dirname(dossier), "switch", "switch.json")
            self.cfg = self.C["charger"](self.chemin, ancien)
        except (OSError, ValueError, KeyError) as e:
            self.cfg = None
            v.addWidget(QLabel("X-Touch – QLC+ settings can't be read:\n%s" % e))
            return
        g = QGroupBox("QLC+ web access (QLC+ started with -w)")
        f = QGridLayout(g)
        self.ip = QLineEdit(str(self.cfg["qlc"]["ip"]))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self.cfg["qlc"]["port"]))
        f.addWidget(QLabel("Address"), 0, 0)
        f.addWidget(self.ip, 0, 1)
        f.addWidget(self.port, 0, 2)
        v.addWidget(g)
        g2 = QGroupBox("On SHIFT + DISPLAY (mode switch)")
        f2 = QGridLayout(g2)
        self.bandeau = QCheckBox("Countdown banner over the QLC+ window (LIGHTS - DON'T TOUCH - 3… READY)")
        self.bandeau.setChecked(bool(self.cfg["bandeau_ecran"]))
        f2.addWidget(self.bandeau, 0, 0, 1, 2)
        f2.addWidget(QLabel("QLC+ program"), 1, 0)
        self.exe = QLineEdit(str(self.cfg["fenetre_qlc"]))
        self.exe.setPlaceholderText("e.g. qlcplus5.exe")
        f2.addWidget(self.exe, 1, 1)
        v.addWidget(g2)
        fichier = QLabel("File: %s" % self.chemin)
        fichier.setObjectName("role")
        v.addWidget(fichier)
        v.addStretch(1)

    def lire(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["qlc"]["ip"], cfg["qlc"]["port"] = self.ip.text().strip(), self.port.value()
        cfg["bandeau_ecran"] = self.bandeau.isChecked()
        cfg["fenetre_qlc"] = self.exe.text().strip() or "qlcplus5.exe"
        return cfg

    def valider(self):
        return ["settings can't be read"] if self.cfg is None else self.C["verifier"](self.lire())

    def appliquer(self, _reglages):
        if self.cfg is not None:
            cfg = self.lire()
            if cfg != self.cfg or not os.path.exists(self.chemin):
                self.C["enregistrer"](self.chemin, cfg)
                self.cfg = cfg


# ── page de Push – Arena (%APPDATA%\push-arena\config.yaml, commentaires gardés) ────────────────────────────────
class PagePxr(QWidget):
    titre = "Push – Arena"
    CHAMPS = {"host": ("arena", "host"), "port": ("arena", "port"), "push": ("push2", "enabled"),
              "ecran": ("push2", "display"), "xtouch": ("mcu", 0, "enabled"), "log": ("log_level",)}

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.dossier = M.dossier_push_arena()
        self.chemin = os.path.join(self.dossier, "config.yaml")
        v = QVBoxLayout(self)
        try:
            with open(self.chemin, encoding="utf-8", newline="") as f:      # fins de ligne gardées telles quelles
                self.texte = f.read()
        except OSError as e:
            self.texte = None
            v.addWidget(QLabel("Push – Arena settings can't be read (start Push – Arena once):\n%s" % e))
            return
        from . import yamlligne as Y
        self.Y = Y
        val = {k: Y.lire(self.texte, p) for k, p in self.CHAMPS.items()}

        g = QGroupBox("Resolume Arena (webserver)")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("Address"), 0, 0)
        self.host = QComboBox()
        self.host.setEditable(True)
        recents = self._recents()
        for h in [str(val["host"] or "127.0.0.1")] + [h for h in recents if h != val["host"]] + ["127.0.0.1"]:
            if self.host.findText(h) < 0:
                self.host.addItem(h)
        self.host.setCurrentIndex(0)
        gl.addWidget(self.host, 0, 1)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(val["port"] or 8080))
        gl.addWidget(self.port, 0, 2)
        tester = QPushButton("Test")
        tester.clicked.connect(self._tester)
        gl.addWidget(tester, 0, 3)
        self.resultat = QLabel("127.0.0.1 = Arena on this PC; Tailscale 100.x.y.z for another PC")
        self.resultat.setObjectName("role")
        self.resultat.setWordWrap(True)
        gl.addWidget(self.resultat, 1, 0, 1, 4)
        v.addWidget(g)

        g2 = QGroupBox("Controllers")
        f2 = QVBoxLayout(g2)
        self.push = QCheckBox("Ableton Push 2 (USB)")
        self.push.setChecked(bool(val["push"]))
        self.ecran = QCheckBox("Push 2 display (clip names, thumbnails)")
        self.ecran.setChecked(bool(val["ecran"]))
        self.xtouch = QCheckBox("X-Touch in Push – Arena")
        self.xtouch.setChecked(bool(val["xtouch"]))
        self.xtouch.setToolTip("Keep it off while Switch uses the X-Touch on this PC")
        for w in (self.push, self.ecran, self.xtouch):
            f2.addWidget(w)
        note = QLabel("X-Touch: keep it off when Switch drives the X-Touch (one owner per surface).")
        note.setObjectName("role")
        note.setWordWrap(True)
        f2.addWidget(note)
        v.addWidget(g2)

        g3 = QGroupBox("Log")
        f3 = QHBoxLayout(g3)
        f3.addWidget(QLabel("Level"))
        self.log = QComboBox()
        self.log.addItems(["INFO", "DEBUG", "WARNING"])
        self.log.setCurrentText(str(val["log"] or "INFO").upper())
        f3.addWidget(self.log)
        f3.addStretch(1)
        v.addWidget(g3)
        fichier = QLabel("File: %s (comments kept; Push MIDI ports and mapping: edit the file)" % self.chemin)
        fichier.setObjectName("role")
        fichier.setWordWrap(True)
        v.addWidget(fichier)
        v.addStretch(1)

    def _recents(self):
        try:
            import json
            with open(os.path.join(self.dossier, "recent_hosts.json"), encoding="utf-8") as f:
                return [h for h in json.load(f) if isinstance(h, str)]
        except (OSError, ValueError):
            return []

    def _hote(self):
        """« IP », « nom » ou « IP:port » tapé dans la liste -> (hôte, port)."""
        t = self.host.currentText().strip()
        if t.count(":") == 1 and t.split(":")[1].isdigit():
            h, p = t.split(":")
            return h.strip(), int(p)
        return t, self.port.value()

    def _tester(self):
        import json
        import urllib.request
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        h, p = self._hote()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            with urllib.request.urlopen("http://%s:%d/api/v1/product" % (h, p), timeout=3) as r:
                d = json.loads(r.read().decode("utf-8"))
            self.resultat.setText("✓ Arena answers: %s %s.%s.%s" % (d.get("name", "Arena"), d.get("major", "?"),
                                                                    d.get("minor", "?"), d.get("micro", "?")))
        except Exception as e:                             # noqa: BLE001 — le message suffit
            self.resultat.setText("✗ No answer from %s:%d — %s (Arena started? Webserver on? firewall?)"
                                  % (h, p, getattr(e, "reason", e)))
        finally:
            QApplication.restoreOverrideCursor()

    def valider(self):
        if self.texte is None:
            return ["Push – Arena settings can't be read"]
        h, _ = self._hote()
        import re
        return [] if re.fullmatch(r"[A-Za-z0-9.\-_]+", h or "") else ["Arena address: « %s »" % h]

    def appliquer(self, _reglages):
        if self.texte is None:
            return
        h, p = self._hote()
        t = self.texte
        for cle, valeur in (("host", h), ("port", p), ("push", self.push.isChecked()),
                            ("ecran", self.ecran.isChecked()), ("xtouch", self.xtouch.isChecked()),
                            ("log", self.log.currentText())):
            try:
                t = self.Y.poser(t, self.CHAMPS[cle], valeur)
            except KeyError:
                if cle in ("host", "port"):
                    raise OSError("config.yaml has no arena.%s line" % cle)
        if t != self.texte:
            with open(self.chemin, "w", encoding="utf-8", newline="") as f:
                f.write(t)
            self.texte = t
        try:                                               # adresses récentes partagées avec le menu de Push – Arena
            import json
            adr = h if p == 8080 else "%s:%d" % (h, p)
            liste = [adr] + [x for x in self._recents() if x != adr]
            with open(os.path.join(self.dossier, "recent_hosts.json"), "w", encoding="utf-8") as f:
                json.dump(liste[:6], f, indent=1)
        except OSError:
            pass


# ── page de XTouch-LV1 : ses options de lancement (arguments de l'onglet Program) ─────────────────────────────────
class PageXTouch(QWidget):
    """XTouch-LV1 n'a pas de fichier de réglages pour ces choix : ce sont ses options de ligne de commande (0.9.x).
    La page les construit et les montre dans l'onglet Program (seul à écrire superhub.json) ; options inconnues
    gardées telles quelles."""
    titre = "X-Touch – LV1"
    DRAPEAUX = ("--clic-lv1", "--attendre", "--sans-usb", "--sans-recherche", "--ext-droite", "--lecture-seule",
                "--sans-gain-recall", "--sans-reaper-lv1")
    VALEURS = ("--rtpmidi", "--mixer", "--x32", "--host", "--port", "--reaper", "--pilote", "--dossier-reaper")
    REAPER_OSC = (8000, 9000)          # ports OSC de VSC – REAPER : il reçoit sur 8000, renvoie vers 9000 (Total Control)
    MODES = (("relay", "Through Switch on this PC (relay, port 9310) — recommended"),
             ("ethernet", "Its own X-Touch over Ethernet (RTP-MIDI, xtouch_rtpmidi.json / search)"),
             ("usb", "X-Touch over USB"))

    def __init__(self, mod):
        super().__init__()
        self.mod, self.prog = mod, None
        self.drapeaux, self.valeurs, self.autres = self._lire(list(mod.d.get("cmd") or [""])[1:])
        v = QVBoxLayout(self)
        g = QGroupBox("X-Touch connection")
        f = QVBoxLayout(g)
        self.mode = QComboBox()
        for cle, texte in self.MODES:
            self.mode.addItem(texte, cle)
        d = self.drapeaux
        mode = ("relay" if "--sans-usb" in d and self.valeurs.get("--rtpmidi") == "aucun"
                else "ethernet" if "--sans-usb" in d else "usb")
        self.mode.setCurrentIndex([c for c, _ in self.MODES].index(mode))
        f.addWidget(self.mode)
        self.ext_droite = QCheckBox("Extender on the right of the X-Touch")
        self.ext_droite.setChecked("--ext-droite" in d)
        f.addWidget(self.ext_droite)
        v.addWidget(g)

        g2 = QGroupBox("LV1")
        f2 = QGridLayout(g2)
        self.clic = QCheckBox("Clicks in the LV1 window (layers, modes, selection) — needs admin")
        self.clic.setChecked("--clic-lv1" in d)
        f2.addWidget(self.clic, 0, 0, 1, 3)
        f2.addWidget(QLabel("Mixer followed"), 1, 0)
        self.mixer = QComboBox()
        for t, c in (("Automatic (tab shown)", "auto"), ("Mixer 1", "1"), ("Mixer 2", "2")):
            self.mixer.addItem(t, c)
        self.mixer.setCurrentIndex(max(0, self.mixer.findData(self.valeurs.get("--mixer", "auto"))))
        f2.addWidget(self.mixer, 1, 1)
        f2.addWidget(QLabel("Fixed LV1 (empty = this PC / automatic)"), 2, 0)
        self.host = QLineEdit(self.valeurs.get("--host", ""))
        self.host.setPlaceholderText("IP")
        self.port = QLineEdit(self.valeurs.get("--port", ""))
        self.port.setPlaceholderText("port")
        f2.addWidget(self.host, 2, 1)
        f2.addWidget(self.port, 2, 2)
        self.lecture = QCheckBox("Read only (nothing sent to the LV1: for tests)")
        self.lecture.setChecked("--lecture-seule" in d)
        f2.addWidget(self.lecture, 3, 0, 1, 3)
        v.addWidget(g2)

        g3 = QGroupBox("Other programs")
        f3 = QGridLayout(g3)
        x32 = self.valeurs.get("--x32", "http://127.0.0.1:8032")
        self.gr = QCheckBox("X32 gain on the encoders, from Gain Recall at")
        self.gr.setChecked(x32.lower() not in ("aucun", "none", "off"))
        self.gr_url = QLineEdit(x32 if self.gr.isChecked() else "http://127.0.0.1:8032")
        f3.addWidget(self.gr, 0, 0)
        f3.addWidget(self.gr_url, 0, 1)
        self.hub_lance = QCheckBox("SuperHub starts Gain Recall and VSC – REAPER (X-Touch – LV1 doesn't)")
        self.hub_lance.setChecked("--sans-gain-recall" in d and "--sans-reaper-lv1" in d)
        f3.addWidget(self.hub_lance, 1, 0, 1, 2)
        v.addWidget(g3)

        # REAPER LV1 sur un autre PC (demande de Joseph du 2026-12-09) : XTouch-LV1 0.9.x --reaper / --pilote /
        # --dossier-reaper. Sur l'autre PC : SuperHub avec REAPER LV1 seul, son dossier de scripts partagé.
        g4 = QGroupBox("VSC – REAPER")
        f4 = QGridLayout(g4)
        self.reaper_loin = QCheckBox("VSC – REAPER runs on another PC")
        f4.addWidget(self.reaper_loin, 0, 0, 1, 2)
        cible = self.valeurs.get("--reaper", "")
        hote = cible.split(":")[0] if cible and cible.lower() not in ("aucun", "none", "off") else ""
        self.reaper_loin.setChecked(bool(hote and hote not in ("127.0.0.1", "localhost")))
        f4.addWidget(QLabel("REAPER PC address"), 1, 0)
        self.reaper_ip = QLineEdit(hote if self.reaper_loin.isChecked() else "")
        self.reaper_ip.setPlaceholderText("IP, e.g. 192.168.1.30")
        f4.addWidget(self.reaper_ip, 1, 1)
        f4.addWidget(QLabel("SoundGrid driver of that PC"), 2, 0)
        self.pilote = QLineEdit(self.valeurs.get("--pilote", ""))
        self.pilote.setPlaceholderText("name in the LV1 inventory, e.g. TracksLive-FL")
        f4.addWidget(self.pilote, 2, 1)
        f4.addWidget(QLabel("Shared folder"), 3, 0)
        self.dossier_reaper = QLineEdit(self.valeurs.get("--dossier-reaper", ""))
        self.dossier_reaper.setPlaceholderText(r"\\REAPER-PC\REAPER-LV1")
        f4.addWidget(self.dossier_reaper, 3, 1)
        self.connecter = QPushButton("Connect")
        self.connecter.clicked.connect(self._connecter)
        f4.addWidget(self.connecter, 4, 0)
        self.connexion = QLabel("")
        self.connexion.setWordWrap(True)
        f4.addWidget(self.connexion, 4, 1)
        aide = QLabel("On the REAPER PC first: SuperHub > VSC – REAPER > Settings > Set up (with this PC's address). "
                      "Here, Connect fills the shared folder, opens UDP 9000 to the REAPER PC only, and lets Windows "
                      "ask for that PC's account (tick « Remember my credentials »). Disable the VSC – REAPER card "
                      "on this PC.")
        aide.setWordWrap(True)
        aide.setObjectName("role")
        f4.addWidget(aide, 5, 0, 1, 2)
        v.addWidget(g4)
        self._reaper_vis()
        note = QLabel("These are X-Touch – LV1 start options; they are shown in the Program tab.")
        note.setObjectName("role")
        v.addWidget(note)
        v.addStretch(1)
        for w in (self.mode, self.mixer):
            w.currentIndexChanged.connect(self._maj)
        for w in (self.ext_droite, self.clic, self.lecture, self.gr, self.hub_lance, self.reaper_loin):
            w.toggled.connect(self._maj)
        self.reaper_loin.toggled.connect(self._reaper_vis)
        for w in (self.host, self.port, self.gr_url, self.reaper_ip, self.pilote, self.dossier_reaper):
            w.textChanged.connect(self._maj)

    def _reaper_vis(self, *_):
        for w in (self.reaper_ip, self.pilote, self.dossier_reaper, self.connecter):
            w.setEnabled(self.reaper_loin.isChecked())

    def _connecter(self):
        """Dossier rempli d'après l'adresse, UDP 9000 ouvert au seul PC de REAPER, puis le partage ouvert dans
        l'explorateur : Windows y demande le compte du PC de REAPER (Joseph tape le mot de passe lui-même)."""
        from . import reaper_partage as RP
        ip = self.reaper_ip.text().strip()
        try:
            RP.adresses(ip)
        except ValueError:
            ip = ""
        if not ip:
            self.connexion.setText("Enter the REAPER PC address (IP) first.")
            return
        if not self.dossier_reaper.text().strip():
            self.dossier_reaper.setText(RP.chemin_partage(ip))
        if not self.pilote.text().strip():
            self.pilote.setPlaceholderText("its name in the LV1 inventory (often the REAPER PC's name)")
        try:
            RP.ouvrir_retour(ip)
            pare_feu = "UDP 9000 open to %s only. " % ip
        except (RuntimeError, ValueError, OSError) as ex:
            pare_feu = "Firewall not set (%s). " % ex
        dossier = self.dossier_reaper.text().strip()
        if os.path.isdir(dossier):
            self.connexion.setText(pare_feu + "Shared folder reached.")
            return
        try:
            winproc.ouvrir(dossier)                    # Windows demande le compte, puis ouvre le dossier
        except OSError as ex:
            self.connexion.setText(pare_feu + "Shared folder not reached: %s" % ex)
            return
        self.connexion.setText(pare_feu + "Windows asks for the REAPER PC's account; then Connect again to check.")

    def _lire(self, args):
        drapeaux, valeurs, autres, i = set(), {}, [], 0
        while i < len(args):
            a = args[i]
            if a in self.DRAPEAUX:
                drapeaux.add(a)
            elif a in self.VALEURS and i + 1 < len(args):
                valeurs[a] = args[i + 1]
                i += 1
            else:
                autres.append(a)
            i += 1
        return drapeaux, valeurs, autres

    def lier(self, prog):
        self.prog = prog

    def arguments(self):
        a = []
        mode = self.mode.currentData()
        if self.clic.isChecked():
            a.append("--clic-lv1")
        if mode == "relay":
            a += ["--attendre", "--sans-usb", "--sans-recherche", "--rtpmidi", "aucun"]
        elif mode == "ethernet":
            a.append("--sans-usb")
        else:
            a += ["--sans-recherche", "--rtpmidi", "aucun"]
        if self.ext_droite.isChecked():
            a.append("--ext-droite")
        if self.mixer.currentData() != "auto":
            a += ["--mixer", self.mixer.currentData()]
        if self.host.text().strip():
            a += ["--host", self.host.text().strip()]
        if self.port.text().strip():
            a += ["--port", self.port.text().strip()]
        if self.lecture.isChecked():
            a.append("--lecture-seule")
        url = self.gr_url.text().strip() or "http://127.0.0.1:8032"
        if not self.gr.isChecked():
            a += ["--x32", "aucun"]
        elif url != "http://127.0.0.1:8032":
            a += ["--x32", url]
        if self.hub_lance.isChecked():
            a += ["--sans-gain-recall", "--sans-reaper-lv1"]
        if self.reaper_loin.isChecked():
            ip = self.reaper_ip.text().strip()
            if ip:
                a += ["--reaper", "%s:%d:%d" % ((ip,) + self.REAPER_OSC)]
            if self.pilote.text().strip():
                a += ["--pilote", self.pilote.text().strip()]
            if self.dossier_reaper.text().strip():
                a += ["--dossier-reaper", self.dossier_reaper.text().strip()]
            if "--sans-reaper-lv1" not in a:
                a.append("--sans-reaper-lv1")              # jamais de VSC – REAPER local à lancer
        else:
            cible = self.valeurs.get("--reaper", "")       # REAPER local réglé à la main (ex. « aucun ») : gardé
            hote = cible.split(":")[0]
            if cible and (cible.lower() in ("aucun", "none", "off") or hote in ("127.0.0.1", "localhost")):
                a += ["--reaper", cible]
        return a + self.autres

    def _maj(self, *_):
        if self.prog is not None:
            self.prog.args.setText(subprocess.list2cmdline(self.arguments()))

    def valider(self):
        p = self.port.text().strip()
        err = [] if not p or p.isdigit() else ["LV1 port: « %s »" % p]
        if self.reaper_loin.isChecked():
            if not self.reaper_ip.text().strip() or " " in self.reaper_ip.text().strip():
                err.append("REAPER PC address: empty or wrong")
            if not self.pilote.text().strip():
                err.append("SoundGrid driver of the REAPER PC: empty (tracks would be routed to this PC's driver)")
            d = self.dossier_reaper.text().strip()
            if not d.startswith("\\\\") and not d.startswith("//"):
                err.append("Shared folder of the REAPER PC: a network path like \\\\REAPER-PC\\REAPER-LV1")
        return err

    def appliquer(self, _reglages):
        pass                                               # l'onglet Program écrit (arguments déjà à jour)


# ── Gain Recall : ses réglages sont dans sa propre page ───────────────────────────────────────────────────────────
class PageGainRecall(QWidget):
    titre = "X32 Gain Recall"

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        v = QVBoxLayout(self)
        t = QLabel("X32 Gain Recall has its own settings (consoles, LAN / tablet code, scenes, routing, Stage Patch, "
                   "TouchOSC) in its page and in its float window over the LV1.")
        t.setWordWrap(True)
        v.addWidget(t)
        b = QPushButton("Open Gain Recall's page")
        b.setObjectName("demarrer")
        b.clicked.connect(self._ouvrir)
        v.addWidget(b)
        self.etat = QLabel("It must be running (Start it in SuperHub first).")
        self.etat.setObjectName("role")
        v.addWidget(self.etat)
        v.addStretch(1)

    def _ouvrir(self):
        url = (self.mod.d.get("detect") or {}).get("http", "http://127.0.0.1:8032/api/state").split("/api/")[0] + "/"
        if self.mod.en_marche():
            winproc.ouvrir(url)
        else:
            self.etat.setText("Gain Recall isn't running: Start it first, then open its page.")

    def valider(self):
        return []

    def appliquer(self, _reglages):
        pass


# ── REAPER LV1 : PC de REAPER pour une LV1 sur un autre PC (demande de Joseph du 2026-12-09) ───────────────────────
class PageReaper(QWidget):
    """« Set up » / « Remove » (superhub/reaper_partage.py) : partage du seul dossier d'échange, pare-feu limité au PC
    de la LV1, renvoi OSC de REAPER. Agit tout de suite (SuperHub est administrateur) ; « Save » garde les adresses."""
    titre = "VSC – REAPER"

    def __init__(self, mod):
        super().__init__()
        from . import config, reaper_partage as RP
        self.mod, self.RP = mod, RP
        v = QVBoxLayout(self)
        g = QGroupBox("This PC records for an LV1 on another PC")
        f = QGridLayout(g)
        f.addWidget(QLabel("LV1 PC address(es)"), 0, 0)
        self.ips = QLineEdit(config.charger().get("reaper_lv1_pc", ""))
        self.ips.setPlaceholderText("e.g. 192.168.1.50, 100.64.0.10 (REAPER answers the first one)")
        f.addWidget(self.ips, 0, 1)
        b = QHBoxLayout()
        mettre = QPushButton("Set up")
        mettre.setObjectName("demarrer")
        mettre.clicked.connect(self._mettre)
        b.addWidget(mettre)
        retirer = QPushButton("Remove")
        retirer.clicked.connect(self._retirer)
        b.addWidget(retirer)
        b.addStretch(1)
        f.addLayout(b, 1, 0, 1, 2)
        # état bien visible, sous les boutons (Joseph, 2026-12-09 : « faut qu'il soit visible facilement, en vert »)
        self.maintenant = QLabel("")
        self.maintenant.setTextInteractionFlags(Qt.TextSelectableByMouse)
        aide = QLabel("Shares ONLY the exchange folder (never the scripts REAPER runs), with change rights for %s "
                      "only; opens UDP 8000 and TCP 445 to the LV1 PC address(es) only; REAPER's OSC replies go to the "
                      "first address. Close REAPER first." % RP.compte())
        aide.setWordWrap(True)
        aide.setObjectName("role")
        f.addWidget(aide, 3, 0, 1, 2)
        f.addWidget(self.maintenant, 2, 0, 1, 2)
        self.etat = QLabel("")                         # compte rendu du dernier Set up / Remove (lignes courtes)
        self.etat.setTextFormat(Qt.PlainText)          # chemins \\PC\partage affichés tels quels
        self.etat.setTextInteractionFlags(Qt.TextSelectableByMouse)   # texte sélectionnable
        f.addWidget(self.etat, 4, 0, 1, 2)
        v.addWidget(g)
        g2 = QGroupBox("To enter on the LV1 PC (SuperHub > X-Touch – LV1 > VSC – REAPER)")
        f2 = QFormLayout(g2)
        mes = RP.mes_adresses()
        for k, val in (("REAPER PC address", " or ".join(mes) or "?"),
                       ("SoundGrid driver of that PC", "its name in the LV1 inventory (often %s)" % RP.socket.gethostname()),
                       ("Shared folder", " or ".join(r"\\%s\%s" % (ip, RP.PARTAGE) for ip in mes) or "?"),
                       ("Windows account", RP.compte())):
            l = QLabel(val)
            l.setWordWrap(True)
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
            f2.addRow(k, l)
        v.addWidget(g2)
        v.addStretch(1)
        self._montrer()

    def _montrer(self, lignes=None):
        try:
            e = self.RP.etat()
        except OSError as ex:
            e = None
            txt, couleur = "?  State unknown (%s)" % ex, "#e0a030"
        if e is not None:
            loin = bool(e["osc"]) and e["osc"] not in ("127.0.0.1", "localhost")
            if e["partage"] and e["regles"] and loin:
                txt, couleur = "✔  SET UP — REAPER answers %s" % e["osc"], "#3ecf6a"
            elif e["partage"] or e["regles"] or loin:
                txt, couleur = "⚠  PARTLY SET UP — share %s, firewall %s, REAPER answers %s: Set up again" % (
                    "ON" if e["partage"] else "OFF", "ON" if e["regles"] else "OFF", e["osc"] or "?"), "#e0a030"
            else:
                txt, couleur = "Not set up (REAPER records for this PC only)", "#9aa0a6"
        self.maintenant.setText(txt)
        self.maintenant.setStyleSheet("color: %s; font-weight: bold; font-size: 11pt;" % couleur)
        self.etat.setText("\n".join(lignes or []))
        self.etat.setVisible(bool(lignes))
        if self.window() is not self:
            self.window().adjustSize()

    def _reaper_ouvert(self):
        if self.mod.en_marche():
            QMessageBox.warning(self, "VSC – REAPER", "Close REAPER first: it rewrites its settings when it quits.")
            return True
        return False

    def _mettre(self):
        try:
            ips = self.RP.adresses(self.ips.text())
        except ValueError as ex:
            QMessageBox.warning(self, "VSC – REAPER", "Not an IPv4 address: %s" % ex)
            return
        if not ips:
            QMessageBox.warning(self, "VSC – REAPER", "Enter the address of the LV1 PC.")
            return
        if self._reaper_ouvert():
            return
        try:
            self._montrer(self.RP.mettre_en_place(ips))
        except (RuntimeError, OSError) as ex:
            QMessageBox.critical(self, "VSC – REAPER", str(ex))
            self._montrer()

    def _retirer(self):
        if self._reaper_ouvert():
            return
        if QMessageBox.question(self, "VSC – REAPER", "Remove the share and the firewall rules, and send REAPER's OSC "
                                "replies back to this PC?") != QMessageBox.Yes:
            return
        self._montrer(self.RP.retirer())

    def valider(self):
        try:
            self.RP.adresses(self.ips.text())
        except ValueError as ex:
            return ["LV1 PC address: « %s »" % ex]
        return []

    def appliquer(self, reglages):
        reglages["reaper_lv1_pc"] = self.ips.text().strip()


PAGES = {"xtouch-qlcplus": PageQlc, "push-arena": PagePxr, "xtouch-lv1": PageXTouch, "gainrecall": PageGainRecall,
         "reaper": PageReaper}


# ── la fenêtre ────────────────────────────────────────────────────────────────────────────────────────────────────
class FenetreReglages(QDialog):
    def __init__(self, fen, mod):
        super().__init__(fen)
        self.fen, self.mod = fen, mod
        self.setWindowTitle("%s — Settings" % mod.d["nom"])
        self.setStyleSheet(fen.styleSheet())
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        self.onglets = QTabWidget()
        self.pages = []
        if mod.id in PAGES:
            self.pages.append(PAGES[mod.id](mod))
        self.sw = fen.g.switch_de(mod)                     # app X-Touch : onglet « X-Touch » (réglages de Switch)
        self.page_xt = PageSuperBridge(self.sw) if self.sw is not None else None
        if self.page_xt is not None:
            self.pages.append(self.page_xt)
        prog = PageProgramme(mod)
        for p in self.pages:
            if hasattr(p, "lier"):
                p.lier(prog)                               # la page écrit ses options dans l'onglet Program
        self.pages.append(prog)
        for p in self.pages:
            self.onglets.addTab(p, p.titre)
        v.addWidget(self.onglets)
        b = QHBoxLayout()
        b.addStretch(1)
        annuler = QPushButton("Cancel")
        annuler.clicked.connect(self.reject)
        b.addWidget(annuler)
        ok = QPushButton("Save")
        ok.clicked.connect(lambda: self._enregistrer(False))
        b.addWidget(ok)
        if mod.en_marche():
            rs = QPushButton("Save and restart")
            rs.setObjectName("demarrer")
            rs.clicked.connect(lambda: self._enregistrer(True))
            b.addWidget(rs)
        v.addLayout(b)

    def _enregistrer(self, relancer):
        erreurs = [e for p in self.pages for e in p.valider()]
        if erreurs:
            QMessageBox.warning(self, "Settings", "\n".join(erreurs))
            return
        try:
            for p in self.pages:
                p.appliquer(self.fen.reglages)
        except OSError as e:
            QMessageBox.critical(self, "Settings", "Could not save:\n%s" % e)
            return
        self.fen.enregistrer()
        ids = {self.mod.id} if relancer else set()
        if self.page_xt is not None and self.page_xt.change and self.sw.en_marche():
            ids.add(self.sw.id)                            # X-Touch changée : Switch la reprend à son redémarrage
        self.fen.journal.ecrire("%s : réglages enregistrés%s." % (self.mod.d["nom"],
                                                                   ", redémarrage" if ids else ""))
        if ids == {self.mod.id}:
            self.fen.g.redemarrer(self.mod.id)
        elif ids:
            self.fen.g.redemarrer_plusieurs(ids)
        self.accept()
