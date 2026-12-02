"""Faux module pour les essais et le mode --demo : tient un verrou nommé, s'arrête sur un événement nommé.

    py -m superhub.factice NOM_VERROU [NOM_EVENEMENT] [--plante-apres S]
"""
import argparse
import ctypes
import os
import sys
import time


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("verrou")
    ap.add_argument("evenement", nargs="?")
    ap.add_argument("--plante-apres", type=float, default=0)
    a = ap.parse_args(argv)
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = k32.CreateEventW.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    m = k32.CreateMutexW(None, False, a.verrou)
    ev = k32.CreateEventW(None, True, False, a.evenement) if a.evenement else None
    print("factice %s en marche" % a.verrou, flush=True)
    debut = time.monotonic()
    try:
        import superhub_client                             # dossier du dépôt (cwd) : état envoyé comme un vrai module
        superhub_client.Rapporteur(os.environ.get("SUPERHUB_ID", "factice")).demarrer(
            lambda: ("vert", "Fake module OK", [("pid", os.getpid()),
                                                ("up", "%.0f s" % (time.monotonic() - debut))]))
    except ImportError:
        pass
    while True:
        if ev and k32.WaitForSingleObject(ev, 100) == 0:
            print("arrêt propre", flush=True)
            return 0
        if not ev:
            time.sleep(0.1)
        if a.plante_apres and time.monotonic() - debut > a.plante_apres:
            print("plantage simulé", flush=True)
            return 3
    del m


if __name__ == "__main__":
    sys.exit(main())
