"""Journal : console + fichier ``journaux/xtouch-qlcplus_<date>_<heure>.txt`` (un par lancement)."""
import os
import sys
import threading
import time

_lock = threading.Lock()
_file = None

for _flux in (sys.stdout, sys.stderr):        # console Windows (cp1252) : ne jamais planter sur un accent
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def ouvrir(dossier):
    global _file
    try:
        os.makedirs(dossier, exist_ok=True)
        _file = open(os.path.join(dossier, time.strftime("xtouch-qlcplus_%Y%m%d_%H%M%S.txt")), "a",
                     encoding="utf-8", buffering=1)
    except OSError as e:
        print("Journal impossible : %s" % e)


def log(*a):
    line = " ".join([time.strftime("%H:%M:%S")] + [str(x) for x in a])
    with _lock:
        if sys.stdout:
            try:
                print(line, flush=True)
            except (OSError, ValueError):
                pass
        if _file:
            try:
                _file.write(line + "\n")
            except (OSError, ValueError):
                pass
