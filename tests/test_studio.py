"""Settings page: config.json, transitions, countdown, pop-ups and their queue, pictures."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from regia_live import config as config_module
from regia_live.app import create_app
from regia_live.config import Config
from regia_live.director import Director
from regia_live.portal import Portal
from regia_live.simulator import FakeGame
from regia_live.studio import (
    IMAGES_DIR,
    MAX_IMAGE_BYTES,
    STUDIO_FILE,
    OnAir,
    Studio,
    check_transition,
    picture_type,
    safe_name,
    wipe_cut,
    write_game_graphics,
)

H = {"X-Regia": "1"}
BASE = "http://127.0.0.1:8097"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\0" * 40
WEBP = b"RIFF\x24\0\0\0WEBPVP8 " + b"\0" * 40


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


# Settings of config.json

def test_every_setting_is_checked():
    base = Config()
    for changes in ({"port": 80}, {"game_port": "5397"}, {"visible_cars": 0},
                    {"launch_game": 1}, {"portal_url": "ftp://x"}, {"game_host": "a b"},
                    {"site_url": "www.x.it"}, {"nessuna": 1}, {"obs_path": "x" * 300}):
        with pytest.raises(ValueError):
            base.changed(changes)
    assert base.changed({"visible_cars": 30}).visible_cars == 30
    assert base.visible_cars == 20  # a copy


# Transitions

def test_transitions_are_checked_and_the_replay_wipe_has_a_floor():
    assert check_transition("curtain_in", {"style": "tendina", "s": 1.5}) == {
        "style": "tendina", "s": 1.5}
    cut = check_transition("curtain_in", {"style": "taglio", "s": 2})
    assert cut == {"style": "taglio", "s": 0}
    for key, value in (("replay", {"style": "tendina", "s": 0.5}),
                       ("replay", {"style": "dissolvenza", "s": 1}),
                       ("curtain_in", {"style": "alto", "s": 1}),
                       ("curtain_in", {"style": "tendina", "s": 9}),
                       ("curtain_in", {"style": "tendina", "s": True}),
                       ("nessuna", {"style": "taglio", "s": 0})):
        with pytest.raises(ValueError):
            check_transition(key, value)
    assert wipe_cut(0.8) == 0.6  # as the MDS graphics were timed by hand
    assert 0.12 * 2 + 0.5 <= wipe_cut(2) <= 0.88 * 2


def test_the_game_files_get_the_durations_with_a_copy(tmp_path):
    folder = tmp_path / "overlays" / "MDS"
    folder.mkdir(parents=True)
    css = (".Container { animation-duration: 0.8s; }\n"
           ".x::before { animation: mds-logo 0.8s 0s both; }\n")
    (folder / "custom.css").write_text(css, "utf-8")
    (folder / "config.json").write_text('{"countdown": {"countdownSeconds": 600}}', "utf-8")
    note = write_game_graphics(tmp_path, 1.5, 300, "20261219-2000")
    assert "1.5s" in note and "300" in note
    text = (folder / "custom.css").read_text("utf-8")
    assert "animation-duration: 1.5s" in text and "mds-logo 1.5s 0s" in text
    assert '"countdownSeconds": 300' in (folder / "config.json").read_text("utf-8")
    assert (folder / "custom.css.bak-20261219-2000").read_text("utf-8") == css
    with pytest.raises(ValueError):
        write_game_graphics(tmp_path / "altro", 1, None, "x")


# Pop-ups

def test_first_start_has_the_two_sample_cards(tmp_path):
    studio = Studio(tmp_path)
    assert [c["id"] for c in studio.data["cards"]] == ["prossimo-evento", "canale-youtube"]
    assert studio.card("canale-youtube")["url"] == ""
    assert studio.data["countdown"]["seconds"] == 600


def test_cards_are_checked_saved_and_read_again(tmp_path):
    studio = Studio(tmp_path)
    card = {"name": "Sponsor tè", "type": "sponsor", "title": "Bevande", "text": "",
            "url": "https://example.org", "image": "", "position": "alto-destra", "seconds": 8,
            "enter": {"style": "alto", "s": 0.8}}
    studio.set_cards([*studio.data["cards"], card], {"enabled": True, "every_min": 5,
                                                      "cards": ["sponsor-te", "nessuna"]})
    again = Studio(tmp_path)
    assert again.card("sponsor-te")["enter"] == {"style": "alto", "s": 0.8}
    assert again.data["rotation"] == {"enabled": True, "every_min": 5, "cards": ["sponsor-te"]}
    for bad in ({**card, "type": "boh"}, {**card, "url": "javascript:x"}, {**card, "name": ""},
                {**card, "position": "centro"}, {**card, "seconds": 1}, {**card, "image": "x"},
                {**card, "enter": {"style": "tendina", "s": 1}}, {**card, "title": "x" * 61}):
        with pytest.raises(ValueError):
            studio.set_cards([bad])
    (tmp_path / STUDIO_FILE).write_text("{rotto", "utf-8")
    assert len(Studio(tmp_path).data["cards"]) == 2


def test_one_popup_at_a_time_the_others_wait(tmp_path):
    clock = Clock()
    studio = Studio(tmp_path)
    on_air = OnAir(studio, clock)
    with pytest.raises(ValueError):
        on_air.send("nessuna")
    on_air.send("prossimo-evento")  # 12 s on screen, 0.5 in, 0.5 out
    on_air.send("canale-youtube")
    on_air.send("canale-youtube")  # not twice in the queue
    state = on_air.popup_state()
    assert state["current"]["card"] == "prossimo-evento" and state["queue"] == ["canale-youtube"]
    clock.now += 12.6
    assert on_air.popup_state()["current"]["leaving"] is True
    clock.now += 0.5
    state = on_air.popup_state()
    assert state["current"]["card"] == "canale-youtube" and state["queue"] == []
    on_air.send("prossimo-evento")
    on_air.clear()  # Togli: the one on screen leaves, the queue is emptied
    state = on_air.popup_state()
    assert state["current"]["leaving"] and state["queue"] == []
    clock.now += 1
    assert on_air.popup_state()["current"] is None


def test_the_rotation_sends_a_card_every_n_minutes(tmp_path):
    clock = Clock()
    studio = Studio(tmp_path)
    studio.set_rotation({"enabled": True, "every_min": 2,
                         "cards": ["prossimo-evento", "canale-youtube"]})
    on_air = OnAir(studio, clock)
    assert on_air.popup_state()["current"]["card"] == "prossimo-evento"
    clock.now += 60
    assert on_air.popup_state()["current"] is None
    clock.now += 60
    assert on_air.popup_state()["current"]["card"] == "canale-youtube"
    studio.set_rotation({"enabled": False})
    clock.now += 600
    assert on_air.popup_state()["current"] is None


def test_the_countdown_runs_pauses_and_stops(tmp_path):
    clock = Clock()
    studio = Studio(tmp_path)
    studio.set_countdown({"seconds": 60, "hide_after_s": 5})
    on_air = OnAir(studio, clock)
    assert on_air.countdown_state() is None
    on_air.countdown_start()
    clock.now += 20
    assert on_air.countdown_state()["left_ms"] == 40000
    on_air.countdown_pause()
    clock.now += 30
    assert on_air.countdown_state() == {"left_ms": 40000, "paused": True, "seconds": 60}
    on_air.countdown_pause()
    clock.now += 41
    assert on_air.countdown_state()["left_ms"] == 0  # stays at zero a few seconds
    clock.now += 6
    assert on_air.countdown_state() is None
    for bad in ({"seconds": 5}, {"position": "boh"}, {"title": "x" * 61}, {"extra": 1}):
        with pytest.raises(ValueError):
            studio.set_countdown(bad)


# Pictures

def test_pictures_by_their_bytes_and_with_safe_names(tmp_path):
    assert picture_type(PNG) == "png" and picture_type(JPG) == "jpg"
    assert picture_type(WEBP) == "webp" and picture_type(b"GIF89a....") is None
    assert safe_name("C:\\x\\..\\Logo Sponsor è!.PNG") == "Logo Sponsor e"
    assert safe_name("../../") == "immagine"
    studio = Studio(tmp_path)
    image = studio.add_image("../../etc/logo.png", PNG)
    assert image["type"] == "image/png" and image["file"].endswith(".png")
    assert (tmp_path / IMAGES_DIR / image["file"]).exists()
    with pytest.raises(ValueError):
        studio.add_image("finto.png", b"<svg onload=alert(1)>")
    with pytest.raises(ValueError):
        studio.add_image("grande.png", PNG + b"\0" * MAX_IMAGE_BYTES)
    assert studio.image_path("../grafiche.json") is None
    assert studio.image_path(image["file"]) is not None
    assert Studio(tmp_path).image(image["id"])["name"] == "logo"  # read again
    studio.remove_image(image["id"])
    assert not (tmp_path / IMAGES_DIR / image["file"]).exists()


# The API and the pages

@pytest.fixture
def client(tmp_path):
    config, game = Config(), FakeGame()
    director = Director(config, game)
    director.run = lambda: asyncio.sleep(3600)
    portal = Portal("", tmp_path)
    app = create_app(config, director, game, None, portal, None, Studio(tmp_path), tmp_path)
    with TestClient(app, base_url=BASE) as c:
        c.config, c.director, c.folder, c.reader = config, director, tmp_path, portal
        yield c


def post(client, path, body):
    return client.post(path, json=body, headers=H)


def test_general_settings_saved_live_or_at_the_next_start(client):
    state = client.get("/api/impostazioni").json()
    names = [f["name"] for f in state["fields"]]
    assert "portal_url" in names and "visible_cars" in names
    port = next(f for f in state["fields"] if f["name"] == "port")
    assert port["label"] == "Porta della regia" and port["min"] == 1024
    reply = post(client, "/api/impostazioni",
                 {"visible_cars": 30, "portal_url": "https://x.test/r.json"})
    assert reply.json()["restart"] == ["Auto visibili"]
    assert client.config.visible_cars == 20  # the running one: at the next start
    assert client.config.portal_url == "https://x.test/r.json" == client.reader.url  # at once
    stored = json.loads((client.folder / "config.json").read_text("utf-8"))
    assert stored["visible_cars"] == 30
    assert config_module.load(client.folder).visible_cars == 30
    field = next(f for f in client.get("/api/impostazioni").json()["fields"]
                 if f["name"] == "visible_cars")
    assert field["restart"] is True
    bad = post(client, "/api/impostazioni", {"port": 10})
    assert bad.status_code == 400 and "Porta della regia" in bad.json()["detail"]


def test_transitions_reach_the_pages_and_the_replay_cut(client):
    assert client.director.wipe_s == 0.6
    reply = post(client, "/api/transizioni", {"replay": {"style": "tendina", "s": 1.5},
                                              "curtain_in": {"style": "tendina", "s": 2}})
    assert reply.status_code == 200
    assert client.director.wipe_s == wipe_cut(1.5)
    assert client.get("/api/state").json()["transitions"]["curtain_in"]["s"] == 2
    assert client.get("/api/livelli").json()["transitions"]["replay"]["s"] == 1.5
    too_short = {"replay": {"style": "tendina", "s": 0.3}}
    assert post(client, "/api/transizioni", too_short).status_code == 400


def test_popups_countdown_and_pictures_through_the_api(client):
    assert post(client, "/api/schede/manda", {"id": "prossimo-evento"}).status_code == 200
    layers = client.get("/api/livelli").json()
    view = layers["popup"]["current"]["view"]
    assert view["type"] == "evento" and view["event"] is None  # no site data: title only
    assert view["enter"] == {"style": "basso", "s": 0.5}
    assert post(client, "/api/schede/togli", {}).status_code == 200
    assert post(client, "/api/conto", {"action": "avvia"}).status_code == 200
    countdown = client.get("/api/livelli").json()["countdown"]
    assert countdown["title"] == "La diretta inizia tra" and countdown["left_ms"] > 590000
    assert post(client, "/api/conto", {"action": "boh"}).status_code == 400
    upload = client.post("/api/immagini", content=PNG,
                         headers={**H, "x-nome": "Logo%20MDS.png"})
    image = upload.json()["image"]
    assert image["name"] == "Logo MDS"
    assert client.get(image["url"]).headers["content-type"] == "image/png"
    assert client.get("/media/..%2Fgrafiche.json").status_code == 404
    refused = client.post("/api/immagini", content=b"MZ\x90\0", headers={**H, "x-nome": "a.exe"})
    assert refused.status_code == 400
    logo = {"image": image["id"], "corner": "basso-destra"}
    assert post(client, "/api/logo", logo).status_code == 200
    assert post(client, "/api/grafica", {"image": image["id"]}).status_code == 200
    layers = client.get("/api/livelli").json()
    assert layers["bug"]["corner"] == "basso-destra" and layers["picture"]["url"] == image["url"]
    assert post(client, f"/api/immagini/{image['id']}/elimina", {}).status_code == 200
    layers = client.get("/api/livelli").json()
    assert layers["bug"] is None and layers["picture"] is None
    assert client.post("/api/schede/togli", json={}).status_code == 403  # header needed


def test_the_new_pages(client):
    for path in ("/impostazioni", "/popup", "/countdown"):
        assert client.get(path).status_code == 200
    assert "frame-ancestors 'self'" in client.get("/popup").headers["content-security-policy"]
