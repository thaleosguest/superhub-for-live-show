"""SuperHub for LV1/QLC+/ARENA : un hub qui lance, arrête et surveille les programmes du spectacle."""
import os as _os
import sys as _sys

APP_NAME = "SuperHub for LV1/QLC+/ARENA"
VERSION = "0.3.7"

# Depuis les sources : code commun du dépôt (dossier commun\, dont superhub_client). Compilé : déjà dans l'exe.
_COMMUN = _os.path.normpath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "commun"))
if _os.path.isdir(_COMMUN) and _COMMUN not in _sys.path:
    _sys.path.append(_COMMUN)
