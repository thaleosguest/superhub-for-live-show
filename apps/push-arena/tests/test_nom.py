"""Renommage du 2026-12-10 (push-xtouch-resolume -> Push – Arena) : réglages de l'ancien dossier copiés, jamais
déplacés ; sans ancien dossier, ceux d'origine."""
from push_arena import paths


def test_reglages_repris_de_l_ancien_dossier(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    ancien = tmp_path / "push-xtouch-resolume"
    ancien.mkdir()
    (ancien / "config.yaml").write_text("arena:\n  host: 10.0.0.5\n", encoding="utf-8")
    cree = paths.ensure_user_config()
    assert paths.user_dir() == tmp_path / "push-arena"
    assert "config.yaml" in cree and "mapping.yaml" in cree
    assert (tmp_path / "push-arena" / "config.yaml").read_text(encoding="utf-8") == "arena:\n  host: 10.0.0.5\n"
    assert (ancien / "config.yaml").exists() and not (ancien / "mapping.yaml").exists()
    (tmp_path / "push-arena" / "config.yaml").write_text("x: 1\n", encoding="utf-8")
    assert paths.ensure_user_config() == []                      # jamais d'écrasement
    assert (tmp_path / "push-arena" / "config.yaml").read_text(encoding="utf-8") == "x: 1\n"


def test_sans_ancien_dossier(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert sorted(paths.ensure_user_config()) == ["config.yaml", "mapping.yaml"]
    assert paths.MUTEX == "Local\\push-xtouch-resolume"
