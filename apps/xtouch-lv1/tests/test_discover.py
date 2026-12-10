"""Test : recherche des X-Touch en Ethernet (0.9.1) — adresses balayées, table ARP (Windows FR, Linux), appareils
Behringer seulement, invitation AppleMIDI à une fausse X-Touch (OK -> nom, BY aussitôt ; port fermé -> rien),
noms X-TOUCH / X-TOUCH-EXT, xtouch_rtpmidi.json écrit et relu, X-Touch déjà en session gardées et pas réinvitées,
attente des X-Touch avec recherche toutes les 30 s (trouvées -> redémarrage).

    py tests/test_discover.py .
"""
import argparse
import os
import socket
import sys
import tempfile
import time
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
import _commun  # noqa: E402,F401  (code commun du dépôt)
import rtpmidi
import xtouch_discover as XD
import xtouch_lv1_display as D
from fake_rtpmidi import FakeDevice

ok, why = True, []


def check(name, cond):
    global ok
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        ok = False
        why.append(name)


# ── adresses balayées
hosts = XD.sweep_hosts({"192.168.1.110", "100.100.10.40", "169.254.3.4", "127.0.0.1"})
check("balayage : /24 privé seulement, sans soi-même", len(hosts) == 253 and "192.168.1.110" not in hosts
      and hosts[0] == "192.168.1.1" and not any(h.startswith(("100.", "169.254", "127.")) for h in hosts))

# ── table ARP (relevés réels : arp -a de foh-pc-2 en français, /proc/net/arp)
win = """
Interface : 192.168.1.110 --- 0xb
  Adresse Internet      Adresse physique      Type
  192.168.1.1           a4-91-b1-22-33-44     dynamique
  192.168.1.101          00-15-64-0a-0b-01     dynamique
  192.168.1.102          00-15-64-0a-0b-02     dynamique
  192.168.1.255         ff-ff-ff-ff-ff-ff     statique
"""
lin = """IP address       HW type     Flags       HW address            Mask     Device
192.168.1.101     0x1         0x2         00:15:64:0a:0b:01     *        eth0
"""
t = XD.parse_arp(win)
check("arp -a (FR)", t.get("192.168.1.101") == "00:15:64:0a:0b:01" and t.get("192.168.1.1") == "a4:91:b1:22:33:44"
      and "192.168.1.110" not in t and len(t) == 4)
check("/proc/net/arp", XD.parse_arp(lin) == {"192.168.1.101": "00:15:64:0a:0b:01"})
check("Behringer", XD.is_behringer("00-15-64-0a-0b-02") and not XD.is_behringer("a4:91:b1:22:33:44"))
check("noms", XD.device_name("X-TOUCH") == "X-TOUCH" and XD.device_name("X-TOUCH-") == "X-TOUCH-EXT"
      and XD.device_name("X-Touch-Ext") == "X-TOUCH-EXT")


# ── invitation à une fausse X-Touch (boucle locale)
def free_even_port():
    for _ in range(50):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1] & ~1
        s.close()
        try:
            a, b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            a.bind(("127.0.0.1", p)), b.bind(("127.0.0.1", p + 1))
            a.close(), b.close()
            return p
        except OSError:
            continue
    raise SystemExit("pas de port libre")


p1 = free_even_port()
dev = FakeDevice(p1, b"X-TOUCH-")
dev.start()
closed = free_even_port()
r = XD.probe("127.0.0.1", ports=(closed, p1), wait=0.3)
time.sleep(0.1)
check("invitation : port fermé passé, OK + nom", r == (p1, "X-TOUCH-"))
check("BY aussitôt", dev.by == 1)
check("rien sur un port fermé", XD.probe("127.0.0.1", ports=(closed,), wait=0.2) is None)
dev.stop = True

# ── recherche complète (fausse table ARP, fausses réponses)
arp = {"192.168.77.38": "00:15:64:0a:0b:01", "192.168.77.39": "00:15:64:0a:0b:02",
       "192.168.77.17": "00:15:64:00:00:01", "192.168.77.10": "a4:91:b1:22:33:44", "10.0.0.5": "00:15:64:00:00:02"}
answers = {"192.168.77.38": (5008, "X-TOUCH"), "192.168.77.39": (5006, "X-TOUCH-"), "192.168.77.17": None}
invited, swept, logs = [], [], []


def prober(ip):
    invited.append(ip)
    return answers.get(ip)


found = XD.discover(log=logs.append, local_ips={"192.168.77.5"}, arp=lambda: arp, do_sweep=swept.extend,
                    prober=prober, wait=0)
check("balayé puis Behringer de ce réseau seulement", len(swept) == 253
      and sorted(invited) == ["192.168.77.17", "192.168.77.38", "192.168.77.39"])
check("X-Touch d'abord, Extender ensuite", found == [{"name": "X-TOUCH", "ip": "192.168.77.38", "port": 5008},
                                                     {"name": "X-TOUCH-EXT", "ip": "192.168.77.39", "port": 5006}])
invited.clear()
XD.discover(log=logs.append, local_ips={"192.168.77.5"}, arp=lambda: arp, do_sweep=lambda h: None, prober=prober,
            wait=0, skip={"192.168.77.38"})
check("déjà en session : pas réinvitée", "192.168.77.38" not in invited and "192.168.77.39" in invited)

# ── pont : fichier écrit, X-Touch gardées, attente avec recherche
tmp = tempfile.mkdtemp(prefix="disc_")
D.HERE = tmp
real = XD.discover
XD.discover = lambda log=print, skip=(): [d for d in found if d["ip"] not in skip]
devices = D.search_xtouch(log=logs.append)
check("xtouch_rtpmidi.json écrit et relu", rtpmidi.load_config(os.path.join(tmp, rtpmidi.CONFIG)) == found
      and devices == found)
keep = [found[0]]
check("menu : gardées + nouvelles", D.search_xtouch(skip={found[0]["ip"]}, keep=keep, log=logs.append) == found)
check("rien de nouveau : []", D.search_xtouch(skip={d["ip"] for d in found}, keep=found, log=logs.append) == [])
XD.discover = real

a = argparse.Namespace(main=None, ext=None, dry_run=False, rtpmidi=None, sans_recherche=False)
check("recherche auto : Windows seulement, pas avec --rtpmidi / --sans-recherche",
      D.auto_search_allowed(a) == (sys.platform == "win32")
      and not D.auto_search_allowed(argparse.Namespace(dry_run=False, rtpmidi="aucun", sans_recherche=False))
      and not D.auto_search_allowed(argparse.Namespace(dry_run=False, rtpmidi=None, sans_recherche=True)))


class NoPorts:
    def list(self):
        return []


restarts, calls = [], []
D.restart_self = lambda: restarts.append(1)
D.SEARCH_EVERY = 0.0
D.STOP.wait = lambda s: False                         # pas d'attente réelle (2 s) dans le test
res = D.open_units(NoPorts(), a, wait=True, search=lambda: (calls.append(1), len(calls) >= 2)[1])
check("attente : recherche répétée, trouvées -> redémarrage", res is None and calls == [1, 1] and restarts == [1])

print("OK" if ok else "ÉCHEC : " + ", ".join(why))
sys.exit(0 if ok else 1)
