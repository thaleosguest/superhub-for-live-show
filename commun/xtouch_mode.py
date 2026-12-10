"""Unités (X-Touch, Extender) et base des « modes » : ce qui occupe la surface.

Un mode écrit dans sa propre image (``xtouch_image.Image``), qu'il soit affiché ou non, et reçoit les gestes de la
surface quand il est affiché. Le cœur qui l'héberge (``core``) fournit :
- ``units`` (liste de ``Unit``) et ``actif`` (nom du mode affiché) ;
- ``ecrire(mode, unit, msg)`` (fil du cœur) et ``poster("out", nom, unit, msg)`` (autre fil).
Cœurs : celui de Switch (``sb/coeur.py``, seul maître des X-Touch) et l'hôte de X-Touch – QLC+ (``xq/hote.py``).
"""
from xtouch_image import Image, ID_EXT, ID_MAIN


class Unit:
    def __init__(self, name, kind):
        self.name, self.kind = name, kind                 # kind : "main" (X-Touch) ou "ext" (Extender)
        self.dev_id = ID_MAIN if kind == "main" else ID_EXT


class Mode:
    """Base des modes. Méthodes appelées sur le fil du cœur, sauf mention contraire."""
    nom, titre = "?", "?"

    def __init__(self):
        self.core, self.images = None, []

    def attacher(self, core):
        self.core = core
        self.images = [Image(u.dev_id) for u in core.units]

    def ecrire(self, unit, msg):
        """Message d'affichage vers l'unité ``unit`` (fil du cœur)."""
        self.core.ecrire(self, unit, bytes(msg))

    def ecrire_async(self, unit, msg):
        """Pareil, depuis un autre fil."""
        self.core.poster("out", self.nom, unit, bytes(msg))

    def demarrer(self):
        pass

    def arreter(self):
        pass

    def entree(self, unit, st, d1, d2, now):
        pass

    def tick(self, now):
        pass

    def visible(self, oui, now):
        pass

    def preparer(self, now):
        """Bascule vers ce mode : relire l'état de la source (sans rien envoyer à la LV1 / QLC+)."""

    def pret(self, now):
        """True quand le recalcul demandé par ``preparer`` est fait."""
        return True

    def disponible(self):
        """False quand l'app derrière ce mode n'est pas là : Switch ne bascule pas vers lui (choix de Joseph du
        2026-12-10 : une seule app X-Touch → SHIFT + DISPLAY ne fait rien)."""
        return True

    def assignee(self, unit, note):
        """True si la touche ``note`` sert dans ce mode : sa LED s'allume tant qu'elle est appuyée (0.3.8)."""
        return False

    def etat(self):
        return ""
