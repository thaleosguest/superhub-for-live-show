"""Cartes réseau de ce PC (IPv4) : liste pour la fenêtre de réglages, adresse d'une carte, adresses de diffusion."""
import ipaddress
import json
import socket
import subprocess
import sys

AUTO = "auto"


def lister():
    """[{"alias", "ip", "prefix"}] des cartes IPv4 actives (hors 127.x et 169.254.x)."""
    out = []
    if sys.platform == "win32":
        cmd = ("Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.AddressState -eq 'Preferred' } | "
               "Select-Object InterfaceAlias, IPAddress, PrefixLength | ConvertTo-Json -Compress")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                               capture_output=True, text=True, timeout=10, creationflags=0x08000000)
            data = json.loads(r.stdout or "[]")
            for d in data if isinstance(data, list) else [data]:
                out.append({"alias": d["InterfaceAlias"], "ip": d["IPAddress"], "prefix": int(d["PrefixLength"])})
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            out = []
    if not out:                                          # repli : adresses seules, sans nom de carte
        try:
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                out.append({"alias": ip, "ip": ip, "prefix": 24})
        except OSError:
            pass
    return [c for c in out if not c["ip"].startswith(("127.", "169.254."))]


def ip_de(carte, cartes=None):
    """Adresse locale de la carte ``carte`` (nom Windows, ex. « Tailscale ») ; "" = toutes (automatique)."""
    if not carte or carte == AUTO:
        return ""
    for c in cartes if cartes is not None else lister():
        if c["alias"] == carte or c["ip"] == carte:
            return c["ip"]
    return None                                          # carte choisie absente (Tailscale coupé...)


def diffusions(cartes):
    out = []
    for c in cartes:
        try:
            net = ipaddress.IPv4Network("%s/%d" % (c["ip"], c["prefix"]), strict=False)
        except ValueError:
            continue
        if net.prefixlen < 31:
            out.append(str(net.broadcast_address))
    return out


def route_vers(ip, port=9):
    """Adresse locale que Windows utiliserait pour joindre ``ip`` (rien n'est envoyé)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((ip, port))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
