"""Test de la vérification des mises à jour de SuperHub (sans réseau) et de son bandeau (Qt offscreen)."""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from superhub import VERSION, majs  # noqa: E402

ok, pourquoi = True, []


def check(nom, cond, detail=None):
    global ok
    print("%-6s %s%s" % ("ok" if cond else "ÉCHEC", nom, "" if detail is None else "  %r" % (detail,)))
    if not cond:
        ok = False
        pourquoi.append(nom)


def rel(tag, **k):
    return dict({"tag_name": tag, "html_url": "https://example.invalid/%s" % tag}, **k)


check("numéros", majs.version_tuple("v0.3.10") == (0, 3, 10) and majs.version_tuple("0.3.1-a2") == ()
      and majs.version_tuple("") == ())
check("plus récente", majs.plus_recente(rel("v0.3.2"), "0.3.1") == ("0.3.2", "https://example.invalid/v0.3.2"))
check("10 > 9", majs.plus_recente(rel("v0.3.10"), "0.3.9") is not None)
check("même version : rien", majs.plus_recente(rel("v0.3.1"), "0.3.1") is None)
check("plus ancienne : rien", majs.plus_recente(rel("v0.2.0"), "0.3.1") is None)
check("préversion / brouillon : rien", majs.plus_recente(rel("v9.0.0", prerelease=True)) is None
      and majs.plus_recente(rel("v9.0.0", draft=True)) is None)
check("tag illisible : rien", majs.plus_recente(rel("latest")) is None)
check("page par défaut", majs.plus_recente({"tag_name": "v99.0.0"})[1] == majs.RELEASES_PAGE)


class FauxJournal:
    def __init__(self):
        self.lignes = []

    def ecrire(self, t):
        self.lignes.append(t)


j = FauxJournal()
v = majs.Verificateur(j, lire=lambda: rel("v99.0.0"))
check("vérificateur : trouvée et notée", v.verifier() == ("99.0.0", "https://example.invalid/v99.0.0")
      and v.dispo[0] == "99.0.0" and any("99.0.0" in l for l in j.lignes))


def panne():
    raise OSError("pas de réseau")


v.lire = panne
check("vérificateur : panne réseau sans perdre ce qui est trouvé", v.verifier() is None and v.dispo[0] == "99.0.0"
      and "pas de réseau" in j.lignes[-1])
v2 = majs.Verificateur(j, lire=lambda: rel("v" + VERSION))
check("vérificateur : à jour", v2.verifier() is None and v2.dispo is None)

# fenêtre (démo : pas de vérification réelle) : bandeau, bulle, menu
from PySide6.QtWidgets import QApplication  # noqa: E402
from superhub import config, modules as M  # noqa: E402
from superhub.fenetre import Fenetre, Journal  # noqa: E402

app = QApplication([])
tmp = tempfile.mkdtemp()
try:
    journal = Journal(os.path.join(tmp, "journaux"))
    reg = config.defaut()
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    g = M.Gestionnaire(M.definitions_demo(sys.executable, racine), tmp, journal.ecrire)
    fen = Fenetre(g, reg, os.path.join(tmp, "superhub.json"), journal, demo=True)
    check("démo : pas de vérification", fen.verif is None)
    bulles = []
    fen.notifier = bulles.append
    fen.maj()
    check("rien à signaler : bandeau caché", fen.bandeau_maj.isHidden() and bulles == [])
    fen.verif = majs.Verificateur(journal, lire=lambda: rel("v99.0.0"))
    fen.verif.verifier()
    fen.maj()
    fen.maj()
    check("nouvelle version : bandeau, une seule bulle", not fen.bandeau_maj.isHidden()
          and "99.0.0" in fen.texte_maj.text() and len(bulles) == 1, (fen.texte_maj.text(), bulles))
    fen._remplir_menu()
    check("menu : Download", any("Download SuperHub 99.0.0" in a.text() for a in fen.menu.actions()))
    ouverts = []
    from superhub import winproc  # noqa: E402
    vrai_ouvrir = winproc.ouvrir
    winproc.ouvrir = ouverts.append
    try:
        fen._ouvrir_maj()
    finally:
        winproc.ouvrir = vrai_ouvrir
    check("Download ouvre la page", ouverts == ["https://example.invalid/v99.0.0"])
    fen.tray.hide()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("OK" if ok else "ÉCHEC : " + ", ".join(pourquoi))
sys.exit(0 if ok else 1)
