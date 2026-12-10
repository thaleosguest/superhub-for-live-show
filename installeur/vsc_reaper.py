"""VSC – REAPER dans l'installeur de SuperHub (étape 5, 2026-12-10) : ce que faisait l'installeur Total Control for LV1
(apps\\xtouch-lv1\\installer.py, retiré), plus la reprise du REAPER LV1 qu'il avait installé.

- REAPER portable dans ``<SuperHub>\\modules\\vsc-reaper`` :
  * déjà là : rien de réinstallé (réglages, boutons et licence de l'utilisateur gardés) ;
  * REAPER LV1 de Total Control présent (``Programs\\REAPER LV1``) : COPIÉ (choix de Joseph « b »), chemins de l'ancien
    dossier remplacés dans ses fichiers de réglages ; l'ancien dossier ne bouge pas (sauvegarde) ;
  * sinon : REAPER %s TÉLÉCHARGÉ sur reaper.fm (sa licence ne permet pas de le redistribuer), empreinte SHA-256 et
    signature Authenticode de Cockos vérifiées, installé en portable (/S /PORTABLE /D=), puis réglé façon Tracks Live
    (scripts LV1 déclarés et lancés au démarrage, vumètres en haut, surface OSC 8000 -> 9000, projets dans
    Documents\\VSC-REAPER Projects, pas de plugins, carte son et liste des plugins reprises du REAPER habituel).
- Scripts LV1 : dans le dossier ``reaper`` de X-Touch – LV1 (il y échange ses fichiers avec eux) ; noms ``lv1_*.lua``
  gardés (choix de Joseph « a » : identifiants des boutons et raccourcis de REAPER).
- REAPER doit être fermé : il réécrit reaper.ini / reaper-kb.ini en quittant.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

REAPER_VERSION = "7.82"
REAPER_URL = "https://www.reaper.fm/files/7.x/reaper782_x64-install.exe"
REAPER_SHA256 = "ae86dd8396673318a85275175dc8c1c9b0b8e090bf305f9cec920358e9d1e18f"
TEMPLATE = "LV1 Multitrack.RPP"
SCRIPTS = ["lv1_scenes.lua", "lv1_sync_tracks.lua", "lv1_meter_bridge.lua"]        # actions déclarées
STARTUP = ["lv1_scenes.lua", "lv1_meter_bridge.lua"]                              # lancées avec REAPER
BEGIN, END = "-- XTouch-LV1 begin (installer, do not edit)", "-- XTouch-LV1 end"   # même bloc que Total Control
ICONE = "reaper_lv1.ico"
PROJETS = "VSC-REAPER Projects"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
__doc__ = __doc__ % REAPER_VERSION


def read_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        lines = f.read().replace("\r\n", "\n").split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def write_lines(path, lines):
    while lines and lines[-1] == "":
        lines.pop()
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")


def ini_set(lines, section, key, value):
    """Fixe key=value dans [section] (nom de section sans tenir compte de la casse ; créée au besoin)."""
    head = None
    for i, l in enumerate(lines):
        if l.strip().lower() == "[%s]" % section.lower():
            head = i
            break
    if head is None:
        lines += ["[%s]" % section, "%s=%s" % (key, value)]
        return
    end = next((j for j in range(head + 1, len(lines)) if lines[j].startswith("[")), len(lines))
    for j in range(head + 1, end):
        if lines[j].split("=", 1)[0] == key:
            lines[j] = "%s=%s" % (key, value)
            return
    while end > head + 1 and not lines[end - 1].strip():
        end -= 1
    lines.insert(end, "%s=%s" % (key, value))


def ini_section(lines, section):
    out, inside = [], False
    for l in lines:
        if l.startswith("["):
            inside = l.strip().lower() == "[%s]" % section.lower()
        elif inside and "=" in l:
            out.append(l)
    return out


def command_id(path):
    return "RS" + hashlib.sha1(path.lower().encode("utf-8")).hexdigest()


def reaper_actions(rdir, scripts_dir, journal, remove=False):
    """Scripts LV1 déclarés dans reaper-kb.ini de ``rdir`` (anciennes lignes lv1_*.lua remplacées)."""
    kb = os.path.join(rdir, "reaper-kb.ini")
    lines = [l for l in read_lines(kb) if not re.search(r'"Custom: lv1_[a-z_]+\.lua"', l)]
    ids = {}
    if not remove:
        for s in SCRIPTS:
            path = os.path.join(scripts_dir, s)
            ids[s] = command_id(path)
            lines.append('SCR 4 0 %s "Custom: %s" %s' % (ids[s], s, ('"%s"' % path) if " " in path else path))
    if lines or os.path.exists(kb):
        write_lines(kb, lines)
    journal("REAPER actions removed" if remove else "REAPER actions registered: " + ", ".join(SCRIPTS))
    return ids


def reaper_startup(rdir, ids, journal, remove=False, firstrun=None):
    path = os.path.join(rdir, "Scripts", "__startup.lua")
    lines, skip = [], False
    for l in read_lines(path):
        if l == BEGIN:
            skip = True
        elif l == END and skip:
            skip = False
        elif not skip:
            lines.append(l)
    if not remove:
        lines += [BEGIN]
        if firstrun:
            lines.append("dofile([[%s]])" % firstrun)
        for s in STARTUP:
            lines.append('do local c = reaper.NamedCommandLookup("_%s") if c ~= 0 then reaper.Main_OnCommand(c, 0) end'
                         ' end  -- %s' % (ids[s], s))
        lines += [END]
    if any(l.strip() for l in lines):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_lines(path, lines)
    elif os.path.exists(path):
        os.remove(path)
    journal("REAPER startup: removed" if remove else "REAPER startup: scenes link + meter bridge start with REAPER")


def reaper_osc(lines, journal):
    """Surface OSC du transport X-Touch (réception 8000, envoi 127.0.0.1:9000) si aucune n'écoute sur 8000."""
    surf = [l for l in ini_section(lines, "reaper") if re.match(r"csurf_\d+=", l)]
    if any(l.split("=", 1)[1].startswith("OSC ") and " 8000 " in l for l in surf):
        journal("REAPER OSC (port 8000): already configured")
        return
    n = len(surf)
    ini_set(lines, "reaper", "csurf_%d" % n, 'OSC "XTouch-LV1" 3 8000 "127.0.0.1" 9000 1024 10 ""')
    ini_set(lines, "reaper", "csurf_cnt", str(n + 1))
    journal("REAPER OSC surface added (receive 8000, send 127.0.0.1:9000)")


