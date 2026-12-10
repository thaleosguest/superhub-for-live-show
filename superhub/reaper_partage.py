"""PC de REAPER LV1 pour une LV1 sur un autre PC : mise en place en un clic, et retrait (demande de Joseph du
2026-12-09 : « rendre ça plus facile à mettre en place, tout en restant safe »).

« Set up » (SuperHub tourne en administrateur) :
- partage ``REAPER-LV1`` = SEULEMENT le sous-dossier ``exchange`` des scripts LV1 de REAPER (fichiers texte échangés
  avec XTouch-LV1) ; les scripts .lua, que REAPER exécute, ne sont jamais accessibles par le réseau ; accès
  « modification » pour le compte Windows choisi, personne d'autre ;
- pare-feu : UDP 8000 (OSC de REAPER) et TCP 445 (partage) ouverts aux SEULES adresses du PC de la LV1 ;
- REAPER : la surface OSC « XTouch-LV1 » renvoie vers la première de ces adresses (reaper.ini, REAPER fermé).
« Remove » défait tout (partage, règles, OSC remis sur 127.0.0.1).

Les commandes passent par ``lancer`` (remplaçable dans les tests) : ``net share`` et ``netsh advfirewall``.
"""
import ipaddress
import os
import re
import socket
import subprocess
import sys

from . import winproc

PARTAGE = "REAPER-LV1"
REGLE_OSC, REGLE_PARTAGE = "SuperHub REAPER LV1 (OSC 8000)", "SuperHub REAPER LV1 (share 445)"
ANCIEN_REAPER = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "REAPER LV1")   # de Total Control


def _reaper_installe():
    """VSC – REAPER de SuperHub installé (modules\\vsc-reaper, étape 5), sinon le REAPER LV1 de Total Control."""
    if getattr(sys, "frozen", False):
        d = os.path.join(os.path.dirname(sys.executable), "modules", "vsc-reaper")
        if os.path.exists(os.path.join(d, "reaper.exe")):
            return d
    return ANCIEN_REAPER


REAPER_LV1 = _reaper_installe()
LIGNE_SCR = re.compile(r'^SCR \d+ \d+ RS[0-9a-fA-F]+ "Custom: lv1_scenes\.lua" (.+)$')
LIGNE_OSC = re.compile(r'^(csurf_\d+=OSC "XTouch-LV1" \d+ \d+ )"([^"]*)"( .*)$')


def lancer(cmd):
    """(code, sortie) d'une commande, sans fenêtre."""
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                       creationflags=winproc.CREATE_NO_WINDOW if winproc.WIN else 0)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _lignes(chemin):
    with open(chemin, encoding="utf-8", errors="replace", newline="") as f:
        return f.read().replace("\r\n", "\n").split("\n")


def dossier_scripts(reaper_dir=REAPER_LV1):
    """Dossier où REAPER LV1 prend lv1_scenes.lua (reaper-kb.ini), ou None."""
    kb = os.path.join(reaper_dir, "reaper-kb.ini")
    if not os.path.exists(kb):
        return None
    for l in _lignes(kb):
        m = LIGNE_SCR.match(l)
        if m:
            chemin = m.group(1).strip().strip('"')
            return os.path.dirname(chemin)
    return None


def dossier_echange(reaper_dir=REAPER_LV1):
    d = dossier_scripts(reaper_dir)
    return os.path.join(d, "exchange") if d else None


def compte():
    """Compte Windows de cette session (DOMAINE\\nom) : celui qui aura accès au partage."""
    dom, nom = os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")
    return "%s\\%s" % (dom, nom) if dom else nom


def adresses(texte):
    """« 192.168.1.50, 100.64.0.10 » -> liste d'IPv4 valides (ordre gardé, sans doublon) ; ValueError sinon."""
    vues = []
    for morceau in re.split(r"[,;\s]+", texte or ""):
        if not morceau:
            continue
        ip = ipaddress.ip_address(morceau)            # ValueError si ce n'est pas une adresse
        if ip.version != 4 or ip.is_unspecified or ip.is_multicast:
            raise ValueError(morceau)
        if morceau not in vues:
            vues.append(morceau)
    return vues


def mes_adresses():
    """Adresses IPv4 de ce PC (réseau local, Tailscale…), pour les donner au PC de la LV1."""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    vues = []
    for info in infos:
        ip = info[4][0]
        if not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in vues:
            vues.append(ip)
    return vues


# ── REAPER : adresse de renvoi de la surface OSC ──────────────────────────────────────────────────────────────────
def osc_ip(reaper_dir=REAPER_LV1):
    ini = os.path.join(reaper_dir, "reaper.ini")
    if not os.path.exists(ini):
        return None
    for l in _lignes(ini):
        m = LIGNE_OSC.match(l)
        if m:
            return m.group(2)
    return None


