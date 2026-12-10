"""Point d'entrée compilé par PyInstaller : l'application avec son icône près de l'horloge."""
import sys

from push_arena.tray import main

if __name__ == "__main__":
    sys.exit(main())