def documents_dir():
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:     # CSIDL_PERSONAL
            return buf.value
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def telecharger(dest, journal, setup=None):
    """Installeur officiel de REAPER : téléchargé sur reaper.fm (ou ``setup`` local), empreinte et signature vérifiées."""
    if setup:
        setup = os.path.abspath(setup)
    else:
        import urllib.request
        setup = os.path.join(dest, "reaper_setup.exe")
        journal("Downloading REAPER %s from reaper.fm…" % REAPER_VERSION)
        req = urllib.request.Request(REAPER_URL, headers={"User-Agent": "SuperHub-Setup"})
        with urllib.request.urlopen(req, timeout=60) as r, open(setup, "wb") as f:
            total, got, step = int(r.headers.get("Content-Length") or 0), 0, 25
            while True:
                block = r.read(1 << 16)
                if not block:
                    break
                f.write(block)
                got += len(block)
                if total and got * 100 // total >= step:
                    journal("Downloading REAPER %s… %d %%" % (REAPER_VERSION, step))
                    step += 25
    h = hashlib.sha256()
    with open(setup, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != REAPER_SHA256:
        raise RuntimeError("REAPER installer: unexpected file (checksum), installation stopped")
    if sys.platform == "win32":
        ps = ("$s=Get-AuthenticodeSignature -LiteralPath '%s';"
              "if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*Cockos Incorporated*'){'ok'}"
              % setup.replace("'", "''"))
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             creationflags=NO_WINDOW).stdout
        if "ok" not in out:
            raise RuntimeError("REAPER installer: invalid Cockos signature, installation stopped")
    journal("REAPER installer verified (checksum + Cockos signature)")
    return setup


