"""Fenêtre « Settings » d'un module (PySide6) : onglet du module (s'il en a un) + onglet « Program » pour tous.

- Onglet du module : le hub lit et écrit les réglages du module avec le code du module lui-même quand il est sans
  dépendance (super bridge : ``sb/config.py``, ``sb/cartes.py`` chargés depuis son dossier) → mêmes valeurs par
  défaut, mêmes contrôles que sa propre fenêtre.
- Onglet « Program » : exe, arguments, dossier de lancement → remplacements dans ``superhub.json``.
Textes d'écran en anglais (choix de Joseph), code en français.
"""
import copy
import os
import runpy
import subprocess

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
        if "exe" in over:
            self.mod.d["exe"] = over["exe"]
        elif defaut.get("exe"):
            self.mod.d["exe"] = M._x(defaut["exe"])


# ── page du super bridge (superbridge.json) ───────────────────────────────────────────────────────────────────────
class PageSuperBridge(QWidget):
    titre = "Super Bridge"
    AUTO_TXT = "Automatic (Windows route)"

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        dossier = mod.d.get("cwd") or r"C:\superbridge"
        self.chemin = self._fichier(mod.d.get("cmd") or [], dossier)
        v = QVBoxLayout(self)
        try:
            self.C = runpy.run_path(os.path.join(dossier, "sb", "config.py"))
            self.K = runpy.run_path(os.path.join(dossier, "sb", "cartes.py"))
            self.cfg = self.C["charger"](self.chemin)
        except (OSError, ValueError, KeyError) as e:
            self.cfg = None
            v.addWidget(QLabel("Super bridge settings can't be read:\n%s" % e))
            return
        self.cartes = self.K["lister"]()
        self.ch = {}

        g = QGroupBox("X-Touch (Mackie Control, RTP-MIDI over Ethernet)")
        gl = QGridLayout(g)
        for col, t in enumerate(("On", "Device", "IP address", "Port", "Route")):
            lab = QLabel(t)
            lab.setObjectName("role")
            gl.addWidget(lab, 0, col)
        for i, d in enumerate(self.cfg["xtouch"]["devices"]):
            on = QCheckBox()
            on.setChecked(bool(d["actif"]))
            ip = QLineEdit(str(d["ip"]))
            ip.textChanged.connect(self._routes)
            port = QSpinBox()
            port.setRange(1, 65535)
            port.setValue(int(d["port"]))
            route = QLabel()
            route.setObjectName("role")
            gl.addWidget(on, i + 1, 0)
            gl.addWidget(QLabel("X-Touch" if d["kind"] == "main" else "X-Touch Extender"), i + 1, 1)
            gl.addWidget(ip, i + 1, 2)
            gl.addWidget(port, i + 1, 3)
            gl.addWidget(route, i + 1, 4)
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
        gl.addWidget(self.carte, r, 2, 1, 3)
        self.ext_gauche = QCheckBox("Extender on the left")
        self.ext_gauche.setChecked(bool(self.cfg["xtouch"]["ext_a_gauche"]))
        gl.addWidget(self.ext_gauche, r + 1, 2, 1, 3)
        gl.addWidget(QLabel("Start in"), r + 2, 1)
        self.depart = QComboBox()
        self.depart.addItem("Lights", "lumiere")
        self.depart.addItem("LV1", "lv1")
        self.depart.setCurrentIndex(1 if self.cfg["mode_depart"] == "lv1" else 0)
        gl.addWidget(self.depart, r + 2, 2)
        v.addWidget(g)

        g2 = QGroupBox("Software")
        f2 = QGridLayout(g2)
        for row, (cle, texte) in enumerate((("lv1", "XTouch-LV1 (relay host, PC of the LV1)"),
                                            ("qlc", "QLC+ web access (-w)"))):
            ip = QLineEdit(str(self.cfg[cle]["ip"]))
            port = QSpinBox()
            port.setRange(1, 65535)
            port.setValue(int(self.cfg[cle]["port"]))
            f2.addWidget(QLabel(texte), row, 0)
            f2.addWidget(ip, row, 1)
            f2.addWidget(port, row, 2)
            self.ch[cle] = (ip, port)
        v.addWidget(g2)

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
        return os.path.join(dossier, "superbridge.json")

    def _routes(self):
        bind = self.K["ip_de"](self.carte.currentData(), self.cartes)
        for cle, (_on, ip, _port, route) in ((k, w) for k, w in self.ch.items() if k.startswith("dev")):
            if bind is None:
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
        cfg["xtouch"]["carte"] = self.carte.currentData()
        cfg["xtouch"]["ext_a_gauche"] = self.ext_gauche.isChecked()
        cfg["mode_depart"] = self.depart.currentData()
        for cle in ("lv1", "qlc"):
            ip, port = self.ch[cle]
            cfg[cle]["ip"], cfg[cle]["port"] = ip.text().strip(), port.value()
        cfg["verrou"]["pairs"] = [p.strip() for p in self.pairs.text().split(",") if p.strip()]
        return cfg

    def valider(self):
        return ["settings can't be read"] if self.cfg is None else self.C["verifier"](self.lire())

    def appliquer(self, _reglages):
        if self.cfg is not None:
            cfg = self.lire()
            if cfg != self.cfg:
                self.C["enregistrer"](self.chemin, cfg)
                self.cfg = cfg


PAGES = {"superbridge": PageSuperBridge}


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
        self.pages.append(PageProgramme(mod))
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
        self.fen.journal.ecrire("%s : réglages enregistrés%s." % (self.mod.d["nom"],
                                                                   ", redémarrage" if relancer else ""))
        if relancer:
            self.fen.g.redemarrer(self.mod.id)
        self.accept()
