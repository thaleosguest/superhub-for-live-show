#!/usr/bin/env python3
"""Recherche des X-Touch branchées en Ethernet (0.9.1, demande de Joseph du 10/11/2026 : après l'installation de
Total Control 0.9 sur foh-pc-2, les X-Touch n'étaient pas vues : leur adresse n'était que dans le
``xtouch_rtpmidi.json`` d'un dossier d'essai).

Les X-Touch ne s'annoncent PAS sur le réseau (pas de mDNS / Bonjour : écoute de 8 s le 10/11, 16 appareils entendus,
pas elles). On les trouve donc ainsi :
1. un paquet UDP vide (port 9, « discard ») vers chaque adresse du /24 de chaque adresse privée du PC, pour que
   Windows apprenne les adresses matérielles (table ARP) ; 169.254 (SoundGrid) et Tailscale exclus ;
2. on garde les appareils **Behringer** (adresse matérielle 00:15:64, relevée sur les deux X-Touch de Joseph) ;
3. on leur envoie une invitation AppleMIDI (``IN``) sur les ports habituels ; la réponse ``OK`` donne le nom
   (« X-TOUCH », « X-TOUCH- » pour l'Extender) ; ``BY`` aussitôt pour fermer la session d'essai ;
4. le résultat va dans ``xtouch_rtpmidi.json`` (même format que ``rtpmidi.load_config``).

À ne lancer que quand les X-Touch ne sont PAS déjà en session avec le pont (une 2e invitation pourrait la perturber).

    py xtouch_discover.py            # cherche et affiche, n'écrit rien
    py xtouch_discover.py --ecrire   # cherche et écrit xtouch_rtpmidi.json à côté du script

Bibliothèque standard uniquement.
"""
import argparse
import json
import os
import random
import re
import socket
import subprocess
import sys
import time

import _commun  # noqa: F401  (code commun du dépôt, depuis les sources)
import rtpmidi

BEHRINGER_OUI = ("00:15:64",)        # Behringer (Music Tribe) : les deux X-Touch de Joseph (10/11/2026)
PORTS = (5004, 5006, 5008, 5010)     # ports de contrôle essayés (Joseph : X-Touch 5008, Extender 5006)
SWEEP_WAIT = 1.0                     # s laissées à Windows pour remplir la table ARP après le tour du réseau
REPLY_WAIT = 0.3                     # s d'attente d'une réponse à une invitation


def mac_norm(mac):
    """« 00-15-64-0a-0b-01 » -> « 00:15:64:0a:0b:01 »."""
    return mac.strip().lower().replace("-", ":")


def is_behringer(mac):
    return any(mac_norm(mac).startswith(p) for p in BEHRINGER_OUI)


def sweep_hosts(local_ips):
    """Adresses du /24 de chaque adresse locale privée (sauf 169.254 = réseau SoundGrid, sauf la machine elle-même)."""
    hosts = []
    for ip in sorted(set(local_ips)):
        if not rtpmidi.is_private(ip) or ip.startswith(("127.", "169.254.")):
            continue
        base = ip.rsplit(".", 1)[0]
        hosts += ["%s.%d" % (base, k) for k in range(1, 255) if "%s.%d" % (base, k) not in local_ips]
    return hosts


def sweep(hosts):
    """Un paquet UDP vide vers chaque adresse (port 9) : Windows résout les adresses matérielles (table ARP)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for h in hosts:
            try:
                s.sendto(b"", (h, 9))
            except OSError:
                pass
    finally:
        s.close()


def arp_table():
    """{ip: adresse matérielle} : table ARP de Windows (``arp -a``), ou /proc/net/arp sous Linux."""
    out = {}
    if sys.platform == "win32":
        try:
            txt = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=10,
                                 creationflags=0x08000000).stdout
        except (OSError, subprocess.SubprocessError):
            return out
    else:
        try:
            with open("/proc/net/arp") as f:
                txt = f.read()
        except OSError:
            return out
    return parse_arp(txt)


def parse_arp(txt):
    """Texte de ``arp -a`` (Windows, toutes langues) ou de /proc/net/arp -> {ip: adresse matérielle}."""
    out = {}
    for line in txt.splitlines():
        ip = re.search(r"\b(\d+\.\d+\.\d+\.\d+)\b", line)
        mac = re.search(r"\b([0-9a-fA-F]{2}(?:[-:][0-9a-fA-F]{2}){5})\b", line)
        if ip and mac:
            out[ip.group(1)] = mac_norm(mac.group(1))
    return out


def device_name(announced):
    """Nom envoyé par l'appareil -> nom de ``xtouch_rtpmidi.json`` reconnu par ``pick_ports`` (EXT = Extender)."""
    n = (announced or "").strip().upper()
    if "EXT" in n or n.endswith("-"):
        return "X-TOUCH-EXT"
    return "X-TOUCH"