def regler_osc(ip, reaper_dir=REAPER_LV1):
    """Adresse de renvoi de la surface OSC « XTouch-LV1 » dans reaper.ini (REAPER FERMÉ : il réécrit le fichier en
    quittant). Rend True si la ligne a été trouvée."""
    ini = os.path.join(reaper_dir, "reaper.ini")
    if not os.path.exists(ini):
        return False
    lignes, trouve = _lignes(ini), False
    for i, l in enumerate(lignes):
        m = LIGNE_OSC.match(l)
        if m:
            lignes[i] = '%s"%s"%s' % (m.group(1), ip, m.group(3))
            trouve = True
    if trouve:
        while lignes and lignes[-1] == "":
            lignes = lignes[:-1]
        with open(ini, "w", encoding="utf-8", newline="") as f:
            f.write("\r\n".join(lignes) + "\r\n")
    return trouve


# ── mise en place / retrait ───────────────────────────────────────────────────────────────────────────────────────
def _regle(nom, proto, port, ips, run):
    run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=%s" % nom])
    return run(["netsh", "advfirewall", "firewall", "add", "rule", "name=%s" % nom, "dir=in", "action=allow",
                "protocol=%s" % proto, "localport=%d" % port, "remoteip=%s" % ",".join(ips), "profile=any"])


def mettre_en_place(ips, qui=None, reaper_dir=REAPER_LV1, run=None):
    """Partage + pare-feu + OSC. Rend la liste des lignes du compte rendu ; lève RuntimeError au premier échec."""
    run = run or lancer
    ips = adresses(",".join(ips) if isinstance(ips, (list, tuple)) else ips)
    if not ips:
        raise RuntimeError("Enter the address of the LV1 PC.")
    ech = dossier_echange(reaper_dir)
    if not ech:
        raise RuntimeError("REAPER LV1 has no LV1 scripts (reinstall SuperHub with REAPER LV1 installed).")
    os.makedirs(ech, exist_ok=True)
    qui = qui or compte()
    fait = []
    run(["net", "share", PARTAGE, "/delete", "/y"])
    code, sortie = run(["net", "share", "%s=%s" % (PARTAGE, ech), "/GRANT:%s,CHANGE" % qui,
                        "/REMARK:LV1 exchange files (no scripts)"])
    if code != 0:
        raise RuntimeError("Share not created: %s" % sortie.strip())
    fait.append("Share \\\\%s\\%s: exchange folder only, only %s may change it" % (socket.gethostname(), PARTAGE, qui))
    for nom, proto, port in ((REGLE_OSC, "UDP", 8000), (REGLE_PARTAGE, "TCP", 445)):
        code, sortie = _regle(nom, proto, port, ips, run)
        if code != 0:
            raise RuntimeError("Firewall rule not added: %s" % sortie.strip())
    fait.append("Firewall: UDP 8000 and TCP 445 open to %s only" % ", ".join(ips))
    if regler_osc(ips[0], reaper_dir):
        fait.append("REAPER: OSC replies go to %s" % ips[0])
    else:
        fait.append("REAPER: no « XTouch-LV1 » OSC surface found (set its Device IP to %s by hand)" % ips[0])
    return fait


def retirer(reaper_dir=REAPER_LV1, run=None):
    run = run or lancer
    run(["net", "share", PARTAGE, "/delete", "/y"])
    for nom in (REGLE_OSC, REGLE_PARTAGE):
        run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=%s" % nom])
    regler_osc("127.0.0.1", reaper_dir)
    return ["Share, firewall rules removed; REAPER OSC back to 127.0.0.1"]


def etat(reaper_dir=REAPER_LV1, run=None):
    """{"partage": bool, "regles": bool, "osc": ip ou None, "retour": bool} : ce qui est en place (« retour » : règle
    UDP 9000 du PC de la LV1, posée par Connect)."""
    run = run or lancer

    def regle(n):
        return run(["netsh", "advfirewall", "firewall", "show", "rule", "name=%s" % n])[0] == 0
    code, _ = run(["net", "share", PARTAGE])
    return {"partage": code == 0, "regles": regle(REGLE_OSC) and regle(REGLE_PARTAGE), "osc": osc_ip(reaper_dir),
            "retour": regle(REGLE_RETOUR)}


# ── côté PC de la LV1 : « Connect » de la page XTouch-LV1 ─────────────────────────────────────────────────────────
REGLE_RETOUR = "SuperHub REAPER LV1 (OSC replies 9000)"


def chemin_partage(ip):
    return "\\\\" + ip + "\\" + PARTAGE


def ouvrir_retour(ip, run=None):
    """Pare-feu du PC de la LV1 : UDP 9000 (retours OSC de REAPER) ouvert au SEUL PC de REAPER."""
    run = run or lancer
    ip = adresses(ip)
    if len(ip) != 1:
        raise ValueError("one address")
    run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=%s" % REGLE_RETOUR])
    code, sortie = run(["netsh", "advfirewall", "firewall", "add", "rule", "name=%s" % REGLE_RETOUR, "dir=in",
                        "action=allow", "protocol=UDP", "localport=9000", "remoteip=%s" % ip[0], "profile=any"])
    if code != 0:
        raise RuntimeError("Firewall rule not added: %s" % sortie.strip())


def fermer_retour(run=None):
    """Retire la règle UDP 9000 du PC de la LV1 (retour en local)."""
    (run or lancer)(["netsh", "advfirewall", "firewall", "delete", "rule", "name=%s" % REGLE_RETOUR])