def installer_binaires(rdir, journal, setup=None):
    """REAPER portable dans ``rdir`` (/S /PORTABLE /D=)."""
    rdir = os.path.normpath(os.path.abspath(rdir))         # /D= de NSIS : chemin complet, barres Windows
    os.makedirs(rdir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="superhub_reaper_")
    try:
        exe = telecharger(tmp, journal, setup)
        journal("Installing REAPER %s (portable) in %s…" % (REAPER_VERSION, rdir))
        # NSIS : /D= en DERNIER et SANS guillemets, même avec des espaces
        r = subprocess.run('"%s" /S /PORTABLE /D=%s' % (exe, rdir), creationflags=NO_WINDOW)
        if r.returncode or not os.path.exists(os.path.join(rdir, "reaper.exe")):
            raise RuntimeError("REAPER installation failed (code %d)" % r.returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def regler(rdir, scripts_dir, habituel, journal, icone=None, projets=None):
    """Préréglage du REAPER portable, façon Tracks Live 2 (le reste au 1er démarrage par lv1_firstrun.lua)."""
    ids = reaper_actions(rdir, scripts_dir, journal)
    reaper_startup(rdir, ids, journal, firstrun=os.path.join(scripts_dir, "lv1_firstrun.lua"))
    ini = os.path.join(rdir, "reaper.ini")
    lines = read_lines(ini) or ["[REAPER]"]
    reaper_osc(lines, journal)
    projets = projets or os.path.join(documents_dir(), PROJETS)
    os.makedirs(projets, exist_ok=True)
    noplug = os.path.join(rdir, "NoPlugins")
    os.makedirs(noplug, exist_ok=True)
    tmpl = os.path.join(rdir, "ProjectTemplates", TEMPLATE)
    if not os.path.exists(tmpl):
        os.makedirs(os.path.dirname(tmpl), exist_ok=True)
        write_lines(tmpl, ['<REAPER_PROJECT 0.1 "%s/win64" 0' % REAPER_VERSION, '  RECORD_PATH "Audio" ""', ">"])
    for k, v in (("mixwnd_vis", "0"), ("dockermode1", "2"), ("dockheight_t", "190"), ("defsavepath", projets),
                 ("newprojtmpl", tmpl), ("vstpath64", noplug), ("clap_path_win64", noplug),
                 ("lv2path_win64", noplug)):
        ini_set(lines, "reaper", k, v)
    ini_set(lines, "REAPERdockpref", "lv1_meter_bridge.lua", "0.50000000 1")
    mine = read_lines(os.path.join(habituel, "REAPER.ini")) if habituel else []
    if mine and not ini_section(lines, "audioconfig"):    # carte son (ASIO SoundGrid…) du REAPER habituel
        for sec in ("audioconfig", "asiochan"):
            for l in ini_section(mine, sec):
                k, v = l.split("=", 1)
                ini_set(lines, sec, k, v)
        journal("Audio device settings copied from your REAPER")
    write_lines(ini, lines)
    for f in ("reaper-vstplugins64.ini", "reaper-vstshells64.ini", "reaper-clap-win64.ini"):
        s, d = os.path.join(habituel or "", f), os.path.join(rdir, f)
        if habituel and os.path.exists(s) and not os.path.exists(d):
            shutil.copy2(s, d)                            # pas de long scan des plugins au 1er démarrage
    ext = os.path.join(rdir, "reaper-extstate.ini")
    el = read_lines(ext)
    if not ini_section(el, "lv1_meter_bridge"):
        ini_set(el, "lv1_meter_bridge", "dock", "257")
        ini_set(el, "lv1_meter_bridge", "fit", "1")
        write_lines(ext, el)
    if icone and os.path.exists(icone):
        shutil.copy2(icone, os.path.join(rdir, ICONE))
    journal("VSC – REAPER set up like Tracks Live (projects in %s)" % projets)


MEDIA = "REAPER Media"        # enregistrements sans projet enregistré (1,2 Go chez Joseph le 2026-12-10) : pas copiés


def _remplacer_chemin(texte, ancien, neuf):
    """Chemins de l'ancien dossier -> nouveau, sauf ceux de ses enregistrements (restés dans l'ancien dossier)."""
    motif = re.escape(ancien) + r"(?![\\/]%s\b)" % re.escape(MEDIA)
    return re.sub(motif, lambda _m: neuf, texte, flags=re.I)


def copier_ancien(ancien, rdir, journal):
    """REAPER LV1 de Total Control COPIÉ dans ``rdir`` (réglages, boutons, licence) ; l'ancien ne bouge pas. Les chemins
    de l'ancien dossier sont remplacés dans les .ini du dossier et dans Scripts\\__startup.lua. Ses enregistrements
    (``REAPER Media``, gros) ne sont PAS copiés : ils restent dans l'ancien dossier, que les projets désignent déjà."""
    ancien, rdir = os.path.normpath(ancien), os.path.normpath(rdir)
    journal("Copying your REAPER LV1 to %s (the original stays as a backup)…" % rdir)
    racine = os.path.normcase(ancien)
    shutil.copytree(ancien, rdir, dirs_exist_ok=True,
                    ignore=lambda d, noms: [MEDIA] if os.path.normcase(os.path.normpath(d)) == racine else [])
    fichiers = [os.path.join(rdir, f) for f in os.listdir(rdir) if f.lower().endswith(".ini")]
    fichiers.append(os.path.join(rdir, "Scripts", "__startup.lua"))
    n = 0
    for p in fichiers:
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
            t = f.read()
        t2 = _remplacer_chemin(t, ancien, rdir)
        if t2 != t:
            with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(t2)
            n += 1
    journal("VSC – REAPER: your REAPER LV1 copied (%d settings file(s) pointed to the new folder)" % n)
    if os.path.isdir(os.path.join(ancien, MEDIA)):
        journal("VSC – REAPER: recordings left in %s (keep that folder)" % os.path.join(ancien, MEDIA))
