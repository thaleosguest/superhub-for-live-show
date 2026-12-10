"""Mémoires motorisées de la X-Touch (demande de Joseph du 2026-12-10) : la position des faders d'executors.

- **Enregistrer** (SAVE + F1-F8) : niveau de tous les faders d'executors de QLC+ (toutes les pages du frame EXEC,
  sinon ceux de la 1re page de la console), tels que X-Touch – QLC+ les connaît (vc.json + retours de QLC+).
- **Rappeler** (F1-F8) : chaque fader va en fondu à sa position mémorisée (``<id>|<valeur>`` vers QLC+) ; les
  moteurs de la X-Touch suivent. Rien n'est forcé : un fader touché pendant le fondu est laissé à la main. Comme
  une scène de console son ; la lumière façon grandMA (executors, pages, cue list et GO) ne change pas.
- Rangées par banks de 8 (``PAR_BANK``) dans un fichier JSON (``%APPDATA%\\SuperHub\\xtouch_qlcplus_memoires.json``
  par défaut : gardé si SuperHub est désinstallé). Un fader disparu de QLC+ depuis l'enregistrement est ignoré.
- **Fondu** : celui des réglages (``memoires`` / ``fondu``), ou le sien si on l'a réglé (F tenu + molette, comme le
  temps d'une cue sur grandMA) ; gardé quand la mémoire est réenregistrée.
"""
import json
import os
import time

PAR_BANK = 8
BANKS_MAX = 99
PAS_FONDU = 0.04                                    # s entre deux pas de fondu (25 par seconde)
FONDU_MAX = 60.0


def pas_fondu(t, sens):
    """Un cran de molette : 0,1 s jusqu'à 3 s, 0,5 s jusqu'à 10 s, puis 1 s."""
    if sens > 0:
        p = 0.1 if t < 3 - 1e-9 else 0.5 if t < 10 - 1e-9 else 1.0
    else:
        p = 0.1 if t <= 3 + 1e-9 else 0.5 if t <= 10 + 1e-9 else 1.0
    return max(0.0, min(FONDU_MAX, round(t + sens * p, 1)))


def fichier_defaut():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "SuperHub", "xtouch_qlcplus_memoires.json")


class Banque:
    """Les mémoires sur disque : {bank: {n°: {"faders": {id: 0-255}, "noms": {id: texte}, "date": texte}}}."""

    def __init__(self, chemin=None, log=None):
        self.chemin, self.log = chemin, log or (lambda *a: None)
        self.banks = {}
        if chemin:
            self._charger()

    def _charger(self):
        try:
            with open(self.chemin, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            self.log("Mémoires illisibles (%s) : %s — rien de chargé, fichier laissé tel quel" % (self.chemin, e))
            self.chemin = None                            # ne pas écraser un fichier qu'on n'a pas su lire
            return
        for b, mems in (data.get("banks") or {}).items():
            for n, m in (mems or {}).items():
                try:
                    faders = {int(i): max(0, min(255, int(v))) for i, v in (m.get("faders") or {}).items()}
                    noms = {int(i): str(t) for i, t in (m.get("noms") or {}).items()}
                    fondu = m.get("fondu")
                    fondu = None if fondu is None else max(0.0, min(FONDU_MAX, float(fondu)))
                    self.banks.setdefault(int(b), {})[int(n)] = {"faders": faders, "noms": noms, "fondu": fondu,
                                                                 "date": m.get("date", "")}
                except (TypeError, ValueError, AttributeError):
                    continue
        self.log("Mémoires : %d chargées (%s)" % (sum(len(m) for m in self.banks.values()), self.chemin))

    def _ecrire(self):
        if not self.chemin:
            return
        data = {"version": 2, "banks": {
            str(b): {str(n): {"date": m["date"], "fondu": m.get("fondu"), "faders": {str(i): v for i, v in sorted(m["faders"].items())},
                              "noms": {str(i): t for i, t in sorted(m["noms"].items())}}
                     for n, m in sorted(mems.items())}
            for b, mems in sorted(self.banks.items()) if mems}}
        try:
            os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
            tmp = self.chemin + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.chemin)
        except OSError as e:
            self.log("Mémoires PAS enregistrées sur disque (%s) : %s" % (self.chemin, e))

    def lire(self, bank, n):
        return self.banks.get(bank, {}).get(n)

    def poser(self, bank, n, faders, noms=None):
        ancien = self.lire(bank, n) or {}
        self.banks.setdefault(bank, {})[n] = {"faders": dict(faders), "noms": dict(noms or {}),
                                              "fondu": ancien.get("fondu"),
                                              "date": time.strftime("%Y-%m-%d %H:%M:%S")}
        self._ecrire()

    def poser_fondu(self, bank, n, fondu):
        m = self.lire(bank, n)
        if m is not None:
            m["fondu"] = fondu
            self._ecrire()

    def occupees(self, bank):
        return set(self.banks.get(bank, {}))

    def plus_loin(self, bank):
        """Une bank après ``bank`` contient-elle une mémoire ?"""
        return any(b > bank and m for b, m in self.banks.items())


