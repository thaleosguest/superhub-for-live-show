"""Profils (Spectacle, Studio, Maison…) : un instantané de ce qui change d'un lieu à l'autre, rappelé en un clic.

Un profil garde :
- les modules actifs (cases « Enabled ») et les remplacements du hub (onglet Program) ;
- les réglages de Switch (switch.json entier : X-Touch, carte réseau, hôtes des apps, pairs) ;
- les réglages de X-Touch – QLC+ (xtouch_qlcplus.json : adresse de QLC+, bandeau) ; un profil d'avant 2026-12-10
  les a dans « switch » (ex « superbridge », « qlc », « bandeau_ecran ») : repris de là ;
- dans Push – Arena : adresse et port d'Arena, Push 2, écran, X-Touch (seulement ces lignes de config.yaml).
Rangés dans superhub.json (« profils »), le profil courant dans « profil ». Rien d'autre n'est touché.
Clés des profils d'avant l'étape 4 (superbridge, pxr, xtouch) : renommées au chargement (modules.migrer).
"""
import copy
import os
import runpy

from . import yamlligne as Y

PXR = {"host": ("arena", "host"), "port": ("arena", "port"), "push": ("push2", "enabled"),
       "ecran": ("push2", "display"), "xtouch": ("mcu", 0, "enabled")}


def _chemin_push_arena():
    from . import modules as M
    return M.config_push_arena()


def _cfg(gestionnaire, mid, code, fichier, sources):
    """(module de config de l'app, chemin de son fichier de réglages), ou (None, None)."""
    m = gestionnaire.par_id.get(mid)
    if not m:
        return None, None
    dossier = m.d.get("cwd") or sources
    cmd = m.d.get("cmd") or []
    chemin = cmd[cmd.index("--config") + 1] if "--config" in cmd and cmd.index("--config") + 1 < len(cmd) \
        else os.path.join(dossier, fichier)
    try:
        return runpy.run_path(os.path.join(dossier, *code)), chemin
    except OSError:
        return None, None


def _sb(gestionnaire):
    from . import modules as M
    return _cfg(gestionnaire, "switch", ("sb", "config.py"), "switch.json", M.SB_SOURCES)


def _xq(gestionnaire):
    from . import modules as M
    return _cfg(gestionnaire, "xtouch-qlcplus", ("xq", "config.py"), "xtouch_qlcplus.json", M.XQ_SOURCES)


def _complet(C, cfg):
    """Réglages d'un profil complétés par les valeurs par défaut de la version installée (clés ajoutées depuis)."""
    return C["_fusion"](copy.deepcopy(C["DEFAUT"]), copy.deepcopy(cfg))


def capturer(reglages, gestionnaire, chemin_push_arena=None):
    """Instantané de l'état courant (pour « Save as profile »)."""
    p = {"actifs": {m.id: m.actif for m in gestionnaire.modules},
         "modules": {k: {c: v for c, v in o.items() if c != "actif"}
                     for k, o in copy.deepcopy(reglages.get("modules", {})).items()}}
    for cle, (C, chemin) in (("switch", _sb(gestionnaire)), ("xtouch-qlcplus", _xq(gestionnaire))):
        if C:
            try:
                p[cle] = C["charger"](chemin)
            except ValueError:
                pass
    try:
        with open(chemin_push_arena or _chemin_push_arena(), encoding="utf-8", newline="") as f:
            t = f.read()
        p["push-arena"] = {k: Y.lire(t, chemin) for k, chemin in PXR.items()}
    except OSError:
        pass
    return p


def appliquer(profil, reglages, gestionnaire, chemin_push_arena=None):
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
    xq = profil.get("xtouch-qlcplus")
    ancien = profil.get("switch") or {}
    if xq is None and isinstance(ancien.get("qlc"), dict):  # profil d'avant X-Touch – QLC+ : QLC+ était au super bridge
        xq = {"qlc": ancien["qlc"]}
        if isinstance(ancien.get("bandeau_ecran"), bool):
            xq["bandeau_ecran"] = ancien["bandeau_ecran"]
    for mid, (C, chemin), voulu in (("switch", _sb(gestionnaire), profil.get("switch")),
                                    ("xtouch-qlcplus", _xq(gestionnaire), xq)):
        if not C or voulu is None:
            continue
        try:
            actuel = C["charger"](chemin)
        except ValueError:
            actuel = None
        voulu = _complet(C, voulu)
        if actuel != voulu and not C["verifier"](voulu):
            C["enregistrer"](chemin, voulu)
            changes.add(mid)
    if "push-arena" in profil:
        chemin = chemin_push_arena or _chemin_push_arena()
        try:
            with open(chemin, encoding="utf-8", newline="") as f:
                t0 = f.read()
            t = t0
            for k, v in profil["push-arena"].items():
                if v is not None and k in PXR:
                    try:
                        t = Y.poser(t, PXR[k], v)
                    except KeyError:
                        pass
            if t != t0:
                with open(chemin, "w", encoding="utf-8", newline="") as f:
                    f.write(t)
                changes.add("push-arena")
        except OSError:
            pass
    return sorted(changes)
