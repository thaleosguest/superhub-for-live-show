"""X-Touch – QLC+ : la X-Touch (+ Extender) en console lumière façon grandMA compact, sur QLC+ (mode Lumière).

La X-Touch arrive par Switch (relais netmidi, TCP 9311), comme XTouch-LV1 sur 9310.

Depuis les sources, rend importable le code commun du dépôt (dossier ``commun`` : netmidi, xtouch_image, xtouch_mode,
fenetres_win, tray, superhub_client). Compilée, l'app a déjà ce code en elle (PyInstaller ``--paths``) : rien à faire.
"""
import os as _os
import sys as _sys

_COMMUN = _os.path.normpath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "..", "commun"))
if _os.path.isdir(_COMMUN) and _COMMUN not in _sys.path:
    _sys.path.append(_COMMUN)
