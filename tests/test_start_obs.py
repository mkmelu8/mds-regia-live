"""OBS mode start, in Mirko's order: game files, OBS with the panels, plugin check, game."""

from pathlib import Path

from regia_live import __main__ as start
from regia_live.config import Config


def test_the_start_goes_in_order_and_asks_only_when_something_is_wrong(tmp_path, monkeypatch):
    steps = []
    monkeypatch.setattr(start.gioco, "game_running", lambda: False)
    monkeypatch.setattr(start, "set_up_game", lambda *_: steps.append("file") or "impostato")
    monkeypatch.setattr(start.obs, "obs_running", lambda: False)
    monkeypatch.setattr(start.obs, "find", lambda _p: Path("obs64.exe"))
    monkeypatch.setattr(start.obs, "add_docks", lambda *_: steps.append("pannelli") or "aggiunti")
    monkeypatch.setattr(start.obs, "launch", lambda _e: steps.append("obs"))
    monkeypatch.setattr(start.obs, "doubled_graphics", lambda _f: [])
    monkeypatch.setattr(start.time, "sleep", lambda s: steps.append(f"attesa {s}"))
    monkeypatch.setattr(start, "tell", lambda text: steps.append("domanda"))
    monkeypatch.setattr(start.gioco, "launch", lambda: steps.append("gioco"))
    config = Config(game_folder=str(tmp_path))
    shown = []
    start.start_with_obs(config, tmp_path, shown.append)
    # no plugin in the empty game folder: the one question, then the game anyway
    assert steps == ["file", "pannelli", "obs", "attesa 10", "domanda", "gioco"]
    assert "Plugin rF2autocam non installato" in shown[-1]
