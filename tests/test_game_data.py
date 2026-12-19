"""The lists the grid, standings and results graphics show, saved as the game's panel saves them."""

import json

from regia_live.game import GameLink


class Recorder(GameLink):
    def __init__(self):
        super().__init__("127.0.0.1", 5397)
        self.posted = {}

    def _request(self, path, method="GET", data=None):
        if method == "POST":
            self.posted[path] = json.loads(data)
            return b""
        answers = {
            "/rest/watch/sessionInfo": {"session": "QUALIFY1"},
            "/rest/watch/standings": [{"slotID": 2, "position": 2}, {"slotID": 5, "position": 1}],
            "/webdata/resultSessions": ["PRACTICE1"],
        }
        return json.dumps(answers[path]).encode()


def test_the_results_go_under_the_session_and_the_session_is_listed():
    game = Recorder()
    assert game.graphic_data("sessionResults") == "QUALIFY1"
    assert [r["slotID"] for r in game.posted["/webdata/results/QUALIFY1"]] == [5, 2]
    assert game.posted["/webdata/resultSessions"] == ["PRACTICE1", "QUALIFY1"]


def test_grid_and_standings_get_the_running_order():
    game = Recorder()
    assert game.graphic_data("startingOrder") is None
    assert game.graphic_data("midraceResults") is None
    assert [r["slotID"] for r in game.posted["/webdata/startingOrder"]] == [5, 2]
    assert "/webdata/midraceResults" in game.posted
    assert game.graphic_data("standingsTower") is None  # the others read the race themselves
