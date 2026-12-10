#!/usr/bin/env python3
"""SuperHub for LV1/QLC+/ARENA — lance, arrête et surveille les programmes du spectacle depuis une seule fenêtre.

    py hub.py              # demande les droits administrateur (X-Touch – LV1 et Gain Recall en ont besoin)
    py hub.py --demo       # faux modules, pour essayer la fenêtre sans matériel (pas d'admin, réglages non écrits)
    py hub.py --sans-admin # sans demander l'admin (X-Touch – LV1 et Gain Recall ne pourront pas démarrer)

Étape H1 : les 4 programmes sont lancés tels quels (exe installés, super bridge en sources).
"""
import argparse
import ctypes
import os
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)

from superhub import APP_NAME, VERSION, config, modules, winproc  # noqa: E402


def un_seul(nom):
    if not winproc.WIN:
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    un_seul.h = k32.CreateMutexW(None, False, nom)
    return ctypes.get_last_error() != 183


def main(argv=None):
    ap = argparse.ArgumentParser(description="%s %s" % (APP_NAME, VERSION))
    ap.add_argument("--demo", action="store_true", help="faux modules (essai de la fenêtre sans matériel)")
    ap.add_argument("--sans-admin", action="store_true", help="ne pas demander les droits administrateur")
    ap.add_argument("--apres-relance", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--config", default=config.FICHIER, help="fichier de réglages (défaut : %(default)s)")
    ap.add_argument("--secondes", type=float, default=0, help="quitter tout seul après N s (essais)")
    a = ap.parse_args(argv)

    if not (a.demo or a.sans_admin or a.apres_relance or winproc.est_admin()):
        script = [] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)]
        if winproc.relancer_en_admin(script + (argv if argv is not None else sys.argv[1:]) + ["--apres-relance"]):
            return 0                                       # la copie admin prend le relais

    from PySide6.QtWidgets import QApplication, QMessageBox
    from superhub.fenetre import Fenetre, Journal

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    if not un_seul("Local\\SuperHub_LiveShow" + ("_demo" if a.demo else "")):
        QMessageBox.information(None, "SuperHub", "SuperHub is already running (icon near the clock).")
        return 1

    journal = Journal(os.path.join(config.DOSSIER, "journaux"))
    reglages = config.defaut() if a.demo else config.charger(a.config)
    defs = modules.definitions_demo(sys.executable, ICI) if a.demo else modules.installes(modules.definitions(reglages))
    journal.ecrire("%s %s%s, admin : %s, réglages : %s" % (APP_NAME, VERSION, " (démo)" if a.demo else "",
                                                          "oui" if winproc.est_admin() else "non",
                                                          "aucun (démo)" if a.demo else a.config))
    from superhub.recepteur import Recepteur, PORT
    port = int(reglages.get("port_etat", PORT))
    try:
        recepteur = Recepteur(0 if a.demo else port, log=journal.ecrire)
    except OSError as e:                                   # port pris : un port libre, transmis aux modules
        recepteur = Recepteur(0, log=journal.ecrire)
        journal.ecrire("Port d'état %d pris (%s) : %d à la place." % (port, e, recepteur.port))
    g = modules.Gestionnaire(defs, os.path.join(config.DOSSIER, "journaux"), journal.ecrire, recepteur)
    g.rafraichir()

    def surveiller():
        while True:
            try:
                g.rafraichir()
            except Exception as e:                         # noqa: BLE001 — ne jamais arrêter la surveillance
                journal.ecrire("Surveillance : %r" % e)
            time.sleep(0.5)
    threading.Thread(target=surveiller, daemon=True, name="surveillance").start()

    fen = Fenetre(g, reglages, a.config, journal, demo=a.demo)
    ecran = app.primaryScreen().availableGeometry()            # assez haut pour les 5 cartes, sans dépasser l'écran
    fen.resize(min(860, ecran.width() - 40), min(1000, ecran.height() - 60))
    fen.show()
    if reglages.get("demarrage_auto"):
        g.demarrer_tous()
    if a.secondes:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(int(a.secondes * 1000), fen._fin)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
