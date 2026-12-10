"""Lecture / écriture de quelques valeurs d'un YAML « en blocs » SANS toucher au reste (commentaires, alignement).

Juste ce qu'il faut pour config.yaml de Push – Arena (sections, sous-clés, éléments de liste « - ») : pas de PyYAML dans le
hub, et un vrai YAML réécrit perdrait les commentaires de Joseph. Chemin = suite de clés (str) et d'index (int) :
``("arena", "host")``, ``("mcu", 0, "enabled")``.
"""
import re


def _analyse(ligne):
    """(indentation des clés, contenu, est un tiret) ou None pour une ligne vide / de commentaire."""
    t = ligne.rstrip("\r\n")
    if not t.strip() or t.lstrip().startswith("#"):
        return None
    m = re.match(r"^(\s*)(- )?(.*)$", t)
    ind = len(m.group(1))
    return (ind + 2 if m.group(2) else ind), m.group(3), bool(m.group(2)), ind


def _trouver(lignes, chemin):
    lo, hi, ind = 0, len(lignes), None
    for k, cle in enumerate(chemin):
        trouve = None
        if isinstance(cle, int):
            n, tiret = -1, None
            for i in range(lo, hi):
                a = _analyse(lignes[i])
                if a and a[2] and (tiret is None or a[3] == tiret):
                    tiret = a[3]
                    n += 1
                    if n == cle:
                        trouve = i
                        break
            if trouve is None:
                raise KeyError(chemin[:k + 1])
            fin = hi
            for j in range(trouve + 1, hi):
                a = _analyse(lignes[j])
                if a and (a[0] <= tiret or (a[2] and a[3] == tiret)):
                    fin = j
                    break
            lo, hi, ind = trouve, fin, tiret + 2
            continue
        for i in range(lo, hi):
            a = _analyse(lignes[i])
            if not a:
                continue
            if ind is None:
                ind = a[0]
            if a[0] == ind and re.match(r"%s\s*:" % re.escape(cle), a[1]):
                trouve = i
                break
        if trouve is None:
            raise KeyError(chemin[:k + 1])
        if k == len(chemin) - 1:
            return trouve
        fin = hi
        for j in range(trouve + 1, hi):
            a = _analyse(lignes[j])
            if a and a[0] <= ind:
                fin = j
                break
        lo, hi, ind = trouve + 1, fin, None
    raise KeyError(chemin)


_VALEUR = re.compile(r"^(\s*(?:- )?)([^:#]+?):(\s*)(.*?)(\s+#.*)?(\r?\n)?$")


def _scalaire(texte):
    t = texte.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"":
        return t[1:-1]
    if t.lower() in ("true", "yes", "on"):
        return True
    if t.lower() in ("false", "no", "off"):
        return False
    try:
        return int(t, 0)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        return t


def _texte(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    v = str(v)
    return v if re.fullmatch(r"[A-Za-z0-9._\-/]+", v) else "'%s'" % v.replace("'", "''")


def lire(texte, chemin, defaut=None):
    lignes = texte.splitlines(keepends=True)
    try:
        m = _VALEUR.match(lignes[_trouver(lignes, chemin)])
    except KeyError:
        return defaut
    return _scalaire(m.group(4)) if m and m.group(4) else defaut


def poser(texte, chemin, valeur):
    """Texte avec la valeur remplacée (commentaire de fin de ligne et alignement gardés). KeyError si absente."""
    lignes = texte.splitlines(keepends=True)
    i = _trouver(lignes, chemin)
    m = _VALEUR.match(lignes[i])
    if not m:
        raise KeyError(chemin)
    ancien, nouveau = m.group(4), _texte(valeur)
    com = m.group(5) or ""
    pad = m.group(3) or " "
    if com:                                                # garder la colonne du commentaire si possible
        com = " " * max(1, len(ancien) + len(com) - len(com.lstrip()) - len(nouveau)) + com.lstrip()
    lignes[i] = "%s%s:%s%s%s%s" % (m.group(1), m.group(2), pad, nouveau, com, m.group(6) or "")
    return "".join(lignes)
