# SuperHub for LV1/QLC+/ARENA

Un seul programme pour lancer, arrêter, surveiller et régler les logiciels d'un spectacle autour d'une
**Waves eMotion LV1**, de **QLC+** et de **Resolume Arena** — par Joseph Savigny.

| App | Rôle |
|---|---|
| **X32 Gain Recall** 3.3.0-a6 | gains et 48 V des préamplis X32 sur la LV1 (float, scènes, tablette) |
| **VSC – REAPER** | virtual soundcheck, enregistrement / lecture avec la LV1 (le REAPER installé par Total Control for LV1) |
| **X-Touch – LV1** 0.9.4 | X-Touch + Extender comme surface de la LV1 ; virtual soundcheck avec VSC – REAPER (bouton VSC, A / B suivi) |
| **X-Touch – QLC+** 0.1.0 | X-Touch + Extender comme console lumière QLC+ (executors, cue list) |
| **Push – Arena** 0.2.3 | Push 2 : clips et effets de Resolume Arena |

**Switch** (invisible, sans carte) prête la X-Touch aux deux apps X-Touch : il démarre avec la première et s'arrête
après la dernière ; avec les deux, SHIFT + DISPLAY bascule de l'une à l'autre, SHIFT + SMPTE/BEATS refait un resync.
Chaque X-Touch en réseau ou en USB (onglet **X-Touch** des réglages des deux apps).

## Installation

`SuperHub_Setup_<version>.exe` (release GitHub) installe tout dans `%LOCALAPPDATA%\Programs\SuperHub`, avec un
raccourci « SuperHub for LV1-QLC+-ARENA ». Il rebranche VSC – REAPER sur le X-Touch – LV1 de SuperHub (noms des
pistes, scènes ; REAPER fermé pendant l'installation). Il peut copier les réglages de X-Touch – LV1 (calibration des
faders…) et de la X-Touch déjà présents ; rien n'est écrasé. Désinstallation : Paramètres Windows › Applications.

SuperHub demande les droits administrateur à chaque lancement (X-Touch – LV1 et Gain Recall cliquent dans la LV1).

## Dans la fenêtre

- une carte par app : état (vert / orange / rouge, envoyé par l'app elle-même), **Enabled**, **Start / Stop**,
  **Actions** (ex. afficher l'app sur la X-Touch, resync), **Settings**, **Log** ;
- **Start all / Stop all** dans l'ordre (Gain Recall → VSC – REAPER → X-Touch – LV1 → X-Touch – QLC+ → Switch →
  Push – Arena) ;
- **Profile** : Spectacle / Studio / Maison… (apps actives, réglages de la X-Touch et de QLC+, adresse d'Arena) ;
- une seule icône près de l'horloge ; fermer la fenêtre la cache, « Quit » demande s'il faut arrêter les apps.

## VSC – REAPER sur un autre PC (0.1.8)

- PC de REAPER : VSC – REAPER et SuperHub installés, seule la carte VSC – REAPER active ; REAPER fermé, Settings de
  VSC – REAPER › adresse(s) du PC de la LV1 › **Set up**. SuperHub partage alors SEULEMENT le dossier d'échange
  (`modules\xtouch-lv1\reaper\exchange`, jamais les scripts que REAPER exécute) pour le compte Windows en cours,
  ouvre UDP 8000 et TCP 445 aux seules adresses données et règle le renvoi OSC de REAPER. **Remove** défait tout.
  La page affiche ce qu'il faut entrer sur le PC de la LV1.
- PC de la LV1 : Settings de X-Touch – LV1 › « VSC – REAPER runs on another PC » : adresse, pilote SoundGrid de ce PC
  dans l'inventaire de la LV1, puis **Connect** (remplit le dossier partagé, ouvre UDP 9000 au seul PC de REAPER,
  Windows demande le compte du PC de REAPER) ; carte VSC – REAPER désactivée. DISPLAY / SAVE de la X-Touch ne
  pilotent que le REAPER local.

## Développement

Dépôt : le hub (`hub.py`, `superhub\`), les apps (`apps\switch`, `apps\xtouch-lv1`, `apps\xtouch-qlcplus`,
`apps\x32-gain-recall`, `apps\push-arena`) et leur code commun (`commun\`, voir son README).
`py hub.py` (sources, PySide6), `py hub.py --demo` (faux modules). Tests : `py tests/test_modules.py`,
`py tests/test_contrat.py`, `py tests/test_reglages.py`, `py tests/test_installeur.py`. Compilation : `py build.py`
(voir son en-tête). Contrat « mode hub » côté app : `commun\superhub_client.py`.
