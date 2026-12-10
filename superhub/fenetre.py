"""Fenêtre et icône près de l'horloge (PySide6). Textes d'écran en anglais (choix de Joseph), code en français.

Fermer la fenêtre la cache seulement : le hub reste près de l'horloge. « Quit SuperHub » demande s'il faut arrêter
les modules (en spectacle, quitter le hub ne doit rien couper par accident).
"""
import os
import threading
import time

from PySide6.QtCore import QPointF, Qt, QTimer, QRectF
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget)

from . import APP_NAME, VERSION, config, majs, modules as M, winproc

COULEURS = {M.ARRETE: "#6b7280", M.DEMARRAGE: "#f59e0b", M.MARCHE: "#22c55e", M.EXTERNE: "#38bdf8",
            M.ARRET: "#f59e0b", M.PLANTE: "#ef4444", M.ERREUR: "#ef4444"}
GLOBAL = {"vert": "#22c55e", "orange": "#f59e0b", "rouge": "#ef4444", "gris": "#6b7280"}

STYLE = """
QWidget#racine { background: #111418; }
QLabel { color: #e5e7eb; }
QLabel#titre { font-size: 22px; font-weight: 700; }
QLabel#sous { color: #9ca3af; font-size: 12px; }
QLabel#role, QLabel#etat { color: #9ca3af; font-size: 12px; }
QLabel#details { color: #d1d5db; font-size: 12px; }
QFrame#carte { background: #1b2027; border: 1px solid #2a313b; border-radius: 10px; }
QFrame#carte[inactif="true"] { background: #15191e; }
QPushButton { background: #2a313b; color: #e5e7eb; border: none; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { background: #374151; }
QPushButton:disabled { color: #6b7280; }
QPushButton#demarrer { background: #166534; }
QPushButton#demarrer:hover { background: #15803d; }
QPushButton#arreter { background: #7f1d1d; }
QPushButton#arreter:hover { background: #991b1b; }
QCheckBox, QRadioButton { color: #d1d5db; }
QRadioButton:disabled { color: #6b7280; }
QPlainTextEdit { background: #0b0d10; color: #9ca3af; border: 1px solid #2a313b; border-radius: 6px;
                 font-family: Consolas; font-size: 11px; }
QFrame#bandeau { background: #78350f; border-radius: 8px; }
QFrame#bandeau_maj { background: #14532d; border-radius: 8px; }
QScrollArea#defile, QWidget#zone { background: transparent; }
QScrollBar:vertical { background: #111418; width: 10px; }
QScrollBar::handle:vertical { background: #2a313b; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QDialog { background: #111418; }
QLineEdit, QComboBox, QSpinBox { background: #0b0d10; color: #e5e7eb; border: 1px solid #2a313b; border-radius: 5px;
                                 padding: 4px 6px; }
QComboBox QAbstractItemView { background: #1b2027; color: #e5e7eb; selection-background-color: #374151; }
QGroupBox { color: #e5e7eb; border: 1px solid #2a313b; border-radius: 8px; margin-top: 14px; padding: 10px 8px 8px 8px;
            font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QTabWidget::pane { border: 1px solid #2a313b; border-radius: 6px; padding: 8px; }
QTabBar::tab { background: #1b2027; color: #9ca3af; padding: 6px 14px; border-top-left-radius: 6px;
               border-top-right-radius: 6px; }
QTabBar::tab:selected { background: #2a313b; color: #e5e7eb; }
"""


ANNEAU = ("#38bdf8", "#f59e0b", "#d946ef")     # son (LV1), lumière (QLC+), vidéo (Arena)


