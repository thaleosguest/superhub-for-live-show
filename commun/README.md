# commun — code partagé par le hub et les apps

Un seul exemplaire de chaque fichier, pour toutes les apps du dépôt :

| Fichier | Rôle | Utilisé par |
|---|---|---|
| `superhub_client.py` | contrat « mode hub » côté app : arrêt propre, état, actions | hub, super bridge, XTouch-LV1, pxr |
| `rtpmidi.py` | X-Touch / Extender par leur prise Ethernet (RTP-MIDI) | XTouch-LV1, super bridge |
| `netmidi.py` | X-Touch d'un autre PC par le réseau (relais, TCP 9310) | XTouch-LV1, super bridge |
| `winmidi.py` | MIDI USB de Windows (winmm) | XTouch-LV1, super bridge |
| `tray.py` | icône près de l'horloge, en ctypes pur | XTouch-LV1, super bridge, Gain Recall |
| `fake_rtpmidi.py` | faux appareil RTP-MIDI, pour les tests seulement | tests |

Ce dossier n'est pas un paquet : il est ajouté au chemin de Python, et les apps font `import rtpmidi`,
`import superhub_client`, etc.

- **Depuis les sources** : chaque app ajoute ce dossier au chemin au démarrage (`_commun.py` de XTouch-LV1 et de
  Gain Recall, `sb/__init__.py` du super bridge, `pxr/__init__.py`, `superhub/__init__.py`).
- **Compilée** : `build.py` donne ce dossier à PyInstaller (`--paths`) ; le code est alors dans l'exe.

Ne rien mettre ici qui soit propre à une seule app.
