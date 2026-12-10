"""X-Touch – QLC+ — la X-Touch (+ Extender) en console lumière façon grandMA compact, sur QLC+ (accès web, -w).

Sortie du super bridge le 2026-12-10 (son mode Lumière, son bandeau sur QLC+) : la X-Touch arrive par Switch (relais
netmidi, TCP 9311), comme pour XTouch-LV1 sur 9310. Switch bascule de l'une à l'autre par SHIFT + DISPLAY.
Icône près de l'horloge : état, version, quitter. Réglages dans xtouch_qlcplus.json (un par PC).
Lancée par SuperHub (variable SUPERHUB_ETAT) : état envoyé au hub, arrêt propre sur son ordre (superhub_client.py).

  py -I xtouch_qlcplus.py [--config fichier.json] [--sans-icone] [--seconds N]
"""
import argparse
import ctypes
import os
import queue
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if getattr(sys, "frozen", False):                  # exe compilé (SuperHub) : réglages et journaux à côté de l'exe
    HERE = os.path.dirname(sys.executable)

import xq  # noqa: E402,F401  (rend visible le code commun)
import superhub_client  # noqa: E402
from xq import config, hote, memoires  # noqa: E402
from xq.journal import log, ouvrir  # noqa: E402
from xq.mode_lumiere import ModeLumiere  # noqa: E402
from xq.qlc import LienQlc  # noqa: E402

VERSION = "0.3.0"                                  # 0.3.0 : séquence de mémoires (PLAY = GO, REW = GO-…),
#                                                    messages aussi en bas à droite de l'écran du PC
#                                                    0.2.0 : mémoires et banks (F1-F8, SAVE, ◄ CHANNEL ►)
#                                                    0.1.0 : sortie du super bridge 0.4.0 (mode Lumière, bandeau)
ID_HUB = "xtouch-qlcplus"
MUTEX = "Local\\pavjs_xtouch_qlcplus"


def un_seul():
    """True si aucune autre X-Touch – QLC+ ne tourne sur ce PC (verrou gardé jusqu'à la fin du processus)."""
    if sys.platform != "win32":
        return True
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    un_seul.h = k.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183                 # ERROR_ALREADY_EXISTS


