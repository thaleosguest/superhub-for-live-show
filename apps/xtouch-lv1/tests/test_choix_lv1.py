"""Test : choix de la LV1 sur le réseau (0.8.1, deux LV1 vues chez Joseph le 02/11 : foh-pc-1 et foh-pc-2).

LV1 choisie si elle est là, sinon celle de ce PC, sinon une autre ; menu de l'icône. Sans réseau.
Usage : py tests/test_choix_lv1.py <dossier du dépôt>
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, sys.argv[1])
import lv1_finder as F                     # noqa: E402
import xtouch_lv1_display as D             # noqa: E402

ok = True


def check(what, cond):
    global ok
    print("%-45s %s" % (what, "ok" if cond else "ÉCHEC"))
    ok = ok and cond


ici = {"host": "foh-pc-1", "ipv4": ["192.168.1.120"], "source": "192.168.1.120", "local": True}
autre = {"host": "foh-pc-2", "ipv4": ["192.168.1.110"], "source": "192.168.1.110", "local": False}
check("auto : ce PC, même entendu en 2e", F.pick([autre, ici])["host"] == "foh-pc-1")
check("choix d'un autre PC", F.pick([ici, autre], "FOH-PC-2")["host"] == "foh-pc-2")
check("choix absent : ce PC", F.pick([ici, autre], "pc-absent")["host"] == "foh-pc-1")
check("pas de LV1 ici : l'autre", F.pick([autre])["host"] == "foh-pc-2")
check("aucune annonce", F.pick([]) is None)

path = os.path.join(tempfile.mkdtemp(), "xtouch_lv1_choix.json")
f = F.LV1Finder(path)
check("pas de choix au départ", f.choice is None)
f.set_choice("foh-pc-2")
check("choix relu", F.LV1Finder(path).choice == "foh-pc-2")
for e in (ici, autre):
    f.add({k: v for k, v in e.items() if k not in ("source", "local")}, e["source"])
f.seen["foh-pc-1"]["local"] = True                     # (l'adresse de test n'est pas forcément celle de ce PC)
f.seen["foh-pc-2"]["local"] = False       # (lancé SUR foh-pc-2, le 10/11 : son nom et son adresse étaient vus « ce PC »)


class Link:
    current = autre


rows = D.lv1_menu(f, Link())
print(rows)
check("menu : automatique d'abord", rows[0][0] is None)
check("menu : ce PC avant l'autre", [r[0] for r in rows[1:]] == ["foh-pc-1", "foh-pc-2"])
check("menu : LV1 connectée marquée", rows[2][1].endswith("connectée"))
f.set_choice("pc-absent")
check("menu : choix absent listé", D.lv1_menu(f, Link())[-1] == ("pc-absent", "LV1 de pc-absent (absente)"))
f.seen["foh-pc-2"]["t"] = time.time() - F.SEEN_S - 1
check("annonce trop ancienne oubliée", [e["host"] for e in f.entries()] == ["foh-pc-1"])

print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
