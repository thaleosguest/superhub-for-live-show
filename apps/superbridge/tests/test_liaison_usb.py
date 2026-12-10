"""X-Touch en USB (0.4.0, demande de Joseph du 2026-12-08 : X-Touch branchées en USB sur un PC, le reste par le réseau).

Ports MIDI simulés : aucun vrai port MIDI n'est ouvert, aucun vrai réglage n'est lu ni écrit.

  py -I tests/test_liaison_usb.py
"""
import copy
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sb import config  # noqa: E402
from sb import liaison as L  # noqa: E402
from sb import usb_aide  # noqa: E402
from sb.coeur import Coeur, Unit  # noqa: E402
from mode_essai import Ecran  # noqa: E402

ok = True


def check(nom, cond):
    global ok
    print(("ok   " if cond else "ÉCHEC ") + nom)
    ok = ok and bool(cond)


class Windows:
    """Les ports MIDI de Windows, simulés : ``ports_out`` / ``ports_in`` = [(index, nom)], ``occupes`` = index refusés."""

    def __init__(self):
        self.ports_out = [(0, "Microsoft GS Wavetable Synth"), (1, "MIDIOUT2 (X-Touch)"), (2, "X-Touch-Ext"),
                          (3, "X-Touch")]
        self.ports_in = [(0, "MIDIIN2 (X-Touch)"), (1, "X-Touch-Ext"), (2, "X-Touch")]
        self.occupes, self.refus, self.ouverts, self.recu = set(), set(), {}, {}
        self.panne = set()                                # index dont l'envoi échoue (débranchée entre deux tours)
        self.entrees = {}                                 # index d'entrée -> (file, unité)

    # sortie (WinMidiOut)
    def list(self):
        return list(self.ports_out)

    def open(self, index):
        if index in self.occupes:
            raise OSError("ouverture du port %d impossible : erreur 4 (port déjà ouvert par une autre appli : la LV1 ?)"
                          % index)
        if index in self.refus:
            raise OSError("ouverture du port %d impossible : Undefined external error." % index)
        self.ouverts[index] = True
        self.recu.setdefault(index, [])
        return ("out", index)

    def close(self, h):
        self.ouverts.pop(h[1], None)

    def short(self, h, st, d1, d2=0):
        if h[1] in self.panne:
            raise OSError("envoi court : There is no driver installed on your system")
        self.recu[h[1]].append(bytes((st, d1, d2)))

    def long(self, h, data):
        if h[1] in self.panne:
            raise OSError("envoi SysEx : There is no driver installed on your system")
        self.recu[h[1]].append(bytes(data))

    # entrée (WinMidiIn)
    def fabrique(self, events):
        win = self

        class Entree:
            def list(self):
                return list(win.ports_in)

            def open(self, index, unit):
                win.entrees[index] = (events, unit)
                return ("in", index)

            def close(self, h):
                win.entrees.pop(h[1], None)
        return Entree()

    def appuyer(self, index_in, st, d1, d2):
        q, unit = self.entrees[index_in]
        q.put((unit, st, d1, d2, time.time()))


SILENCE = lambda *a: None  # noqa: E731

# -- règle des noms --------------------------------------------------------------------------------------------
w = Windows()
check("X-Touch : le port « X-Touch », pas « MIDIOUT2 (X-Touch) »", L.port_usb(w.ports_out, "main") == (3, "X-Touch"))
check("Extender : « X-Touch-Ext »", L.port_usb(w.ports_out, "ext") == (2, "X-Touch-Ext"))
check("entrée de la X-Touch : pas « MIDIIN2 »", L.port_usb(w.ports_in, "main") == (2, "X-Touch"))
check("nom donné dans les réglages", L.port_usb(w.ports_out, "main", "midiout2") == (1, "MIDIOUT2 (X-Touch)"))
check("XTOUCH sans tiret reconnu", L.port_usb([(5, "XTOUCH-EXT")], "ext") == (5, "XTOUCH-EXT"))
check("X-Touch Mini / Compact écartées", L.port_usb([(0, "X-TOUCH MINI"), (1, "X-Touch Compact")], "main") is None)

# -- deux surfaces en USB, programme d'aide (fil, ports simulés) et vrai cœur --------------------------------
class Aide:
    """« Processus » d'aide pour les essais : usb_aide.principal dans un fil, sur les ports simulés de ``win``."""

    def __init__(self, win, port, lances):
        self.win = win
        self.th = threading.Thread(target=usb_aide.principal, args=(port, win, win.fabrique), daemon=True)
        self.th.start()
        lances.append(self)

    def poll(self):
        return None if self.th.is_alive() else 0

    def kill(self):
        pass


def attendre(core, cond, secs=5.0):
    t = time.monotonic() + secs
    while time.monotonic() < t:
        core.step(timeout=0.005)
        if cond():
            return True
    return False


def rapide(li):
    li.PAUSE, li.ENTRE_ESSAIS, li.REGARD, li.DEMARRAGE = 0.1, 0.3, 0.05, 2.0
    return li