def icone(couleur, taille=64):
    """Icône « Anneau » (choix de Joseph, 2026-12-10) : carré arrondi sombre, trois arcs son / lumière / vidéo,
    pastille centrale = état global. Sans texte : rien ne dépend des polices (dessin possible sans écran)."""
    t = taille
    pm = QPixmap(t, t)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#1b2027"))
    p.setPen(QPen(QColor("#334155"), max(1.0, t * 0.02)))
    p.drawRoundedRect(QRectF(t * 0.03, t * 0.03, t * 0.94, t * 0.94), t * 0.19, t * 0.19)
    m = t * 0.20
    p.setBrush(Qt.NoBrush)
    for i, c in enumerate(ANNEAU):                 # 3 arcs de 104° séparés de 16°, le 1er en haut à droite
        p.setPen(QPen(QColor(c), t * 0.10, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(QRectF(m, m, t - 2 * m, t - 2 * m), int((82 - i * 120) * 16), -104 * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(couleur))
    p.drawEllipse(QPointF(t / 2, t / 2), t * 0.12, t * 0.12)
    p.end()
    return QIcon(pm)


def pastille(couleur, taille=14):
    return ("background:%s; border-radius:%dpx; min-width:%dpx; max-width:%dpx; min-height:%dpx; max-height:%dpx;"
            % (couleur, taille // 2, taille, taille, taille, taille))


class Carte(QFrame):
    def __init__(self, fen, mod):
        super().__init__()
        self.fen, self.mod = fen, mod
        self.setObjectName("carte")
        # 1re ligne : pastille, nom / rôle / état, boutons ; dessous, sur toute la largeur : les détails du module
        # (essai du 2026-12-03 : à côté des boutons, ils étaient coupés en bas de la carte)
        cadre = QVBoxLayout(self)
        cadre.setContentsMargins(14, 10, 14, 10)
        cadre.setSpacing(4)
        h = QHBoxLayout()
        cadre.addLayout(h)
        self.point = QLabel()
        h.addWidget(self.point)
        texte = QVBoxLayout()
        self.nom = nom = QLabel(mod.d["nom"])
        role = QLabel(mod.d.get("role", ""))
        role.setObjectName("role")
        role.setWordWrap(True)
        self.etat = QLabel()
        self.etat.setObjectName("etat")
        self.etat.setWordWrap(True)
        for w in (nom, role, self.etat):
            texte.addWidget(w)
        h.addLayout(texte, 1)
        self.details = QLabel()
        self.details.setObjectName("details")
        self.details.setWordWrap(True)
        self.details.setContentsMargins(26, 0, 0, 0)       # aligné sur le texte, après la pastille
        self.details.hide()
        cadre.addWidget(self.details)
        self.actif = QCheckBox("Enabled")
        self.actif.setToolTip("Disabled modules are skipped by Start all")
        self.actif.setChecked(mod.actif)
        self.actif.toggled.connect(self._actif)
        h.addWidget(self.actif)
        self.bouton = QPushButton()
        self.bouton.setFixedWidth(90)
        self.bouton.clicked.connect(self._bouton)
        h.addWidget(self.bouton)
        self.act = QPushButton("Actions")                  # Qt ajoute lui-même la flèche du menu
        self.act.setToolTip("What this module can do now (e.g. switch the X-Touch mode)")
        self.act_menu = QMenu(self)
        self.act_menu.aboutToShow.connect(self._remplir_actions)
        self.act.setMenu(self.act_menu)
        h.addWidget(self.act)
        self.regl = QPushButton("Settings")
        self.regl.setToolTip("Settings of this module")
        self.regl.clicked.connect(self._reglages)
        h.addWidget(self.regl)
        self.journal = QPushButton("Log")
        self.journal.setToolTip("Open this module's latest log file")
        self.journal.clicked.connect(self._journal)
        self.journal.setEnabled(bool(mod.d.get("journal")))
        h.addWidget(self.journal)
        self.maj()

    def _actif(self, on):
        self.mod.d["actif"] = on
        config.mettre_actif(self.fen.reglages, self.mod.id, on)
        self.fen.enregistrer()
        self.maj()

    def _bouton(self):
        if self.mod.en_marche():
            self.fen.g.arreter(self.mod.id)
        else:
            self.fen.g.demarrer(self.mod.id)

    def _remplir_actions(self):
        self.act_menu.clear()
        for libelle, faire in self.fen.actions_de(self.mod):
            self.act_menu.addAction(libelle, faire)

    def _reglages(self):
        from .reglages import FenetreReglages
        FenetreReglages(self.fen, self.mod).exec()

    def _journal(self):
        f = M.journal_recent(self.mod.d)
        if f:
            winproc.ouvrir(f)
        else:
            self.fen.notifier("No log file yet for %s." % self.mod.d["nom"])

    def maj(self):
        m = self.mod
        r = m.rapport()
        if r:                                              # le module dit lui-même où il en est (contrat « mode hub »)
            couleur = GLOBAL.get(r.get("niveau"), COULEURS[m.etat])
            t = r.get("texte") or M.TEXTES[m.etat]
            if m.etat == M.EXTERNE:
                t += " (started outside SuperHub)"
            det = " · ".join("%s: %s" % (l, v) for l, v in r.get("details", []))
        else:
            couleur, t, det = COULEURS.get(m.etat, "#6b7280"), M.TEXTES.get(m.etat, m.etat), ""
        sw = self.fen.g.switch_de(m)                       # app X-Touch : état de la X-Touch, vu par Switch
        if sw is not None and m.en_marche():
            rs = sw.rapport()
            x = (rs or {}).get("texte") or M.TEXTES.get(sw.etat, sw.etat)
            det = (det + " · " if det else "") + "X-Touch: %s" % x
        self.point.setStyleSheet(pastille(couleur))
        self.etat.setText(t + (" — " + m.detail if m.detail else ""))
        self.details.setText(det)
        self.details.setVisible(bool(det))
        self.act.setVisible(bool(self.fen.actions_de(m)))
        marche = m.en_marche() or m.etat == M.ARRET
        self.bouton.setText("Stop" if marche else "Start")
        self.bouton.setObjectName("arreter" if marche else "demarrer")
        self.bouton.setEnabled(m.etat not in (M.ARRET, M.DEMARRAGE) and not self.fen.g.occupe())
        self.bouton.style().unpolish(self.bouton)
        self.bouton.style().polish(self.bouton)
        self.nom.setStyleSheet("font-size: 15px; font-weight: 600; color: %s;" % ("#e5e7eb" if m.actif else "#6b7280"))
        self.setProperty("inactif", "false" if m.actif else "true")
        self.style().unpolish(self)
        self.style().polish(self)


class Fenetre(QWidget):
    def __init__(self, gestionnaire, reglages, chemin_reglages, journal, demo=False):
        super().__init__()
        self.g, self.reglages, self.chemin_reglages, self.journal = gestionnaire, reglages, chemin_reglages, journal
        self.demo = demo
        self.quitter_vraiment = False
        self.setObjectName("racine")
        self.setWindowTitle("%s %s%s" % (APP_NAME, VERSION, " — DEMO" if demo else ""))
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(720)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        haut = QHBoxLayout()
        titres = QVBoxLayout()
        t = QLabel("SuperHub")
        t.setObjectName("titre")
        s = QLabel("for LV1 / QLC+ / ARENA · v%s%s" % (VERSION, " · DEMO (fake modules)" if demo else ""))
        s.setObjectName("sous")
        titres.addWidget(t)
        titres.addWidget(s)
        haut.addLayout(titres, 1)
        haut.addWidget(QLabel("Profile"))
        self.profil = QComboBox()
        self.profil.setMinimumWidth(130)
        self.profil.setToolTip("Recall a place: modules enabled, X-Touch settings, Arena address")
        self.profil.activated.connect(self._choisir_profil)
        haut.addWidget(self.profil)
        sauver = QPushButton("Save…")
        sauver.setToolTip("Save the current setup as a profile")
        sauver.clicked.connect(self._sauver_profil)
        haut.addWidget(sauver)
        haut.addSpacing(12)
        self.tous_on = QPushButton("Start all")
        self.tous_on.setObjectName("demarrer")
        self.tous_on.clicked.connect(lambda: self.g.demarrer_tous())
        self.tous_off = QPushButton("Stop all")
        self.tous_off.setObjectName("arreter")
        self.tous_off.clicked.connect(lambda: self.g.arreter_tous())
        haut.addWidget(self.tous_on)
        haut.addWidget(self.tous_off)
        v.addLayout(haut)

        if not (demo or winproc.est_admin()):
            b = QFrame()
            b.setObjectName("bandeau")
            hb = QHBoxLayout(b)
            hb.addWidget(QLabel("Not running as administrator: X-Touch – LV1 and X32 Gain Recall can't be started."), 1)
            rb = QPushButton("Restart as administrator")
            rb.clicked.connect(self._relancer_admin)
            hb.addWidget(rb)
            v.addWidget(b)

        # nouvelle version de SuperHub publiée (0.3.2) : bandeau caché tant qu'il n'y a rien
        self.bandeau_maj = QFrame()
        self.bandeau_maj.setObjectName("bandeau_maj")
        hm = QHBoxLayout(self.bandeau_maj)
        self.texte_maj = QLabel("")
        hm.addWidget(self.texte_maj, 1)
        telecharger = QPushButton("Download")
        telecharger.setToolTip("Opens the release page; quit SuperHub, then run the new installer")
        telecharger.clicked.connect(self._ouvrir_maj)
        hm.addWidget(telecharger)
        self.bandeau_maj.hide()
        v.addWidget(self.bandeau_maj)

        # cartes dans une zone qui défile : une carte garde toujours sa hauteur (détails jamais coupés)
        from PySide6.QtWidgets import QScrollArea
        self.cartes = [Carte(self, m) for m in self.g.modules if not m.d.get("cache")]   # Switch : sans carte
        zone = QWidget()
        zone.setObjectName("zone")
        zv = QVBoxLayout(zone)
        zv.setContentsMargins(0, 0, 4, 0)
        zv.setSpacing(10)
        for c in self.cartes:
            zv.addWidget(c)
        zv.addStretch(1)
        defile = QScrollArea()
        defile.setObjectName("defile")
        defile.setWidgetResizable(True)
        defile.setFrameShape(QFrame.NoFrame)
        defile.setWidget(zone)
        v.addWidget(defile, 1)

        self.auto = QCheckBox("Start enabled modules when SuperHub opens")
        self.auto.setChecked(bool(reglages.get("demarrage_auto")))
        self.auto.toggled.connect(self._auto)
        v.addWidget(self.auto)
        self.texte = QPlainTextEdit()
        self.texte.setReadOnly(True)
        self.texte.setMaximumBlockCount(300)
        self.texte.setFixedHeight(90)
        v.addWidget(self.texte)

        self.icone_couleur = None
        self.tray = QSystemTrayIcon(self)
        self.tray.activated.connect(self._clic_icone)
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._remplir_menu)
        self.tray.setContextMenu(self.menu)
        self._maj_icone()
        self.tray.show()
        self.setWindowIcon(icone(GLOBAL["gris"]))

        self._remplir_profils()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.maj)
        self.timer.start(300)
        self.vu = 0
        self.prevenu = False
        self.maj_vue = None
        self.verif = None if demo else majs.Verificateur(journal).demarrer()

    # -- profils -------------------------------------------------------------------------------------------------
    def _remplir_profils(self):
        self.profil.blockSignals(True)
        self.profil.clear()
        noms = sorted(self.reglages.get("profils", {}))
        if not noms:
            self.profil.addItem("(none yet)")
        for n in noms:
            self.profil.addItem(n)
        if self.reglages.get("profil") in noms:
            self.profil.setCurrentText(self.reglages["profil"])
        self.profil.blockSignals(False)

    def _sauver_profil(self):
        from PySide6.QtWidgets import QInputDialog
        from . import profils
        nom, ok = QInputDialog.getText(self, "Save profile", "Profile name (e.g. Show, Studio, Home):",
                                       text=self.reglages.get("profil") or "")
        nom = (nom or "").strip()
        if not ok or not nom:
            return
        self.reglages.setdefault("profils", {})[nom] = profils.capturer(self.reglages, self.g)
        self.reglages["profil"] = nom
        self.enregistrer()
        self.journal.ecrire("Profil « %s » enregistré." % nom)
        self._remplir_profils()

    def _choisir_profil(self, _i):
        from . import profils
        nom = self.profil.currentText()
        p = self.reglages.get("profils", {}).get(nom)
        if not p or nom == self.reglages.get("profil") and not self._confirmer(
                "Recall profile « %s » again?" % nom):
            self._remplir_profils()
            return
        if nom != self.reglages.get("profil") and not self._confirmer(
                "Switch to profile « %s »?\n\nModules enabled, X-Touch settings and Arena address are "
                "recalled; running modules whose settings change are restarted." % nom):
            self._remplir_profils()
            return
        try:
            changes = profils.appliquer(p, self.reglages, self.g)
        except OSError as e:
            QMessageBox.critical(self, "Profile", "Could not apply the profile:\n%s" % e)
            return
        self.reglages["profil"] = nom
        self.enregistrer()
        for c in self.cartes:
            c.actif.blockSignals(True)
            c.actif.setChecked(c.mod.actif)
            c.actif.blockSignals(False)
        self.journal.ecrire("Profil « %s » rappelé (changé : %s)." % (nom, ", ".join(changes) or "rien"))
        if changes:
            self.g.redemarrer_plusieurs(set(changes))

    def _confirmer(self, texte):
        return QMessageBox.question(self, "Profile", texte) == QMessageBox.Yes

    # -- réglages ------------------------------------------------------------------------------------------------
    def enregistrer(self):
        if not self.demo:
            config.enregistrer(self.reglages, self.chemin_reglages)

    def _auto(self, on):
        self.reglages["demarrage_auto"] = bool(on)
        self.enregistrer()

    def _relancer_admin(self):
        import sys
        script = [] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]
        if winproc.relancer_en_admin(script + sys.argv[1:] + ["--apres-relance"]):
            self.quitter_vraiment = True
            QApplication.quit()

    # -- affichage ------------------------------------------------------------------------------------------------
    def maj(self):
        for c in self.cartes:
            c.maj()
        occ = self.g.occupe()
        self.tous_on.setEnabled(not occ)
        self.tous_off.setEnabled(not occ)
        lignes = self.journal.lignes
        if len(lignes) > self.vu:
            for l in lignes[self.vu:]:
                self.texte.appendPlainText(l)
            self.vu = len(lignes)
        self._maj_icone()
        dispo = self.verif.dispo if self.verif is not None else None
        if dispo and dispo != self.maj_vue:
            self.maj_vue = dispo
            self.texte_maj.setText("SuperHub %s is available (this is %s)." % (dispo[0], VERSION))
            self.bandeau_maj.show()
            self.notifier("SuperHub %s is available: right-click this icon > Download SuperHub %s." % (dispo[0], dispo[0]))

    def _ouvrir_maj(self):
        if self.maj_vue:
            try:
                winproc.ouvrir(self.maj_vue[1])
            except OSError as e:
                self.journal.ecrire("Page de la mise à jour non ouverte : %s" % e)

    def _maj_icone(self):
        c = GLOBAL[self.g.etat_global()]
        if c != self.icone_couleur:
            self.icone_couleur = c
            self.tray.setIcon(icone(c))
        bulles = ["%s: %s" % (m.d["nom"], (m.rapport() or {}).get("texte") or M.TEXTES.get(m.etat, m.etat))
                  for m in self.g.modules if m.actif and not m.d.get("cache")]
        self.tray.setToolTip(("SuperHub\n" + "\n".join(bulles))[:127])

    def actions_de(self, m):
        """[(libellé, fonction)] : actions annoncées par le module (contrat v2) + actions du hub pour lui."""
        out = []
        if not m.en_marche():
            return out
        for nom, libelle in (m.rapport() or {}).get("actions", []):
            out.append((libelle, lambda mid=m.id, nom=nom: self._action(mid, nom)))
        for nom, libelle in m.d.get("actions_hub", []):
            out.append((libelle, lambda m=m, nom=nom: M.action_hub(m.d, nom, self.journal.ecrire)))
        sw = self.g.switch_de(m)                           # actions de Switch pour cette app (afficher, resync)
        if sw is not None and sw.en_marche():
            for nom, libelle in m.d.get("actions_switch", []):
                out.append((libelle, lambda mid=sw.id, nom=nom: self._action(mid, nom)))
        return out

    def _action(self, mid, nom):
        import superhub_client
        ok = winproc.signaler(superhub_client.nom_action(mid, nom))
        self.journal.ecrire("%s : action « %s »%s." % (self.g.par_id[mid].d["nom"], nom, "" if ok else " refusée"))

    def notifier(self, texte):
        self.tray.showMessage("SuperHub", texte, QSystemTrayIcon.Information, 4000)

    # -- icône ----------------------------------------------------------------------------------------------------
    def _clic_icone(self, raison):
        if raison in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.montrer()

    def montrer(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _remplir_menu(self):
        self.menu.clear()
        self.menu.addAction("Open SuperHub", self.montrer)
        self.menu.addSeparator()
        for m in self.g.modules:
            if m.d.get("cache"):
                continue                                   # Switch : suit les apps X-Touch
            a = QAction("%s — %s" % (m.d["nom"], M.TEXTES.get(m.etat, m.etat)), self.menu)
            a.setCheckable(True)
            a.setChecked(m.en_marche())
            a.setEnabled(not self.g.occupe() and m.etat not in (M.ARRET, M.DEMARRAGE))
            a.triggered.connect(lambda on, mid=m.id: self.g.demarrer(mid) if on else self.g.arreter(mid))
            self.menu.addAction(a)
            for libelle, faire in self.actions_de(m):
                self.menu.addAction("      " + libelle, faire)
        self.menu.addSeparator()
        self.menu.addAction("Start all", lambda: self.g.demarrer_tous()).setEnabled(not self.g.occupe())
        self.menu.addAction("Stop all", lambda: self.g.arreter_tous()).setEnabled(not self.g.occupe())
        self.menu.addSeparator()
        if self.maj_vue:
            self.menu.addAction("Download SuperHub %s…" % self.maj_vue[0], self._ouvrir_maj)
        self.menu.addAction("Quit SuperHub", self.quitter)

    # -- fermeture ------------------------------------------------------------------------------------------------
    def closeEvent(self, ev):
        if self.quitter_vraiment:
            ev.accept()
            return
        ev.ignore()
        self.hide()
        if not self.prevenu:
            self.prevenu = True
            self.notifier("SuperHub keeps running here. Right-click the icon to quit.")

    def quitter(self):
        en_marche = [m for m in self.g.modules if m.en_marche()]
        if en_marche:
            self.montrer()
            q = QMessageBox(self)
            q.setWindowTitle("Quit SuperHub")
            q.setText("%d module(s) still running:\n%s" % (len(en_marche), "\n".join(m.d["nom"] for m in en_marche)))
            tout = q.addButton("Stop them and quit", QMessageBox.DestructiveRole)
            laisser = q.addButton("Quit, leave them running", QMessageBox.AcceptRole)
            q.addButton("Cancel", QMessageBox.RejectRole)
            q.exec()
            if q.clickedButton() is tout:
                self.journal.ecrire("Quitter : arrêt des modules d'abord.")
                self.setEnabled(False)
                self._attendre_puis_quitter(threading.Thread(target=self._tout_arreter, daemon=True))
                return
            if q.clickedButton() is not laisser:
                return
            self.journal.ecrire("Quitter : modules laissés en marche.")
        self._fin()

    def _tout_arreter(self):
        for m in reversed(self.g.modules):
            m.arreter()

    def _attendre_puis_quitter(self, fil):
        fil.start()

        def verifier():
            if fil.is_alive():
                QTimer.singleShot(200, verifier)
            else:
                self._fin()
        verifier()

    def _fin(self):
        if getattr(self, "_fini", False):
            return
        self._fini = True
        self.quitter_vraiment = True
        self.tray.hide()
        self.journal.ecrire("SuperHub fermé.")
        QApplication.quit()


class Journal:
    """Journal du hub : fichier %APPDATA%\\SuperHub\\journaux\\superhub_<date>.txt + lignes pour la fenêtre."""

    def __init__(self, dossier):
        os.makedirs(dossier, exist_ok=True)
        self.chemin = os.path.join(dossier, time.strftime("superhub_%Y%m%d_%H%M%S.txt"))
        self.lignes = []
        self._v = threading.Lock()

    def ecrire(self, texte):
        l = time.strftime("%H:%M:%S ") + texte
        with self._v:
            self.lignes.append(l)
            try:
                with open(self.chemin, "a", encoding="utf-8") as f:
                    f.write(l + "\n")
            except OSError:
                pass
