"""Switch (ex « pavjs super bridge », renommé le 2026-12-10) — X-Touch + Extender : prêtées à X-Touch – LV1 (« LV1 ») ou à X-Touch – QLC+
(« Lights »), bascule par SHIFT + DISPLAY. Depuis 0.5.0 (2026-12-10), le mode Lumière est une app à part (X-Touch –
QLC+, apps/xtouch-qlcplus) : les deux apps sont jointes de la même façon, par le relais netmidi (sb/mode_relais.py).

Plan, choix et résultats : PLAN.md. Lancement : lancer_switch.cmd (ou py -I switch.py).
Icône près de l'horloge : réglages, mode, état, quitter. Réglages dans switch.json (un par PC ; au 1er lancement,
repris de superbridge.json s'il est à côté). Le verrou du cœur garde son ancien nom : un ancien super bridge
lancé à côté est vu, et celui-ci ne prend pas les X-Touch.
Lancé par SuperHub (variable SUPERHUB_ETAT) : état envoyé au hub, arrêt propre sur son ordre (superhub_client.py, code commun).

  py -I switch.py [--config fichier.json] [--sans-icone] [--seconds N] [--attendre-verrou]
"""
import argparse
import os
import queue
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if getattr(sys, "frozen", False):                  # exe compilé (SuperHub) : réglages et journaux à côté de l'exe
    HERE = os.path.dirname(sys.executable)

from sb import cartes, config, verrou  # noqa: E402
import superhub_client  # noqa: E402  (code commun, rendu visible par sb)
from sb.coeur import Coeur, Unit  # noqa: E402
from sb.journal import log, ouvrir  # noqa: E402
from sb import liaison as L  # noqa: E402
from sb.mode_relais import ModeRelais, TOUCHES_LV1  # noqa: E402

VERSION = "0.6.2"                                # 0.6.2 : en réseau, faders rafraîchis seulement après des pertes vues ; 0.6.1 : en USB, plus de positions de faders renvoyées (bruit des moteurs toutes les 3 s) ; 0.3 : Lumière sur QLC+ ; 0.3.2 : saut de cue fiable ; 0.3.3-0.3.4 : SuperHub ; 0.3.5 : fenêtre devant ; 0.3.6 : bascule lente et sûre (gel, mains, recalcul, moteurs), garde moteur, moteurs rattrapés et rafraîchis ; 0.3.7 : compte à rebours de la bascule, aussi dans l'overlay de XTouch-LV1 (0.9.3) ; 0.3.8 : LED allumée tant qu'une touche assignée est appuyée ; 0.3.9 : réinitialisation (SHIFT + SMPTE/BEATS, action Resync) ; 0.4.0 : X-Touch en USB ou en réseau, au choix par surface ; 0.5.0 : Lumière = app X-Touch – QLC+ (relais 9311), bascule seulement vers une app présente, et automatique si l'app affichée s'arrête ; 0.6.0 : renommé Switch (switch.json, Switch.exe)
MUTEX_COEUR ="Local\\pavjs_superbridge_coeur"


def _via(etat):
    """« (USB) » ou « (12 ms) » après « connected »."""
    if etat.get("usb"):
        return " (USB)"
    lat = etat.get("latency_ms")
    return "" if lat is None else " (%.0f ms)" % lat


