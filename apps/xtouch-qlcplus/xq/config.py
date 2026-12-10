"""Réglages : ``xtouch_qlcplus.json`` à côté de l'app (un par PC, hors Git ; absent = valeurs par défaut).

Premier lancement sans réglages : QLC+ et le bandeau sont repris du super bridge (``superbridge.json`` à côté, où ils
étaient avant 2026-12-10), sans toucher à son fichier.
"""
import copy
import ipaddress
import json
import os

FICHIER = "xtouch_qlcplus.json"
DEFAUT = {
    "qlc": {"ip": "127.0.0.1", "port": 9999},       # accès web de QLC+ (lancé avec -w)
    "relais": {"port": 9311},                       # hôte du relais de Switch (netmidi.PORT_QLC)
    # bandeau « LIGHTS - DON'T TOUCH - 3… READY » en haut de la fenêtre de QLC+ pendant la bascule (xq/bandeau.py)
    "bandeau_ecran": True,
    "fenetre_qlc": "qlcplus5.exe",                  # exe de QLC+ : sa fenêtre porte le bandeau
    # mémoires motorisées de la X-Touch (xq/memoires.py) : fondu du rappel (s), fichier ("" = %APPDATA%\SuperHub)
    "memoires": {"fondu": 0.0, "fichier": ""},       # 0 s = net, comme une cue neuve sur grandMA
    # PLAY / REW / FF / STOP et molette : "memoires" (séquence de mémoires, façon grandMA) ou "cuelist" (QLC+)
    "transport": "memoires",
    "notif_ecran": True,                            # messages des mémoires aussi en bas à droite de l'écran du PC
}


def _fusion(base, ajout):
    for k, v in ajout.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fusion(base[k], v)
        elif k in base:
            base[k] = v
    return base


def _lire(chemin):
    with open(chemin, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def charger(chemin, ancien=None):
    """Réglages de ``chemin`` ; s'il n'existe pas, repris de ``ancien`` (superbridge.json) quand il existe."""
    cfg = copy.deepcopy(DEFAUT)
    try:
        _fusion(cfg, _lire(chemin))
        return cfg
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise ValueError("%s illisible : %s" % (chemin, e))
    if ancien:
        try:
            sb = _lire(ancien)
        except (OSError, ValueError):
            return cfg
        if isinstance(sb.get("qlc"), dict):
            _fusion(cfg["qlc"], sb["qlc"])
        if isinstance(sb.get("bandeau_ecran"), bool):
            cfg["bandeau_ecran"] = sb["bandeau_ecran"]
        exe = (sb.get("fenetre_devant") or {}).get("lumiere") if isinstance(sb.get("fenetre_devant"), dict) else None
        if isinstance(exe, str) and exe:
            cfg["fenetre_qlc"] = exe
    return cfg


def enregistrer(chemin, cfg):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def verifier(cfg):
    """Liste des erreurs lisibles (vide = bon)."""
    err = []
    try:
        ipaddress.IPv4Address(cfg["qlc"]["ip"])
    except ValueError:
        err.append("QLC+: invalid IP address « %s »" % cfg["qlc"]["ip"])
    for where, p in (("QLC+", cfg["qlc"]["port"]), ("Relay", cfg["relais"]["port"])):
        if not isinstance(p, int) or not 0 < p < 65536:
            err.append("%s: invalid port « %s »" % (where, p))
    m = cfg["memoires"]
    if not isinstance(m["fondu"], (int, float)) or not 0 <= m["fondu"] <= 60:
        err.append("Memories: invalid fade « %s » (0-60 s)" % m["fondu"])
    if cfg["transport"] not in ("memoires", "cuelist"):
        err.append("Transport: « %s » must be memoires or cuelist" % cfg["transport"])
    return err
