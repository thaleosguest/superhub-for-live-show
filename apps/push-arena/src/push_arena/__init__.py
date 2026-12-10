"""Push – Arena (ex push-xtouch-resolume) : passerelle Resolume Arena <-> Ableton Push 2 / Behringer X-Touch (MCU)."""
import os as _os
import sys as _sys

__version__ = "0.2.4"

# Depuis les sources : code commun du dépôt SuperHub (dossier commun\, dont superhub_client). Compilé : déjà dedans.
_COMMUN = _os.path.normpath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "..", "..",
                                          "commun"))
if _os.path.isdir(_COMMUN) and _COMMUN not in _sys.path:
    _sys.path.append(_COMMUN)
