"""MIDI de Windows (winmm) : entrées en file d'attente, sorties qui survivent au débranchement de la X-Touch.

Déplacé tel quel de `xtouch_lv1_display.py` (étape 6 du refactor, 19/10/2026), qui le réexporte. Les entrées
(`WinMidiIn`) et les sorties (`WinMidiOut`, `midiOutOpen`…) sont dans `winmidi.py`, code commun du dépôt.
"""
import _commun  # noqa: F401  (code commun du dépôt, depuis les sources)
from winmidi import WinMidiIn  # noqa: F401  (code commun, utilisé aussi par le super bridge)


class SafeMidi:
    """Sorties MIDI qui ne plantent pas quand la X-Touch disparaît (USB débranché, veille, X-Touch éteinte : « envoi
    court : There is no driver installed on your system », plantage de la 0.2 chez Joseph le 18/10). La 1re erreur est
    notée dans `lost`, les envois suivants sont ignorés, et la boucle principale attend la X-Touch puis rouvre tout."""

    def __init__(self, midi):
        self.midi, self.lost = midi, None

    def list(self):
        return self.midi.list()

    def open(self, index):
        return self.midi.open(index)

    def close(self, h):
        try:
            self.midi.close(h)
        except OSError:
            pass

    def short(self, h, *args):
        if self.lost:
            return
        try:
            self.midi.short(h, *args)
        except OSError as e:
            self.lost = str(e)

    def long(self, h, data):
        if self.lost:
            return
        try:
            self.midi.long(h, data)
        except OSError as e:
            self.lost = str(e)
