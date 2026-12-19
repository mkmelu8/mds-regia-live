"""The director's window: local only, no password, every command reachable."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from regia_live.app import create_app
from regia_live.config import Config
from regia_live.director import Director
from regia_live.simulator import FakeGame

H = {"X-Regia": "1"}
BASE = "http://127.0.0.1:8097"


async def no_wait(_seconds):
    return None


def make():
    config, game = Config(), FakeGame()
    director = Director(config, game, press_key=game.press_ctrl_a, sleep=no_wait)
    director.run = lambda: asyncio.sleep(3600)  # the tests move it by hand
    return TestClient(create_app(config, director, game), base_url=BASE), director, game


@pytest.fixture
def client():
    c, director, game = make()
    with c:
        c.director, c.game = director, game
        c.portal.call(director.tick)
        yield c


def post(client, path, body=None):
    return client.post(path, json={} if body is None else body, headers=H)


def test_no_password_but_only_this_pc_and_this_page(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/state").status_code == 200
    no_header = client.post("/api/graphic", json={"key": "standingsTower"})
    assert no_header.status_code == 403
    other = client.get("/api/state", headers={"host": "evil.example:8097"})
    assert other.status_code == 403  # a foreign name pointing at this PC
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_state_has_the_field_and_the_tools(client):
    state = client.get("/api/state").json()
    assert len(state["race"]["cars"]) == 10 and state["simulated"]["driver"]
    assert "trackside" in state["cameras"]
    assert state["plugin_on"] is True and state["marks"] == []
    graphics = state["graphics"]
    assert graphics["in_game"] is False and ["standingsTower", "Torre", False] in graphics["items"]


def test_camera_and_drivers(client):
    assert post(client, "/api/hold", {"slot": 4}).status_code == 200
    assert post(client, "/api/hold", {"slot": 99}).status_code == 400
    assert post(client, "/api/camera", {"name": "nose"}).status_code == 200
    assert post(client, "/api/camera", {"name": "../x"}).status_code == 400
    state = client.get("/api/state").json()
    assert state["held"] == 4 and state["plugin_on"] is False
    assert post(client, "/api/hold", {"slot": None}).status_code == 200
    assert client.get("/api/state").json()["plugin_on"] is True


def test_graphics_go_to_the_game(client):
    assert post(client, "/api/graphic", {"key": "ingameOverlay"}).status_code == 200
    assert post(client, "/api/graphic", {"key": "standingsTower"}).status_code == 200
    sent = client.game.overlays
    assert sent["ingameOverlay"]["visible"] and sent["standingsTower"]["visible"]
    assert client.get("/api/state").json()["simulated"]["graphics"] == ["Tower"]
    assert post(client, "/api/graphic", {"key": "nothing"}).status_code == 400


def test_a_mark_goes_on_air_with_the_game_replay_graphics(client):
    director, game = client.director, client.game
    post(client, "/api/graphic", {"key": "standingsTower"})
    mark = director.book.add("contact", "Contatto", 80, 30.0, (3,), now=0)
    assert post(client, f"/api/replay/{mark.id}").status_code == 200
    assert client.get("/api/state").json()["on_air"]["mark"] == mark.id
    assert game.overlays["replayTransition"]["replayIsActive"] is True
    assert game.overlays["standingsTower"]["visible"] is False  # the replay keeps only its own
    assert post(client, "/api/replay/stop").status_code == 200
    assert game.overlays["replayTransition"]["visible"] is False
    assert game.overlays["standingsTower"]["visible"] is True  # back as it was
    reply = post(client, "/api/replay/999")
    assert reply.status_code == 400 and "Mark" in reply.json()["detail"]


def test_settings_and_simulation(client):
    reply = post(client, "/api/settings", {"replay_s": 1})
    assert reply.status_code == 400 and "replay_s" in reply.json()["detail"]
    assert post(client, "/api/settings", {"replay_auto": True}).status_code == 200
    assert post(client, "/api/simulate/contact").status_code == 200
    assert post(client, "/api/simulate/nothing").status_code == 400


def test_old_graphics_pages_are_gone(client):
    for path in ("/overlay/gara", "/api/overlay", "/logo.png", "/telecronista"):
        assert client.get(path).status_code == 404


def test_panel_commands_need_the_panels(client):
    reply = post(client, "/api/desktop/quit")
    assert reply.status_code == 400 and "pannelli" in reply.json()["detail"]
    assert post(client, "/api/desktop/nothing").status_code == 400


def test_panel_commands_reach_the_desktop():
    from regia_live.app import create_app
    from regia_live.config import Config
    from regia_live.director import Director
    from regia_live.simulator import FakeGame

    class Desk:
        asked: list = []

        def request(self, what):
            self.asked.append(what)

        def state(self):
            return {"note": "pronto"}

    desk, config, game = Desk(), Config(), FakeGame()
    director = Director(config, game)
    director.run = lambda: asyncio.sleep(3600)
    with TestClient(create_app(config, director, game, desk), base_url=BASE) as c:
        assert post(c, "/api/desktop/layout").status_code == 200
        assert c.get("/api/state").json()["desktop"] == {"note": "pronto"}
    assert desk.asked == ["layout"]


def test_obs_mode_runs_in_the_background_and_quits_from_the_page():
    from regia_live.__main__ import Background

    quits = []
    background = Background(lambda: quits.append(1), "Modalità OBS")
    assert background.state() == {"note": "Modalità OBS", "obs": True}
    background.request("layout")  # nothing to put in place: ignored
    assert not quits
    background.request("quit")
    assert quits == [1]


def test_graphics_come_in_rows_with_the_driver_box_options(client):
    post(client, "/api/graphic", {"key": "driverInfo"})
    g = client.get("/api/state").json()["graphics"]
    assert g["rows"][0] == ["sessionInfo", "standingsTower", "standingsTicker"]
    assert ["driverInfo", "qualifyingBox"] in g["rows"]
    assert g["driver"] == {"car_data": False, "entry_info": "driverAndTeam"}
    assert post(client, "/api/graphic/driver", {"car_data": True}).status_code == 200
    reply = post(client, "/api/graphic/driver", {"entry_info": "teamAndDescription"})
    assert reply.status_code == 200
    sent = client.game.overlays["driverInfo"]["settings"]
    assert sent == {"showCarData": True, "entryInfo": "teamAndDescription"}
    assert client.get("/api/state").json()["graphics"]["driver"]["car_data"] is True
    assert post(client, "/api/graphic/driver", {"entry_info": "nothing"}).status_code == 400
