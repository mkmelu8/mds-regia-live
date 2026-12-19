"""The game's graphics follow the rules of the game's own control panel."""

import pytest

from regia_live.rf2gfx import Graphics, defaults


def ready():
    g = Graphics()
    g.adopt(None)
    return g


def test_starts_from_what_the_game_has_or_from_the_panel_defaults():
    g = Graphics()
    g.adopt(None, custom="MDS")
    assert g.state["selectedCustomOverlay"] == "MDS" and g.visible()["ingamePanels"] is True
    mine = defaults()
    mine["standingsTower"]["visible"] = True
    g.adopt(mine)
    assert g.visible()["standingsTower"] is True


def test_turning_one_on_turns_off_what_it_clashes_with_first():
    g = ready()
    g.toggle("standingsTower")
    steps = g.toggle("standingsTicker")  # tower and banner exclude each other
    assert len(steps) == 2
    first = steps[0]
    assert not first["standingsTower"]["visible"] and not first["standingsTicker"]["visible"]
    assert steps[1]["standingsTicker"]["visible"] is True


def test_a_full_screen_slide_clears_everything_but_the_fixed_switches():
    g = ready()
    g.toggle("ingameOverlay")
    g.toggle("driverInfo")
    g.toggle("countdown")
    shown = g.visible()
    assert shown["countdown"] and not shown["driverInfo"]
    assert shown["ingameOverlay"] and shown["ingamePanels"]


def test_session_info_brings_the_race_update_box():
    g = ready()
    g.toggle("sessionInfo")
    assert g.visible()["raceUpdateBox"] is True


def test_replay_keeps_its_own_graphics_then_gives_back_the_others():
    g = ready()
    g.toggle("standingsTower")
    g.replay_wipe()
    on = g.replay_on()
    assert on["replayTransition"]["visible"] and on["replayTransition"]["replayIsActive"]
    assert not on["standingsTower"]["visible"]
    assert on["driverInfo"]["visible"] and on["sessionInfo"]["visible"]
    off, back = g.replay_off()
    assert not off["replayTransition"]["visible"]
    assert back["standingsTower"]["visible"] and not back["driverInfo"]["visible"]


def test_unknown_or_reserved_keys_are_refused():
    g = ready()
    for key in ("nothing", "replayTransition"):
        with pytest.raises(ValueError):
            g.toggle(key)
