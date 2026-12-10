"""Réglages : ``switch.json`` à côté de ``switch.py`` (un par PC, hors Git ; absent = valeurs par défaut).
Étape 4 (2026-12-10) : ``switch.json`` absent et ``superbridge.json`` (ancien nom) à côté : lu à sa place (copie
faite par ``enregistrer`` à la 1re écriture ; l'ancien fichier n'est jamais modifié ni supprimé).

« carte » = nom Windows de la carte réseau (ex. « Tailscale », « Ethernet ») ou « auto » (route de Windows).
0.4.0 : par surface, « liaison » = « reseau » (RTP-MIDI, ip / port) ou « usb » (branchée sur ce PC ; « usb_port » = bout du
nom du port MIDI Windows, vide = trouvé tout seul). Absent (anciens réglages) = réseau.
2026-12-10 (Switch) : « lv1 » / « lumiere » = hôtes du relais de XTouch-LV1 (9310) et de X-Touch – QLC+ (9311). QLC+
(« qlc ») et le bandeau sur QLC+ (« bandeau_ecran ») sont passés aux réglages de X-Touch – QLC+ (ignorés ici).
"""
import copy
import ipaddress
import json
import os

FICHIER = "switch.json"
ANCIEN = "superbridge.json"

DEFAUT = {
    "mode_depart": "lumiere",
    "xtouch": {
        "carte": "auto",
        "ext_a_gauche": True,
        "devices": [
            {"kind": "main", "name": "X-TOUCH", "ip": "192.168.1.101", "port": 5008, "actif": True,
             "liaison": "reseau", "usb_port": ""},
            {"kind": "ext", "name": "X-TOUCH-EXT", "ip": "192.168.1.102", "port": 5006, "actif": True,
             "liaison": "reseau", "usb_port": ""},
        ],
    },
    "lv1": {"ip": "127.0.0.1", "port": 9310},
    "lumiere": {"ip": "127.0.0.1", "port": 9311},
    "verrou": {"port": 9319, "pairs": []},
    # 0.3.5 : à chaque bascule, la fenêtre du mode au premier plan (exe du programme ; vide = rien pour ce mode)
    "fenetre_devant": {"actif": True, "lv1": "eMotion LV1.exe", "lumiere": "qlcplus5.exe"},
}


def _fusion(base, ajout):
    for k, v in ajout.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fusion(base[k], v)
        elif k in base:
            base[k] = v
    return base


def source(chemin):
    """Le fichier à lire : ``chemin``, ou l'ancien superbridge.json à côté si ``chemin`` (switch.json) n'existe pas."""
    if not os.path.exists(chemin) and os.path.basename(chemin).lower() == FICHIER:
        ancien = os.path.join(os.path.dirname(chemin), ANCIEN)
        if os.path.exists(ancien):
            return ancien
    return chemin


def charger(chemin):
    cfg = copy.deepcopy(DEFAUT)
    chemin = source(chemin)
    try:
        with open(chemin, "r", encoding="utf-8-sig") as f:
            _fusion(cfg, json.load(f))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise ValueError("%s illisible : %s" % (chemin, e))
    return cfg


def enregistrer(chemin, cfg):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def verifier(cfg):
    """Liste des erreurs lisibles (vide = bon)."""
    err = []

    def ip_ok(where, ip):
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            err.append("%s: invalid IP address « %s »" % (where, ip))

    def port_ok(where, p):
        if not isinstance(p, int) or not 0 < p < 65536:
            err.append("%s: invalid port « %s »" % (where, p))

    for d in cfg["xtouch"]["devices"]:
        liaison = d.get("liaison", "reseau")
        if liaison == "usb":
            continue                                      # ip / port gardés pour un retour au réseau, pas vérifiés
        if liaison != "reseau":
            err.append("%s: connection « %s » (network or usb)" % (d["name"], liaison))
            continue
        ip_ok(d["name"], d["ip"])
        port_ok(d["name"], d["port"])
    for k in ("lv1", "lumiere"):
        ip_ok(k.upper(), cfg[k]["ip"])
        port_ok(k.upper(), cfg[k]["port"])
    for ip in cfg["verrou"]["pairs"]:
        ip_ok("Peers", ip)
    if cfg["mode_depart"] not in ("lumiere", "lv1"):
        err.append("start mode: « %s »" % cfg["mode_depart"])
    return err
