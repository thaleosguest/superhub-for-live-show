"""pavjs super bridge : cœur X-Touch (bascule LV1 / Lumière), réglages, verrous.

Depuis les sources, rend importable le code commun du dépôt (dossier ``commun`` : rtpmidi, netmidi, winmidi, tray,
superhub_client). Compilé, le super bridge a déjà ce code en lui (PyInstaller ``--paths``) : rien à faire.
"""
import os as _os
import sys as _sys

_COMMUN = _os.path.normpath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "..", "commun"))
if _os.path.isdir(_COMMUN) and _COMMUN not in _sys.path:
    _sys.path.append(_COMMUN)
