"""Rend importable le code commun du dépôt (dossier ``commun`` : rtpmidi, netmidi, winmidi, tray, superhub_client)
quand l'app tourne depuis les sources. Compilée, l'app a déjà ce code en elle (PyInstaller ``--paths``) : rien à faire."""
import os
import sys

COMMUN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "commun"))
if os.path.isdir(COMMUN) and COMMUN not in sys.path:
    sys.path.append(COMMUN)
