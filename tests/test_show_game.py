"""Names, graphics and the game's web interface, against a small HTTP server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from regia_live.game import CAMERAS, GameError, GameLink, snapshot

INFO = {
    "trackName": "Pista",
    "session": "RACE1",
    "currentEventTime": 100.0,
    "endEventTime": 700.0,
    "maximumLaps": 2147483647,
    "raining": 0.0,
}


def raw(slot, position, **extra):
    base = {"slotID": slot, "driverName": f"tag{slot}", "steamID": 765, "position": position}
    return {**base, "bestLapTime": -1.0, "finishStatus": "FSTAT_NONE", **extra}


def test_snapshot_is_ordered_and_carries_no_steam_id():
    data = snapshot(INFO, [raw(4, 2), raw(1, 1, hasFocus=True), {"broken": True}])
    assert [c["slot"] for c in data["cars"]] == [1, 4]
    assert data["cars"][0]["focus"] and data["cars"][0]["best"] is None
    assert (data["session"], data["time_left"], data["laps_total"]) == ("race", 600, None)
    assert "765" not in json.dumps(data)


def test_snapshot_survives_the_change_of_session():
    data = snapshot({"session": "INVALID", "endEventTime": -1.0}, None)
    assert data["cars"] == [] and data["time_left"] is None


@pytest.fixture
def rf2():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            answers = {
                "/rest/watch/sessionInfo": INFO,
                "/rest/watch/standings": [raw(1, 1), raw(4, 2)],
                "/rest/watch/focus": 4,
                "/rest/watch/replay/isActive": False,
            }
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answers[self.path]).encode())

        def do_PUT(self):
            calls.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield GameLink("127.0.0.1", server.server_port), calls
    server.shutdown()
    server.server_close()


def test_link_finds_the_car_on_camera_and_sends_commands(rf2):
    link, calls = rf2
    assert [c["focus"] for c in link.read()["cars"]] == [False, True]
    link.focus(1)
    for name in CAMERAS:
        link.camera(name)
    assert calls[0] == "/rest/watch/focus/1"
    assert calls[1] == "/rest/watch/focus/SCV_TRACKSIDE/GROUP1/false"


def test_link_enters_the_replay_at_a_time_and_plays_it(rf2):
    link, calls = rf2
    link.replay(True)
    link.replay_time(83.456)
    link.replay_play()
    link.replay_play(slow=True)
    link.replay(False)  # isActive still says no: nothing to toggle
    assert calls == [
        "/rest/watch/replay/toggleActive",
        "/rest/watch/replayTime/83.46",
        "/rest/watch/replayCommand/VCRCOMMAND_PLAY",
        "/rest/watch/replayCommand/VCRCOMMAND_SLOW",
    ]


def test_incident_fields_are_read_in_every_shape():
    rows = [
        raw(1, 1, pathLateral=-7.5, trackEdge=-6.0, carVelocity={"x": 3.0, "y": 0.0, "z": 4.0}),
        raw(2, 2, carVelocity={"velocity": -30.0}, carPosition={"x": 1, "y": 2, "z": 3}),
        raw(3, 3, carVelocity=12.5, carPosition=[1, "x", 3]),
    ]
    cars = snapshot(INFO, rows)["cars"]
    assert (cars[0]["lateral"], cars[0]["edge"], cars[0]["speed"]) == (-7.5, -6.0, 5.0)
    assert (cars[1]["speed"], cars[1]["place"]) == (30.0, (1.0, 2.0, 3.0))
    assert (cars[2]["speed"], cars[2]["place"]) == (12.5, None)
    assert snapshot(INFO, rows)["now"] == 100.0


def test_link_without_the_game():
    link = GameLink("127.0.0.1", 1)
    assert link.read() is None
    with pytest.raises(GameError):
        link.focus(1)