w = Windows()
branche = {"main": True, "ext": True}
presents = lambda: frozenset(x for k, x in (("main", "USB\\VID_1397&PID_00B1\\1"),  # noqa: E731
                                            ("ext", "USB\\VID_1397&PID_00B6\\2")) if branche[k])
lances, journal = [], []
devices = [{"kind": "main", "name": "X-TOUCH", "ip": "", "port": 0, "liaison": "usb"},
           {"kind": "ext", "name": "X-TOUCH-EXT", "ip": "", "port": 0, "liaison": "usb", "usb_port": ""}]
li = L.construire(devices, log=journal.append, lancer=lambda port: Aide(w, port, lances), presents=presents)
check("tout en USB : LiaisonUsb seule", isinstance(li, L.LiaisonUsb))
rapide(li)
core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], li, log=SILENCE)
core.ajouter(Ecran())
core.actif = "lumiere"
core.modes["lumiere"].demarrer()
core.modes["lumiere"].visible(True, time.monotonic())
check("les deux surfaces « up » par l'aide", attendre(core, lambda: core.up == [True, True]) and len(lances) == 1)
check("ports ouverts par leur nom", set(w.ouverts) == {2, 3} and set(w.entrees) == {1, 2})
check("écran de l'Extender envoyé en SysEx", attendre(core, lambda: any(m[0] == 0xF0 and b"EXEC 1" in m
                                                                        for m in w.recu[2])))
check("messages courts envoyés (LED, faders)", any(len(m) == 3 for m in w.recu[3]))
check("état : connectée, USB", [e["up"] for e in li.status()] == [True, True] and li.status()[0]["usb"] == "X-Touch")
avant = len(w.recu[2])
w.appuyer(1, 0xE1, 0x00, 0x50)                            # fader 2 de l'Extender bougé
check("entrée USB -> aide -> cœur -> mode (fader de l'Extender)", attendre(
    core, lambda: core.modes["lumiere"]._niveau(1) == round(0x50 * 128 * 255 / 16383)))
check("écho du fader renvoyé à l'Extender", attendre(core, lambda: bytes((0xE1, 0x00, 0x50)) in w.recu[2][avant:]))

# Extender débranchée : Windows le dit (présence), l'aide est relancée, l'Extender absente est écrite une fois
w.ports_out = [p for p in w.ports_out if p[1] != "X-Touch-Ext"]
w.ports_in = [p for p in w.ports_in if p[1] != "X-Touch-Ext"]
branche["ext"] = False
check("débranchement vu : surfaces refermées", attendre(core, lambda: core.up == [False, False], 2)
      and any("branchement USB changé" in t for t in journal))
check("aide relancée : la X-Touch revient, l'Extender non", attendre(core, lambda: core.up == [True, False])
      and len(lances) == 2 and not lances[0].poll() is None)
attendre(core, lambda: False, 1.0)
check("absence écrite une fois, pas de relance en boucle", sum("pas de port USB" in t for t in journal) == 1
      and len(lances) == 2)

# rebranchée (autre index, comme Windows le fait) -> relance -> « up » et image complète
w.ports_out.append((7, "X-Touch-Ext"))
w.ports_in.append((6, "X-Touch-Ext"))
branche["ext"] = True
check("Extender rebranchée : « up » sur le nouvel index", attendre(core, lambda: core.up == [True, True])
      and 7 in w.ouverts and 6 in w.entrees and len(lances) == 3)
check("image complète renvoyée", attendre(core, lambda: any(m[0] == 0xF0 and b"EXEC 1" in m for m in w.recu[7])))

# branchée mais ports MIDI pas encore prêts : quelques relances, puis ouverte
n0 = len(lances)
w.ports_out = [p for p in w.ports_out if p[1] != "X-Touch-Ext"]
w.ports_in = [p for p in w.ports_in if p[1] != "X-Touch-Ext"]
branche["ext"] = False
attendre(core, lambda: core.up == [True, False])
branche["ext"] = True                                     # USB vu, ports MIDI pas encore là
check("branchée sans ports : relance (essai 1/3)", attendre(core, lambda: any("essai 1/3" in t for t in journal)))
w.ports_out.append((8, "X-Touch-Ext"))
w.ports_in.append((9, "X-Touch-Ext"))
check("puis ouverte quand les ports arrivent", attendre(core, lambda: core.up == [True, True]) and len(lances) > n0 + 1)

# envoi refusé par Windows (débranchée entre deux regards) -> « P » -> relance
w.panne.add(3)
core.ecrire(core.modes["lumiere"], 0, bytes((0x90, 0x10, 0x7F)))
check("envoi refusé : perdue, relance", attendre(core, lambda: any("USB perdue (envoi court : There is no driver"
                                                                   in t for t in journal)))
w.panne.discard(3)
check("X-Touch revenue", attendre(core, lambda: core.up == [True, True]))

# port tenu par un autre programme : dit une fois, pas de relance en boucle
w.occupes.add(3)
branche["main"] = False
attendre(core, lambda: core.up[0] is False)
branche["main"] = True
attendre(core, lambda: False, 2.0)
check("port occupé : pas « up », dit une fois", core.up == [False, True]
      and sum("déjà ouvert par un autre programme" in t for t in journal) == 1)
