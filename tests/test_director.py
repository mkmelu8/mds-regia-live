"""The director with the simulated game: camera and plugin, marks, replays."""

import asyncio

import pytest

from regia_live.config import Config
from regia_live.director import Director
from regia_live.simulator import FakeGame


class Rig:
    def __init__(self, **settings):
        self.now = 0.0
        self.game = FakeGame(clock=lambda: self.now)
        self.director = Director(
            Config(),
            self.game,
            clock=lambda: self.now,
            press_key=self.game.press_ctrl_a,
            sleep=lambda _s: asyncio.sleep(0),
        )
        self.director.settings = self.director.settings.updated(settings)
        self.tick()

    def run(self, awaitable):
        return asyncio.run(awaitable)

    def tick(self, seconds=0.0):
        self.now += seconds
        self.run(self.director.tick())

    def wait(self, seconds, step=0.5):
        for _ in range(int(seconds / step)):
            self.tick(step)

    def focused(self):
        return next(c["slot"] for c in self.game.read()["cars"] if c["focus"])


def test_picking_a_car_switches_the_plugin_off_and_back_on():
    rig = Rig()
    rig.run(rig.director.hold(4))
    assert rig.game.plugin_on is False and rig.director.plugin_on is False
    rig.wait(25)  # the plugin would have changed car twice
    assert rig.focused() == 4
    rig.run(rig.director.hold(6))  # another car: no second Ctrl+A
    assert rig.game.commands.count("ctrl+a") == 1
    rig.run(rig.director.hold(None))
    assert rig.game.plugin_on is True and rig.director.held is None


def test_the_count_can_be_put_right_by_hand():
    rig = Rig()
    rig.run(rig.director.toggle_plugin())
    assert rig.director.plugin_on is False and rig.game.plugin_on is False


def test_without_the_hotkey_nothing_is_pressed():
    rig = Rig()
    director = Director(Config(plugin_hotkey=False), rig.game, clock=lambda: rig.now)
    asyncio.run(director.tick())
    asyncio.run(director.hold(3))
    assert "ctrl+a" not in rig.game.commands
    with pytest.raises(ValueError, match="Ctrl\\+A"):
        asyncio.run(director.toggle_plugin())


def test_an_incident_leaves_a_mark_ten_seconds_before_it():
    rig = Rig()
    rig.wait(15)
    rig.game.trigger("contact")
    rig.wait(2)
    marks = rig.director.book.marks
    assert len(marks) == 1 and marks[0].kind == "contact"
    assert marks[0].start == pytest.approx(marks[0].at - 10)


def test_a_mark_is_replayed_in_the_game_and_live_comes_back():
    rig = Rig(replay_s=8)
    rig.wait(12)
    rig.game.trigger("offtrack")
    rig.wait(2)
    mark = rig.director.book.marks[-1]
    rig.game.commands.clear()
    rig.run(rig.director.play(mark.id))
    assert rig.game.replaying
    moves = [c for c in rig.game.commands if c != "graphics"]
    assert moves[:3] == [
        "replay on",
        f"time {mark.start:.1f}",
        f"focus {mark.slots[0]}",
    ]
    assert rig.director.state()["on_air"]["mark"] == mark.id
    rig.wait(4)
    assert rig.director.book.marks[-1] is mark  # the past seen in the replay gives no new marks
    rig.wait(5)
    assert not rig.game.replaying and rig.director.on_air is None and mark.aired


def test_back_to_live_on_demand_puts_the_held_car_back():
    rig = Rig()
    rig.run(rig.director.hold(5))
    rig.wait(12)
    rig.game.trigger("contact")
    rig.wait(2)
    rig.run(rig.director.play(rig.director.book.marks[-1].id))
    rig.run(rig.director.stop())
    assert not rig.game.replaying and rig.focused() == 5


def test_automatic_replays_wait_for_the_incident_and_respect_the_pause():
    rig = Rig(replay_auto=True, replay_min=60, cooldown_s=30, replay_s=6)
    rig.wait(12)
    rig.game.trigger("contact")
    rig.wait(2)
    assert not rig.game.replaying  # the incident is still going on
    rig.wait(3)
    assert rig.game.replaying
    rig.wait(7)
    assert not rig.game.replaying
    rig.game.trigger("contact")
    rig.wait(10)
    assert not rig.game.replaying  # still in the pause after the last replay
    assert rig.director.state()["cooldown_left"] > 0


def test_settings_are_checked():
    rig = Rig()
    for bad in ({"replay_s": 2}, {"replay_auto": "yes"}, {"nope": 1}):
        with pytest.raises(ValueError):
            rig.run(rig.director.change_settings(bad))
    with pytest.raises(ValueError):
        rig.run(rig.director.graphic("obs"))
    with pytest.raises(ValueError):
        rig.run(rig.director.play(999))


def test_the_wipe_covers_the_cut_both_ways():
    rig = Rig()
    rig.wait(12)
    rig.game.trigger("contact")
    rig.wait(2)
    rig.game.commands.clear()
    rig.run(rig.director.play(rig.director.book.marks[-1].id))
    assert rig.game.commands.index("graphics") < rig.game.commands.index("replay on")
    rig.game.commands.clear()
    rig.run(rig.director.stop())
    assert rig.game.commands.index("graphics") < rig.game.commands.index("replay off")


def test_a_new_session_brings_the_curtain_down_and_its_graphics_on():
    rig = Rig(session_gfx=True)
    rig.director.gfx.adopt(None)
    assert rig.director.curtain is None  # the first session seen is not a change
    rig.game.trigger("session")  # practice, after three seconds of loading
    rig.wait(2)
    assert rig.director.curtain["title"] == "Cambio sessione"
    rig.wait(2)
    assert rig.director.curtain["title"] == "Prove libere"
    shown = rig.director.gfx.visible()
    assert shown["standingsTower"] and not shown["qualifyingBox"] and not shown["battleBox"]
    rig.wait(7)
    assert rig.director.curtain is None
    rig.game.trigger("session")
    rig.wait(4)
    assert rig.director.curtain["title"] == "Qualifica"
    assert rig.director.gfx.visible()["qualifyingBox"]


def test_the_curtain_by_hand_stays_until_lifted_and_can_be_switched_off():
    rig = Rig(curtain_auto=False)
    rig.run(rig.director.toggle_curtain())
    rig.game.trigger("session")
    rig.wait(12)
    assert rig.director.curtain["manual"]
    rig.run(rig.director.toggle_curtain())
    rig.game.trigger("session")
    rig.wait(12)
    assert rig.director.curtain is None


def test_grid_standings_and_results_get_their_list_before_they_show():
    rig = Rig()
    rig.director.gfx.adopt(None)
    rig.game.commands.clear()
    rig.run(rig.director.graphic("sessionResults"))
    assert rig.game.commands.index("data sessionResults") < rig.game.commands.index("graphics")
    assert rig.director.gfx.state["sessionResults"]["settings"]["selectedSession"] == "RACE1"
    rig.game.commands.clear()
    rig.run(rig.director.graphic("sessionResults"))  # turning it off needs no list
    assert "data sessionResults" not in rig.game.commands
    rig.run(rig.director.graphic("startingOrder"))
    assert "data startingOrder" in rig.game.commands
