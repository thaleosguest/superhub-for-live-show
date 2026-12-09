# SuperHub for Live Show

Un seul programme pour lancer, arrêter, surveiller et régler les logiciels d'un spectacle autour d'une
**Waves eMotion LV1**, de **QLC+** et de **Resolume Arena** — par Joseph Savigny.

| Module | Rôle |
|---|---|
| **X32 Gain Recall** 3.2.1 | gains et 48 V des préamplis X32 sur la LV1 (float, scènes, tablette) |
| **REAPER LV1** | enregistrement / lecture (celui installé par Total Control for LV1) |
| **XTouch-LV1** 0.9.4 | X-Touch + Extender comme surface de la LV1 ; virtual soundcheck avec REAPER LV1 (bouton VSC, A / B suivi) |
| **Super Bridge** 0.4.0 | la X-Touch bascule LV1 ↔ lumières QLC+ (SHIFT + DISPLAY), resync (SHIFT + SMPTE/BEATS) ; X-Touch en réseau ou en USB |
| **Push → Arena** (pxr) 0.2.3 | Push 2 : clips et effets de Resolume Arena |

## Installation

`SuperHub_Setup_0.1.7.exe` (release GitHub) installe tout dans `%LOCALAPPDATA%\Programs\SuperHub`, avec un
raccourci « SuperHub for Live Show ». Il rebranche REAPER LV1 sur le XTouch-LV1 de SuperHub (noms des pistes,
scènes ; REAPER LV1 fermé pendant l'installation). Il peut copier les réglages de XTouch-LV1 (calibration des faders…) et du
super bridge déjà présents ; rien n'est écrasé. Désinstallation : Paramètres Windows › Applications.

SuperHub demande les droits administrateur à chaque lancement (XTouch-LV1 et Gain Recall cliquent dans la LV1).

## Dans la fenêtre

- une carte par module : état (vert / orange / rouge, envoyé par le module lui-même), **Enabled**, **Start / Stop**,
  **Actions** (ex. X-Touch en mode LV1 / Lights), **Settings** (ex. Super Bridge : chaque X-Touch en réseau ou en
  USB), **Log** ;
- **Start all / Stop all** dans l'ordre (Gain Recall → REAPER → XTouch-LV1 → Super Bridge → pxr) ;
- **Profile** : Spectacle / Studio / Maison… (modules actifs, réglages du super bridge, adresse d'Arena) ;
- une seule icône près de l'horloge ; fermer la fenêtre la cache, « Quit » demande s'il faut arrêter les modules.

## REAPER LV1 sur un autre PC (0.1.7, pas encore essayé en vrai)

- PC de REAPER : Total Control (REAPER LV1) puis SuperHub, seule la carte REAPER LV1 active ; partager
  `modules\xtouch-lv1\reaper` en lecture / écriture pour le PC de la LV1 ; dans REAPER, Preferences › Control/OSC/web
  › XTouch-LV1 : Device IP = le PC de la LV1.
- PC de la LV1 : Settings de XTouch-LV1 › « REAPER LV1 runs on another PC » (adresse, pilote SoundGrid de ce PC dans
  l'inventaire de la LV1, dossier partagé) ; carte REAPER LV1 désactivée.
- Pare-feu : UDP 8000 entrant sur le PC de REAPER, UDP 9000 entrant sur le PC de la LV1. DISPLAY / SAVE de la X-Touch
  ne pilotent que le REAPER local.

## Développement

`py hub.py` (sources, PySide6), `py hub.py --demo` (faux modules). Tests : `py tests/test_modules.py`,
`py tests/test_contrat.py`, `py tests/test_reglages.py`, `py tests/test_installeur.py`. Compilation : `py build.py` (voir son en-tête).
Contrat « mode hub » côté module : `superhub_client.py` (copié dans chaque
module).
