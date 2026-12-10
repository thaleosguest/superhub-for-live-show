"""Profils (Spectacle, Studio, Maison…) : un instantané de ce qui change d'un lieu à l'autre, rappelé en un clic.

Un profil garde :
- les modules actifs (cases « Enabled ») et les remplacements du hub (onglet Program) ;
- les réglages du super bridge (superbridge.json entier : X-Touch, carte réseau, XTouch-LV1, QLC+, pairs) ;
- dans pxr : adresse et port d'Arena, Push 2, écran, X-Touch (seulement ces lignes de config.yaml).
Rangés dans superhub.json (« profils »), le profil courant dans « profil ». Rien d'autre n'est touché.
"""
import copy
import os
import runpy

from . import yamlligne as Y

PXR = {"host": ("arena", "host"), "port": ("arena", "port"), "push": ("push2", "enabled"),
       "ecran": ("push2", "display"), "xtouch": ("mcu", 0, "enabled")}


def _pxr_chemin():
    return os.path.join(os.environ.get("APPDATA", ""), "push-xtouch-resolume", "config.yaml")


def _sb(gestionnaire):
    m = gestionnaire.par_id.get("superbridge")
    if not m:
        return None, None
    from . import modules as M
    dossier = m.d.get("cwd") or M.SB_SOURCES
    cmd = m.d.get("cmd") or []
    chemin = cmd[cmd.index("--config") + 1] if "--config" in cmd and cmd.index("--config") + 1 < len(cmd) \
        else os.path.join(dossier, "superbridge.json")
    try:
        return runpy.run_path(os.path.join(dossier, "sb", "config.py")), chemin
    except OSError:
        return None, None


def capturer(reglages, gestionnaire, chemin_pxr=None):
    """Instantané de l'état courant (pour « Save as profile »)."""
    p = {"actifs": {m.id: m.actif for m in gestionnaire.modules},
         "modules": {k: {c: v for c, v in o.items() if c != "actif"}
                     for k, o in copy.deepcopy(reglages.get("modules", {})).items()}}
    C, chemin = _sb(gestionnaire)
    if C:
        try:
            p["superbridge"] = C["charger"](chemin)
        except ValueError:
            pass
    try:
        with open(chemin_pxr or _pxr_chemin(), encoding="utf-8", newline="") as f:
            t = f.read()
        p["pxr"] = {k: Y.lire(t, chemin) for k, chemin in PXR.items()}
    except OSError:
        pass
    return p


def appliquer(profil, reglages, gestionnaire, chemin_pxr=None):
    """Rappelle un profil. Renvoie la liste des modules dont les réglages ont changé (à redémarrer s'ils tournent)."""
    from . import modules as M
    changes = set()
    over = {k: dict(v) for k, v in copy.deepcopy(profil.get("modules", {})).items()}
    for m in gestionnaire.modules:
        o = over.setdefault(m.id, {})
        o["actif"] = bool(profil.get("actifs", {}).get(m.id, m.actif))
        avant = (m.d.get("cmd"), m.d.get("cwd"), m.d.get("exe"))
        neuf = [d for d in M.definitions({"modules": over}) if d["id"] == m.id][0]
        for cle in ("cmd", "cwd", "exe", "actif", "journal", "role", "compagnon"):
            if cle in neuf:
                m.d[cle] = neuf[cle]
        if (m.d.get("cmd"), m.d.get("cwd"), m.d.get("exe")) != avant:
            changes.add(m.id)
    reglages["modules"] = over
    C, chemin = _sb(gestionnaire)
    if C and "superbridge" in profil:
        try:
            actuel = C["charger"](chemin)
        except ValueError:
            actuel = None
        if actuel != profil["superbridge"] and not C["verifier"](profil["superbridge"]):
            C["enregistrer"](chemin, profil["superbridge"])
            changes.add("superbridge")
    if "pxr" in profil:
        chemin = chemin_pxr or _pxr_chemin()
        try:
            with open(chemin, encoding="utf-8", newline="") as f:
                t0 = f.read()
            t = t0
            for k, v in profil["pxr"].items():
                if v is not None and k in PXR:
                    try:
                        t = Y.poser(t, PXR[k], v)
                    except KeyError:
                        pass
            if t != t0:
                with open(chemin, "w", encoding="utf-8", newline="") as f:
                    f.write(t)
                changes.add("pxr")
        except OSError:
            pass
    return sorted(changes)