class App:
    def __init__(self, a):
        self.a = a
        self.chemin = a.config or os.path.join(HERE, config.FICHIER)
        self.cfg = config.charger(self.chemin)
        self.ui = queue.Queue()
        self.core = self.liaison = self.annonce = self.thread = None
        self.tray = None
        self.relancer = False
        self.t_fin = time.monotonic() + a.seconds if a.seconds else None

    # -- cœur ----------------------------------------------------------------------------------------------
    def demarrer_coeur(self):
        cfg = self.cfg
        t = time.monotonic() + (8 if self.a.attendre_verrou else 0)
        while not verrou.prendre(MUTEX_COEUR):
            if time.monotonic() > t:
                log("Un Switch ou un super bridge (cœur) tourne déjà sur ce PC : celui-ci ne prend pas les X-Touch.")
                return False
            time.sleep(0.3)
        if verrou.existe(verrou.ANCIEN_PONT):
            log("L'ancien pont (qlcplus/pont_xtouch.py) tourne sur ce PC : le fermer d'abord.")
            return False
        liste = cartes.lister()
        port = cfg["verrou"]["port"]
        cibles = [(b, port) for b in cartes.diffusions(liste)] + [("255.255.255.255", port)]
        cibles += [(p, port) for p in cfg["verrou"]["pairs"]]
        try:
            self.annonce = verrou.Annonce("coeur", port=port, cibles=cibles, log=log)
        except OSError as e:
            log("Annonces réseau impossibles (port UDP %d : %s) : vérification sur ce PC seulement." % (port, e))
        if self.annonce:
            self.annonce.start()
            autre = self.annonce.attendre(2.5)
            if autre:
                log("Un cœur tourne déjà sur %s (depuis %s) : celui-ci ne prend pas les X-Touch."
                    % (autre["host"], time.strftime("%H:%M:%S", time.localtime(autre["t0"]))))
                return False

        x = cfg["xtouch"]
        bind = cartes.ip_de(x["carte"], liste)
        if bind is None:
            log("Carte « %s » absente : route automatique de Windows." % x["carte"])
            bind = ""
        devices = [d for d in x["devices"] if d["actif"]]
        if not devices:
            log("Aucune X-Touch active dans les réglages.")
            return False
        for d in devices:
            if d.get("liaison", L.RESEAU) == L.USB:
                log("%s en USB (port %s)" % (d["name"], ("« %s »" % d["usb_port"]) if d.get("usb_port") else "trouvé tout seul"))
                continue
            via = bind or cartes.route_vers(d["ip"]) or "?"
            log("%s %s:%d (depuis %s)" % (d["name"], d["ip"], d["port"], via))
        self.liaison = L.construire(devices, bind_ip=bind, log=log)
        units = []
        for d in devices:
            u = Unit(d["name"], d["kind"])
            u.usb = d.get("liaison", L.RESEAU) == L.USB         # USB : ni rattrapage ni rafraîchissement des moteurs
            units.append(u)
        self.core = Coeur(units, self.liaison, log=log)
        extra = {"ext_a_gauche": x["ext_a_gauche"]}       # côté de l'Extender, pour la disposition des apps
        self.core.ajouter(ModeRelais("lumiere", "LIGHTS", "X-Touch - QLC+", cfg["lumiere"]["ip"], cfg["lumiere"]["port"],
                                     extra=extra, log=log))
        self.core.ajouter(ModeRelais("lv1", "LV1", "X-Touch - LV1", cfg["lv1"]["ip"], cfg["lv1"]["port"],
                                     touches=TOUCHES_LV1, extra=extra, log=log))
        self.core.actif = cfg["mode_depart"]
        fd = cfg["fenetre_devant"]
        if fd["actif"]:                                   # 0.3.5 : fenêtre LV1 / QLC+ au premier plan à la bascule
            import fenetres_win as fenetres               # code commun

            def devant(nom):
                if fd.get(nom):
                    threading.Thread(target=fenetres.montrer, args=(fd[nom], log), daemon=True).start()
            self.core.apres_bascule = devant
        self.thread = threading.Thread(target=self._run_core, daemon=True, name="coeur")
        self.thread.start()
        return True

    def _run_core(self):
        try:
            self.core.run()
        except Exception as e:                            # noqa: BLE001 — l'écrire, puis tout arrêter proprement
            log("ERREUR du cœur : %r" % e)
            import traceback
            log(traceback.format_exc())
            self.ui.put("quitter")

    def arreter_coeur(self):
        if self.core:
            self.core.arreter()
            self.thread.join(5)
        if self.annonce:
            self.annonce.stop()

    # -- SuperHub (contrat « mode hub » : superhub_client.py) ----------------------------------------------
    def _etat_hub(self):
        """(niveau, texte, détails) envoyés chaque seconde au hub quand il nous a lancés."""
        if not self.core:
            return "rouge", "X-Touch core not started (see the Switch log)", []
        st = self.liaison.status()
        details, en_ligne = [], 0
        for i, u in enumerate(self.core.units):
            up = i < len(st) and st[i]["up"]
            en_ligne += up
            details.append((u.name, ("connected" + _via(st[i])) if up
                           else "not connected"))
        lv1, lum = self.core.modes["lv1"], self.core.modes["lumiere"]
        details += [("LV1", lv1.etat()), ("Lights", lum.etat())]
        mode = "LV1" if self.core.actif == "lv1" else "Lights"
        n = len(self.core.units)
        tout = en_ligne == n and self.core.modes[self.core.actif].connecte    # (une seule app lancée : normal)
        return ("vert" if tout else "orange",
                "Mode %s · %d/%d surfaces connected" % (mode, en_ligne, n), details)

    # -- icône + fenêtre -----------------------------------------------------------------------------------
    def _etat_unit(self, i):
        def label():
            if not self.core:
                return None
            st = self.liaison.status()
            name = self.core.units[i].name
            if i >= len(st) or not st[i]["up"]:
                return "%s: not connected" % name
            return "%s: connected%s" % (name, _via(st[i]))
        return label

    def _menu(self):
        from tray import TrayIcon
        lv1 = lambda: ("Mode: LV1 (SHIFT + DISPLAY)" if self.core else None)          # noqa: E731
        lum = lambda: ("Mode: Lights (SHIFT + DISPLAY)" if self.core else None)       # noqa: E731
        resync = lambda: ("Resync X-Touch (SHIFT + SMPTE/BEATS)" if self.core else None)  # noqa: E731
        items = [("Settings...", lambda: self.ui.put("reglages")), None, (lv1, lambda: self._basculer("lv1")),
                 (lum, lambda: self._basculer("lumiere")), (resync, self._resync), None]
        n = len(self.core.units) if self.core else 0
        items += [(self._etat_unit(i), lambda: None) for i in range(n)]
        items += [(lambda: ("LV1: %s" % self.core.modes["lv1"].etat()) if self.core else "X-Touch core: off",
                   lambda: None),
                  (lambda: ("Lights: %s" % self.core.modes["lumiere"].etat()) if self.core else None, lambda: None),
                  None, ("Version %s" % VERSION, lambda: None), ("Quit", lambda: self.ui.put("quitter"))]
        checked = {lv1: lambda: self.core and self.core.actif == "lv1",
                   lum: lambda: self.core and self.core.actif == "lumiere"}
        self.tray = TrayIcon("Switch (X-Touch) %s" % VERSION, items, checked=checked).start()

    def _basculer(self, nom):
        if self.core:
            self.core.demander_bascule(nom)

    def _resync(self):
        if self.core:
            self.core.demander_resync()

    def _reglages(self):
        from sb.reglages import Fenetre
        Fenetre(self.root, self.cfg, cartes.lister(), self._enregistrer)

    def _enregistrer(self, cfg):
        config.enregistrer(self.chemin, cfg)
        log("Réglages enregistrés (%s) : redémarrage." % self.chemin)
        self.relancer = True
        self.ui.put("quitter")

    def _poll(self):
        try:
            while True:
                cmd = self.ui.get_nowait()
                if cmd == "reglages":
                    self._reglages()
                elif cmd == "quitter":
                    self.root.quit()
                    return
        except queue.Empty:
            pass
        if self.annonce and self.core and self.annonce.plus_ancien():
            a = self.annonce.plus_ancien()
            log("Un cœur plus ancien est apparu sur %s : celui-ci rend les X-Touch." % a["host"])
            if self.tray:
                self.tray.notify("Switch", "Another core runs on %s: this one stops." % a["host"])
            self.root.quit()
            return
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
        ok = not err and self.demarrer_coeur()
        # SuperHub : arrêt propre sur son ordre (comme Quit : écrans des X-Touch effacés) et état envoyé chaque seconde
        superhub_client.ecouter_arret("switch", lambda: self.ui.put("quitter"))
        self.hub = superhub_client.Rapporteur("switch")
        superhub_client.ecouter_actions("switch", {
            "lv1": ("X-Touch: mode LV1", lambda: self._basculer("lv1")),
            "lumiere": ("X-Touch: mode Lights", lambda: self._basculer("lumiere")),
            "resync": ("X-Touch: resync", self._resync)}, self.hub)
        self.hub.demarrer(self._etat_hub)
        if self.hub.actif:
            log("Lancé par SuperHub : état envoyé à %s:%d, pas d'icône (celle du hub)." % self.hub.cible)
        if not (self.a.sans_icone or superhub_client.lance_par_hub()):
            self._menu()
        if not ok and self.a.sans_icone:
            return 1
        self.root.after(100, self._poll)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            pass
        log("Arrêt.")
        self.hub.arreter()
        self.arreter_coeur()
        if self.tray:
            self.tray.stop()
        self.root.destroy()
        if self.relancer:
            args = [a for a in sys.argv[1:] if a != "--attendre-verrou"] + ["--attendre-verrou"]
            exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-I", os.path.abspath(__file__)]
            subprocess.Popen(exe + args)
        return 0


