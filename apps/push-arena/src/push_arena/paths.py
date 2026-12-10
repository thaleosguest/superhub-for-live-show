"""Emplacements de l'application installée.

- Programme : dossier de l'exe (dans SuperHub : modules\\push-arena), avec `defaults/` (config.yaml et
  mapping.yaml d'origine).
- Réglages et journaux de l'utilisateur : %APPDATA%\\push-arena (gardés lors des mises à jour).
- Renommée « Push – Arena » le 2026-12-10 (ex push-xtouch-resolume / paquet « pxr ») : au 1er lancement, config.yaml et
  mapping.yaml de l'ancien dossier %APPDATA%\\push-xtouch-resolume sont COPIÉS (l'ancien ne bouge pas). Le verrou
  garde l'ancien nom : une ancienne passerelle lancée à côté est vue (une seule sur le Push 2).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_ID = "push-arena"
APP_NAME = "Push – Arena"
ANCIEN_ID = "push-xtouch-resolume"
MUTEX = "Local\\push-xtouch-resolume"
CONFIG_FILES = ("config.yaml", "mapping.yaml")


def program_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]          # dépôt : src/push_arena/paths.py -> racine


def defaults_dir() -> Path:
    d = program_dir() / "defaults"
    return d if d.is_dir() else program_dir()           # en développement : config.yaml à la racine du dépôt


def user_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / APP_ID
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_dir() -> Path:
    d = user_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_user_config() -> list[str]:
    """Copie config.yaml / mapping.yaml dans le dossier de l'utilisateur s'ils n'y sont pas encore : ceux de
    l'ancien dossier (push-xtouch-resolume) s'ils existent, sinon ceux d'origine.
    Renvoie la liste des fichiers créés (jamais d'écrasement)."""
    created = []
    ancien = Path(os.environ.get("APPDATA") or str(Path.home())) / ANCIEN_ID
    for name in CONFIG_FILES:
        dst = user_dir() / name
        src = ancien / name if (ancien / name).exists() else defaults_dir() / name
        if not dst.exists() and src.exists():
            shutil.copy2(src, dst)
            created.append(name)
    hosts = user_dir() / "recent_hosts.json"                # adresses récentes d'Arena (étape 5 du 2026-12-10)
    if not hosts.exists() and (ancien / hosts.name).exists():
        shutil.copy2(ancien / hosts.name, hosts)
    return created