class App:
    def __init__(self, a):
        self.a = a
        self.chemin = a.config or os.path.join(HERE, config.FICHIER)
        ancien = os.path.join(os.path.dirname(HERE), "superbridge", "superbridge.json")   # à côté, une fois installée
        if not os.path.exists(ancien):                    # étape 4 : Switch (switch.json copié de superbridge.json)
            ancien = os.path.join(os.path.dirname(HERE), "switch", "switch.json")
        self.cfg = config.charger(self.chemin, ancien)
        if not os.path.exists(self.chemin):               # 1er lancement : réglages repris gardés (Switch ne les a plus)
            try:
                config.enregistrer(self.chemin, self.cfg)
                log("Réglages créés : %s" % self.chemin)
            except OSError as e:
                log("Réglages pas écrits (%s) : valeurs par défaut à chaque lancement." % e)
        self.ui = queue.Queue()
        self.hub = self.hote = self.mode = self.thread = self.tray = self.bandeau = self.notif = None
        self.t_fin = time.monotonic() + a.seconds if a.seconds else None

    def demarrer(self):
        cfg = self.cfg
        self.hub = hote.hub(cfg["relais"]["port"], log=log)
        m = cfg["memoires"]
        banque = memoires.Banque(m["fichier"] or memoires.fichier_defaut(), log=log)
        self.mode = ModeLumiere(lien=LienQlc(cfg["qlc"]["ip"], cfg["qlc"]["port"], log=log), log=log, banque=banque,
                                fondu=m["fondu"], transport=cfg["transport"])
        self.hote = hote.Hote(self.hub, log=log)
        self.hote.ajouter(self.mode)
        self.thread = threading.Thread(target=self._run, daemon=True, name="hote")
        self.thread.start()
        log("Attend Switch (X-Touch) sur TCP %d ; QLC+ %s:%d" % (cfg["relais"]["port"], cfg["qlc"]["ip"],
                                                               cfg["qlc"]["port"]))

    def _run(self):
        try:
            self.hote.run()
        except Exception as e:                            # noqa: BLE001 — l'écrire, puis tout arrêter proprement
            log("ERREUR de l'hôte : %r" % e)
            import traceback
            log(traceback.format_exc())
            self.ui.put("quitter")

    def arreter(self):
        if self.hote:
            self.hote.arreter()
            self.thread.join(5)
        if self.hub:
            self.hub.stop_flag = True

    # -- état (hub, icône) ---------------------------------------------------------------------------------
    def _switch(self):
        ip = self.hote.connecte if self.hote else None
        if ip:
            return "via Switch (%s)%s" % (ip, ", shown" if self.hote.actif == self.mode.nom else "")
        if self.hub and self.hub.error:
            return "relay port %d busy: %s" % (self.cfg["relais"]["port"], self.hub.error)
        return "waiting for Switch (TCP %d)" % self.cfg["relais"]["port"]

    def _etat_hub(self):
        if not self.hote:
            return "rouge", "not started (see the log)", []
        qlc, sw = self.mode.en_ligne, self.hote.connecte
        texte = "%s · X-Touch %s" % ("QLC+ online" if qlc else "waiting for QLC+",
                                     "shown" if sw and self.hote.actif == self.mode.nom else
                                     "hidden" if sw else "waiting for Switch")
        return ("vert" if qlc and sw else "orange", texte,
                [("QLC+", self.mode.etat()), ("X-Touch", self._switch())])

    def _menu(self):
        from tray import TrayIcon
        items = [(lambda: "QLC+: %s" % self.mode.etat() if self.mode else "QLC+: -", lambda: None),
                 (lambda: "X-Touch: %s" % self._switch(), lambda: None),
                 None, ("Version %s" % VERSION, lambda: None), ("Quit", lambda: self.ui.put("quitter"))]
        self.tray = TrayIcon("X-Touch - QLC+ %s" % VERSION, items).start()

    def _poll(self):
        try:
            while True:
                if self.ui.get_nowait() == "quitter":
                    self.root.quit()
                    return
        except queue.Empty:
            pass
        if self.bandeau and self.hote:
            try:
                self.bandeau.maj(self.hote.surface)
            except Exception as e:                        # noqa: BLE001 — jamais bloquant pour la surface
                log("Bandeau à l'écran : %r (coupé)" % e)
                self.bandeau = None
        if self.notif and self.mode:
            try:
                self.notif.maj(self.mode.notification(time.monotonic()))
            except Exception as e:                        # noqa: BLE001 — jamais bloquant pour la surface
                log("Notification à l'écran : %r (coupée)" % e)
                self.notif = None
        if self.t_fin and time.monotonic() > self.t_fin:
            self.root.quit()
            return
        self.root.after(50, self._poll)

    def run(self):
        import tkinter as tk
        err = config.verifier(self.cfg)
        if err:
            log("Réglages invalides : " + " ; ".join(err))
        self.root = tk.Tk()
        self.root.withdraw()
        if not err:
            self.demarrer()
        if not err and self.cfg["bandeau_ecran"]:         # bandeau sur QLC+ pendant la bascule vers la lumière
            from xq import bandeau
            import fenetres_win
            exe = self.cfg["fenetre_qlc"] or "qlcplus5.exe"
            try:
                self.bandeau = bandeau.BandeauEcran(self.root, lambda: fenetres_win.rect_de(exe), log=log)
            except Exception as e:                        # noqa: BLE001 — jamais bloquant pour la surface
                log("Bandeau à l'écran impossible : %r" % e)
        if not err and self.cfg["notif_ecran"]:           # messages des mémoires en bas à droite de l'écran
            from xq import notif
            import fenetres_win
            exe = self.cfg["fenetre_qlc"] or "qlcplus5.exe"
            try:
                self.notif = notif.NotifEcran(self.root, lambda: fenetres_win.rect_de(exe), log=log)
            except Exception as e:                        # noqa: BLE001 — jamais bloquant pour la surface
                log("Notification à l'écran impossible : %r" % e)
        superhub_client.ecouter_arret(ID_HUB, lambda: self.ui.put("quitter"))
        self.rapport = superhub_client.Rapporteur(ID_HUB)
        self.rapport.demarrer(self._etat_hub)
        if self.rapport.actif:
            log("Lancée par SuperHub : état envoyé à %s:%d, pas d'icône (celle du hub)." % self.rapport.cible)
        if not (self.a.sans_icone or superhub_client.lance_par_hub()):
            self._menu()
        if err and self.a.sans_icone:
            return 1
        self.root.after(100, self._poll)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            pass
        log("Arrêt.")
        self.rapport.arreter()
        self.arreter()
        if self.tray:
            self.tray.stop()
        self.root.destroy()
        return 0


def main():
    ap = argparse.ArgumentParser(description="X-Touch – QLC+ (X-Touch + Extender, par Switch, sur QLC+).")
    ap.add_argument("--config", help="fichier de réglages (défaut : %s à côté du script)" % config.FICHIER)
    ap.add_argument("--sans-icone", action="store_true", help="pas d'icône près de l'horloge")
    ap.add_argument("--seconds", type=float, default=0, help="arrêt automatique après N s (essais)")
    a = ap.parse_args()
    ouvrir(os.path.join(HERE, "journaux"))
    log("X-Touch - QLC+ %s - %s" % (VERSION, os.path.abspath(a.config or os.path.join(HERE, config.FICHIER))))
    if not un_seul():
        log("Une X-Touch - QLC+ tourne déjà sur ce PC : celle-ci s'arrête.")
        return 3
    try:
        return App(a).run()
    except ValueError as e:
        log(str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