def aide_usb(port):
    """Programme d'aide USB (sb/usb_aide.py), lancé par Switch lui-même : ni icône, ni journal, ni verrou."""
    from sb import usb_aide
    try:
        return usb_aide.principal(port)
    except Exception:                                     # noqa: BLE001 — écrit à côté des journaux, pour comprendre
        import traceback
        try:
            os.makedirs(os.path.join(HERE, "journaux"), exist_ok=True)
            with open(os.path.join(HERE, "journaux", "usb_aide_erreur.txt"), "a", encoding="utf-8") as f:
                f.write("%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), traceback.format_exc()))
        except OSError:
            pass
        return 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--usb-aide":
        return aide_usb(int(sys.argv[2]))
    ap = argparse.ArgumentParser(description="Switch (X-Touch + Extender : X-Touch – QLC+ <-> X-Touch – LV1).")
    ap.add_argument("--config", help="fichier de réglages (défaut : switch.json à côté du script)")
    ap.add_argument("--sans-icone", action="store_true", help="pas d'icône près de l'horloge")
    ap.add_argument("--seconds", type=float, default=0, help="arrêt automatique après N s (essais)")
    ap.add_argument("--attendre-verrou", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    ouvrir(os.path.join(HERE, "journaux"))
    log("Switch %s - %s" % (VERSION, os.path.abspath(a.config or os.path.join(HERE, config.FICHIER))))
    try:
        return App(a).run()
    except ValueError as e:
        log(str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
