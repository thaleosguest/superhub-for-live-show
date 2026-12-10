"""Compilation de Push – Arena pour SuperHub : build/stage/payload (le build.py de SuperHub le reprend en
modules\\push-arena ; l'installateur séparé a disparu à l'étape 5 du 2026-12-10, SuperHub installe tout)

    .venv\\Scripts\\python.exe packaging\\build.py

1. icône (dessinée par push_arena.icon) ;
2. PyInstaller compile l'application (icône près de l'horloge, sans console) en dossier ;
3. build/stage/payload = ce dossier + defaults/config.yaml, defaults/mapping.yaml + README.
Rien de personnel n'est embarqué : les réglages de l'utilisateur vivent dans %APPDATA%.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "build"
APP = "Push-Arena"
sys.path.insert(0, str(ROOT / "src"))


def version() -> str:
    from push_arena import __version__
    return __version__


def pyinstaller(args: list[str]) -> None:
    r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                        "--workpath", str(WORK / "work"), "--specpath", str(WORK)] + args, cwd=ROOT)
    if r.returncode:
        raise SystemExit(f"ÉCHEC de PyInstaller (code {r.returncode})")


def main() -> int:
    ver = version()
    WORK.mkdir(exist_ok=True)
    icon = WORK / "app.ico"
    from push_arena.icon import save_ico
    save_ico(str(icon))

    print(f"== Application {APP} {ver}")
    out = WORK / "out"
    pyinstaller(["--noconsole", "--name", APP, "--icon", str(icon), "--distpath", str(out),
                 "--paths", str(ROOT / "src"),
                 "--paths", str(ROOT.parent.parent / "commun"),     # code commun du dépôt SuperHub
                 "--collect-data", "push_arena",
                 "--collect-all", "libusb_package",
                 "--hidden-import", "mido.backends.rtmidi",
                 "--hidden-import", "pystray._win32",
                 str(ROOT / "packaging" / "launcher.py")])

    print("== Préparation du contenu")
    stage = WORK / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    payload = stage / "payload"
    shutil.copytree(out / APP, payload)
    (payload / "defaults").mkdir()
    for f in ("config.yaml", "mapping.yaml"):
        shutil.copy2(ROOT / f, payload / "defaults" / f)
    shutil.copy2(ROOT / "README.md", payload / "README.md")
    shutil.copy2(icon, payload / "app.ico")
    print(f"OK : {payload}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