def probe(ip, ports=PORTS, wait=REPLY_WAIT):
    """Invitation AppleMIDI sur chaque port : (port, nom annoncé) du premier ``OK``, ou None. ``BY`` aussitôt."""
    ssrc = random.getrandbits(32)
    for port in ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("", 0))
            s.settimeout(wait)
            token = random.getrandbits(32)
            s.sendto(rtpmidi.session_packet(b"IN", token, ssrc, rtpmidi.OUR_NAME), (ip, port))
            end = time.time() + wait
            while time.time() < end:
                try:
                    pk, src = s.recvfrom(2048)
                except (socket.timeout, ConnectionResetError):
                    break
                got = rtpmidi.parse_session(pk)
                if src[0] != ip or not got or got[0] not in (b"OK", b"NO") or got[1][0] != token:
                    continue
                if got[0] == b"OK":
                    s.sendto(rtpmidi.session_packet(b"BY", token, ssrc), (ip, port))
                    return port, got[1][2].decode("utf-8", "replace")
                break                                     # NO : refusé sur ce port
        except OSError:
            pass
        finally:
            s.close()
    return None


def discover(log=print, local_ips=None, arp=arp_table, do_sweep=sweep, prober=probe, wait=SWEEP_WAIT, skip=()):
    """X-Touch trouvées : [{"name", "ip", "port"}], X-Touch d'abord. ``skip`` : adresses à ne pas inviter (déjà en
    session avec le pont)."""
    if local_ips is None:
        import lv1_probe
        local_ips = set(lv1_probe.local_ipv4s())
    hosts = sweep_hosts(set(local_ips))
    if not hosts:
        log("  Recherche des X-Touch : pas de réseau local")
        return []
    do_sweep(hosts)
    time.sleep(wait)
    table = arp()
    cands = sorted((ip for ip, mac in table.items() if is_behringer(mac) and ip in hosts and ip not in skip),
                   key=lambda ip: tuple(int(x) for x in ip.split(".")))
    found = []
    for ip in cands:
        r = prober(ip)
        if r and "TOUCH" in r[1].upper():
            found.append({"name": device_name(r[1]), "ip": ip, "port": r[0]})
            log("  X-Touch trouvée : %s (%s) %s:%d" % (device_name(r[1]), r[1], ip, r[0]))
        elif r:
            log("  Appareil Behringer %s : %s, pas une X-Touch" % (ip, r[1]))
    if not found:
        log("  Recherche des X-Touch : aucune sur le réseau (%d appareil(s) Behringer vu(s))" % len(cands))
    names = [d["name"] for d in found]
    for k, d in enumerate(found):                         # deux appareils du même type : numérotés
        if names.count(d["name"]) > 1:
            d["name"] = "%s %d" % (d["name"], names[:k + 1].count(d["name"]))
    return sorted(found, key=lambda d: ("EXT" in d["name"], d["ip"]))


def save(devices, path):
    """Écrit ``xtouch_rtpmidi.json`` (fichier temporaire puis remplacement)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"devices": devices}, f, indent=1)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description="Recherche des X-Touch branchées en Ethernet (RTP-MIDI)")
    ap.add_argument("--ecrire", action="store_true", help="écrit %s à côté du script" % rtpmidi.CONFIG)
    a = ap.parse_args()
    found = discover()
    print(json.dumps({"devices": found}, indent=1))
    if a.ecrire and found:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), rtpmidi.CONFIG)
        save(found, path)
        print("Écrit : %s" % path)
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
