"""Mise à jour de SuperHub : dernière release publiée sur GitHub plus récente que VERSION ? (0.3.2, étape 7 : les
apps ne vérifient plus chacune leur ancien dépôt, archivé ; c'est SuperHub qui les installe toutes.)

Rien n'est téléchargé ni installé : la fenêtre le signale (bandeau, bulle près de l'horloge, menu de l'icône) avec
le lien de la page de la release. Vérifié 10 s après le démarrage, puis une fois par jour.
"""
import json
import threading

from . import VERSION

RELEASES_API = "https://api.github.com/repos/thaleosguest/superhub-lv1-qlcplus-arena/releases/latest"
RELEASES_PAGE = "https://github.com/thaleosguest/superhub-lv1-qlcplus-arena/releases/latest"


def version_tuple(texte):
    """« v0.3.10 » -> (0, 3, 10) ; () si ce n'est pas un numéro de version."""
    morceaux = (texte or "").strip().lstrip("vV").split(".")
    return tuple(int(x) for x in morceaux) if morceaux and all(x.isdigit() for x in morceaux) else ()


def _lire_release():
    import urllib.request
    req = urllib.request.Request(RELEASES_API, headers={"User-Agent": "SuperHub/%s" % VERSION,
                                                        "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def plus_recente(release, version=VERSION):
    """(version, page) si ``release`` (réponse de l'API GitHub) est publiée et plus récente que ``version``, sinon
    None (brouillon, préversion, numéro illisible)."""
    tag = (release or {}).get("tag_name") or ""
    if release.get("draft") or release.get("prerelease") or not version_tuple(tag):
        return None
    if version_tuple(tag) <= version_tuple(version):
        return None
    return tag.lstrip("vV"), release.get("html_url") or RELEASES_PAGE


class Verificateur:
    """Fil de fond : ``dispo`` = (version, page) dès qu'une version plus récente est publiée. La fenêtre le lit à
    chaque rafraîchissement (pas d'appel Qt depuis ce fil)."""

    def __init__(self, journal=None, lire=None, attente=10, periode=24 * 3600):
        self.journal, self.lire = journal, lire or _lire_release
        self.attente, self.periode = attente, periode
        self.dispo = None
        self.stop = threading.Event()

    def verifier(self):
        try:
            trouve = plus_recente(self.lire())
        except Exception as e:                         # pas de réseau, GitHub injoignable : on réessaiera demain
            if self.journal:
                self.journal.ecrire("Vérification des mises à jour impossible : %s" % e)
            return None
        if trouve and trouve != self.dispo and self.journal:
            self.journal.ecrire("Mise à jour disponible : SuperHub %s (%s)." % trouve)
        self.dispo = trouve or self.dispo
        return trouve

    def _boucle(self):
        if self.stop.wait(self.attente):
            return
        while True:
            self.verifier()
            if self.stop.wait(self.periode):
                return

    def demarrer(self):
        threading.Thread(target=self._boucle, name="majs", daemon=True).start()
        return self
