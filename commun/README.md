# commun — code partagé par le hub et les apps

Un seul exemplaire de chaque fichier, pour toutes les apps du dépôt :

| Fichier | Rôle | Utilisé par |
|---|---|---|
| `superhub_client.py` | contrat « mode hub » côté app : arrêt propre, état, actions | hub, super bridge, XTouch-LV1, X-Touch – QLC+, pxr |
| `rtpmidi.py` | X-Touch / Extender par leur prise Ethernet (RTP-MIDI) | XTouch-LV1, super bridge |
| `netmidi.py` | X-Touch prêtée par le réseau (relais : XTouch-LV1 sur TCP 9310, X-Touch – QLC+ sur 9311) | XTouch-LV1, X-Touch – QLC+, super bridge |
| `xtouch_image.py` | image d'une X-Touch (écrans, LED, moteurs…) : ce qu'un mode y a écrit | super bridge, X-Touch – QLC+ |
| `xtouch_mode.py` | unités (X-Touch, Extender) et base des modes | super bridge, X-Touch – QLC+ |
| `fenetres_win.py` | fenêtre d'un programme au premier plan, rectangle de sa fenêtre | super bridge, X-Touch – QLC+ |
| `winmidi.py` | MIDI USB de Windows (winmm) | XTouch-LV1, super bridge |
| `tray.py` | icône près de l'horloge, en ctypes pur | XTouch-LV1, super bridge, X-Touch – QLC+, Gain Recall |
| `fake_rtpmidi.py` | faux appareil RTP-MIDI, pour les tests seulement | tests |

Ce dossier n'est pas un paquet : il est ajouté au chemin de Python, et les apps font `import rtpmidi`,
`import superhub_client`, etc.

- **Depuis les sources** : chaque app ajoute ce dossier au chemin au démarrage (`_commun.py` de XTouch-LV1 et de
  Gain Recall, `sb/__init__.py` du super bridge, `xq/__init__.py` de X-Touch – QLC+, `pxr/__init__.py`,
  `superhub/__init__.py`).
- **Compilée** : `build.py` donne ce dossier à PyInstaller (`--paths`) ; le code est alors dans l'exe.

Ne rien mettre ici qui soit propre à une seule app.