class Memoires:
    """Enregistrer / rappeler. Le mode Lumière donne :
    ``faders()`` -> {id: (niveau 0-255, nom)} des executors connus ; ``regler(id, v)`` -> envoi vers QLC+ (débit
    limité par le mode, moteur suivi) ; ``sous_doigt(id)`` -> True si ce fader est touché."""

    def __init__(self, banque, faders, regler, sous_doigt, fondu=0.0, annoncer=None, log=None):
        self.banque, self.faders, self.regler, self.sous_doigt = banque, faders, regler, sous_doigt
        self.fondu_s = max(0.0, float(fondu))
        self.annoncer = annoncer or (lambda texte: None)
        self.log = log or (lambda *a: None)
        self.bank = 1
        self.dernier = None                               # (bank, n°) rappelée en dernier (LED)
        self.fondu = None                                 # (t0, durée, {id: (départ, arrivée)})
        self.lache = set()                                # faders touchés pendant le fondu : laissés à la main
        self.t_pas = 0.0
        self.change = True                                # l'affichage doit être refait

    def changer_bank(self, sens):
        b = max(1, min(BANKS_MAX, self.bank + sens))
        if b != self.bank:
            self.bank, self.change = b, True
            self.annoncer("BANK %d" % b)

    def fondu_de(self, bank, n):
        m = self.banque.lire(bank, n)
        return self.fondu_s if not m or m.get("fondu") is None else m["fondu"]

    def regler_fondu(self, n, sens):
        """F tenu + molette : fondu de cette mémoire (``sens`` = crans, signés)."""
        cle = (self.bank, n)
        if not self.banque.lire(*cle):
            self.annoncer("MEMORY %d.%d EMPTY - store it first" % cle)
            return
        t = self.fondu_de(*cle)
        for _ in range(min(abs(sens), 5)):
            t = pas_fondu(t, 1 if sens > 0 else -1)
        self.banque.poser_fondu(self.bank, n, t)
        self.annoncer("MEMORY %d.%d FADE %.1f s" % (cle + (t,)))

    def enregistrer(self, n):
        f = self.faders()
        if not f:
            self.annoncer("NOTHING TO STORE - no executor fader in QLC+")
            return
        self.banque.poser(self.bank, n, {i: v for i, (v, _) in f.items()}, {i: nom for i, (_, nom) in f.items()})
        self.dernier, self.change = (self.bank, n), True
        self.annoncer("STORED %d.%d (%d faders)" % (self.bank, n, len(f)))
        self.log("Mémoire %d.%d enregistrée : %d faders" % (self.bank, n, len(f)))

    def rappeler(self, n, now):
        cle = (self.bank, n)
        m = self.banque.lire(*cle)
        if not m or not m["faders"]:
            self.annoncer("MEMORY %d.%d EMPTY - SAVE + key to store" % cle)
            return
        actuels = self.faders()
        trajets = {i: (actuels[i][0], v) for i, v in m["faders"].items() if i in actuels}
        absents = len(m["faders"]) - len(trajets)
        if not trajets:
            self.annoncer("MEMORY %d.%d: its faders are gone from QLC+" % cle)
            return
        self.dernier, self.change, self.lache = cle, True, set()
        duree = self.fondu_de(*cle)
        self.fondu, self.t_pas = (now, duree, trajets), 0.0
        self.annoncer("RECALL %d.%d%s%s" % (cle + (" (fade %.1f s)" % duree if duree else "",
                                                   " - %d faders missing" % absents if absents else "")))
        self.log("Mémoire %d.%d rappelée : %d faders (%d absents)" % (cle + (len(trajets), absents)))
        self._pas(now)

    def arreter(self):
        """QLC+ perdu : le fondu en cours s'arrête là."""
        self.fondu = None

    def tick(self, now):
        if self.fondu is not None and now - self.t_pas >= PAS_FONDU:
            self._pas(now)

    def _pas(self, now):
        t0, duree, trajets = self.fondu
        k = 1.0 if duree <= 0 else min(1.0, (now - t0) / duree)
        self.t_pas = now
        for i, (dep, arr) in trajets.items():
            if i in self.lache or self.sous_doigt(i):
                self.lache.add(i)                         # pris à la main : le fondu le laisse
                continue
            self.regler(i, round(dep + (arr - dep) * k))
        if k >= 1.0:
            self.fondu = None