w.occupes.clear()
branche["main"] = False
attendre(core, lambda: False, 0.3)
branche["main"] = True
check("port libéré : « up »", attendre(core, lambda: core.up == [True, True]))

# aide arrêtée net (plantage) -> relancée
n0 = len(lances)
li.sock.close()
check("aide arrêtée : relancée, surfaces revenues", attendre(core, lambda: len(lances) > n0 and core.up == [True, True]))

core.arreter()
li.fermer()
check("tout fermé à l'arrêt", attendre(core, lambda: not w.ouverts and not w.entrees, 2))

# -- vrai programme d'aide (superbridge.py --usb-aide), MIDI simulé dans l'aide ---------------------------------
journal = []
lv = rapide(L.LiaisonUsb([{"kind": "main", "name": "X-TOUCH"}, {"kind": "ext", "name": "X-TOUCH-EXT"}],
                         log=journal.append, presents=lambda: None, faux=True))
core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], lv, log=SILENCE)
core.ajouter(Ecran())
core.actif = "lumiere"
core.modes["lumiere"].demarrer()
core.modes["lumiere"].visible(True, time.monotonic())
check("vrai processus d'aide : les deux « up »", attendre(core, lambda: core.up == [True, True], 15))
vus, entree = [], core.entree
core.entree = lambda *a: (vus.append(a[:4]), entree(*a))
core.ecrire(core.modes["lumiere"], 0, bytes((0x90, 0x5E, 0x7F)))
check("aller-retour par le processus (écho du MIDI simulé)", attendre(core, lambda: (0, 0x90, 0x5E, 0x7F) in vus, 3))
proc = lv.proc
core.arreter()
lv.fermer()
check("processus d'aide fini à l'arrêt", proc.poll() is not None)

# -- mixte : X-Touch en réseau, Extender en USB ---------------------------------------------------------------
w = Windows()
lances = []
fausse = L.LiaisonFausse(1)
lu = rapide(L.LiaisonUsb([{"name": "X-TOUCH-EXT", "kind": "ext"}], log=SILENCE,
                         lancer=lambda port: Aide(w, port, lances), presents=lambda: None))
mix = L.LiaisonMixte([(fausse, [0]), (lu, [1])], ["X-TOUCH", "X-TOUCH-EXT"])
core = Coeur([Unit("X-TOUCH", "main"), Unit("X-TOUCH-EXT", "ext")], mix, log=SILENCE)
core.ajouter(Ecran())
core.actif = "lumiere"
core.modes["lumiere"].demarrer()
core.modes["lumiere"].visible(True, time.monotonic())
check("mixte : les deux « up »", attendre(core, lambda: core.up == [True, True]))
check("mixte : l'Extender reçoit sur l'USB, la X-Touch sur le réseau", attendre(
    core, lambda: set(w.ouverts) == {2} and any(m[:6] == bytes((0xF0, 0, 0, 0x66, 0x15, 0x12)) for m in w.recu[2]))
      and any(m[:6] == bytes((0xF0, 0, 0, 0x66, 0x14, 0x12)) for m in fausse.sent[0]))
w.appuyer(1, 0xE1, 0x00, 0x50)
check("mixte : entrée USB renumérotée (unité 1 du cœur)", attendre(
    core, lambda: core.modes["lumiere"]._niveau(1) == round(0x50 * 128 * 255 / 16383)))
st = mix.status()
check("mixte : état dans l'ordre des surfaces", [e["name"] for e in st] == ["X-TOUCH", "X-TOUCH-EXT"]
      and st[1].get("usb") and not st[0].get("usb"))
fausse.ok[0] = False
check("mixte : « down » renuméroté (unité 0)", attendre(core, lambda: core.up == [False, True]))
core.arreter()
mix.fermer()

# -- construire et réglages ------------------------------------------------------------------------------------
reseau = [{"kind": "main", "name": "X-TOUCH", "ip": "127.0.0.1", "port": 45108, "actif": True}]
check("anciens réglages (sans « liaison ») : réseau", isinstance(L.construire(reseau, log=SILENCE), L.LiaisonRtp))
melange = reseau + [{"kind": "ext", "name": "X-TOUCH-EXT", "ip": "", "port": 0, "liaison": "usb"}]
check("réseau + USB : LiaisonMixte", isinstance(L.construire(melange, log=SILENCE), L.LiaisonMixte))
cfg = copy.deepcopy(config.DEFAUT)
check("réglages par défaut : réseau, port auto", all(d["liaison"] == "reseau" and d["usb_port"] == ""
                                                     for d in cfg["xtouch"]["devices"]) and not config.verifier(cfg))
cfg["xtouch"]["devices"][1].update(liaison="usb", ip="", port="")
check("USB : adresse IP / port pas vérifiés", not config.verifier(cfg))
cfg["xtouch"]["devices"][1]["liaison"] = "bluetooth"
check("liaison inconnue refusée", config.verifier(cfg))

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
