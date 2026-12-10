"""Étape 4 (2026-12-10) : switch.json absent, superbridge.json à côté -> lu à sa place ; la 1re écriture crée
switch.json et l'ancien fichier ne bouge pas.

    py -I tests/test_config_nom.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sb import config  # noqa: E402

d = tempfile.mkdtemp(prefix="switch_config_")
neuf, ancien = os.path.join(d, config.FICHIER), os.path.join(d, config.ANCIEN)
assert config.charger(neuf) == config.DEFAUT, "rien : valeurs par défaut"
with open(ancien, "w", encoding="utf-8") as f:
    json.dump({"mode_depart": "lv1", "lv1": {"ip": "10.0.0.9"}}, f)
avant = open(ancien, "rb").read()
cfg = config.charger(neuf)
assert cfg["mode_depart"] == "lv1" and cfg["lv1"] == {"ip": "10.0.0.9", "port": 9310}, cfg
assert not os.path.exists(neuf), "lire ne crée rien"
cfg["mode_depart"] = "lumiere"
config.enregistrer(neuf, cfg)
assert config.charger(neuf)["mode_depart"] == "lumiere" and config.source(neuf) == neuf
assert open(ancien, "rb").read() == avant, "superbridge.json jamais modifié"
assert config.charger(os.path.join(d, "autre.json")) == config.DEFAUT, "--config : pas de reprise"
print("OK")
