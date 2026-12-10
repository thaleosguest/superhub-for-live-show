"""Réglages du hub sur ce PC : %APPDATA%\\SuperHub\\superhub.json (modules actifs, démarrage auto, remplacements)."""
import json
import os

DOSSIER = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "SuperHub")
FICHIER = os.path.join(DOSSIER, "superhub.json")
DEFAUT = {"demarrage_auto": False, "modules": {}}


def defaut():
    return json.loads(json.dumps(DEFAUT))


def charger(chemin=FICHIER):
    try:
        with open(chemin, encoding="utf-8") as f:
            r = json.load(f)
    except FileNotFoundError:
        return defaut()
    for k, v in DEFAUT.items():
        r.setdefault(k, json.loads(json.dumps(v)))
    from . import modules
    avant = json.dumps(r, ensure_ascii=False, indent=2)
    if modules.migrer(r):                  # étape 4 (2026-12-10) : anciens ids des modules -> nouveaux
        copie = os.path.splitext(chemin)[0] + ".avant-0.2.0.json"
        if not os.path.exists(copie):      # l'original reste à côté, une fois
            with open(copie, "w", encoding="utf-8") as f:
                f.write(avant)
        enregistrer(r, chemin)
    return r


def enregistrer(reglages, chemin=FICHIER):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reglages, f, ensure_ascii=False, indent=2)
    os.replace(tmp, chemin)


def mettre_actif(reglages, mid, actif):
    reglages.setdefault("modules", {}).setdefault(mid, {})["actif"] = bool(actif)
