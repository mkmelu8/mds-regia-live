"""Drivers' site data for the OBS screens: reading, the copy on disk, the screens, the choices."""

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from regia_live.app import create_app
from regia_live.config import Config
from regia_live.director import Director
from regia_live.portal import CACHE_FILE, Portal, PortalError
from regia_live.screens import CHOICES_FILE, Choices, catalogue, check_lineups, resolve
from regia_live.simulator import FakeGame

SAMPLE = Path(__file__).parent / "data" / "regia-esempio.json"
URL = "https://portale.example/regia.json"
H = {"X-Regia": "1"}
BASE = "http://127.0.0.1:8097"


def sample() -> dict:
    return json.loads(SAMPLE.read_text("utf-8"))


class Site:
    """The site, as the regia sees it: a body, or no answer."""

    def __init__(self, body):
        self.body, self.calls = body, 0

    def __call__(self, url, timeout):
        self.calls += 1
        assert url == URL and timeout <= 10
        if isinstance(self.body, Exception):
            raise self.body
        return self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()


def portal(tmp_path, body=None) -> tuple[Portal, Site]:
    site = Site(sample() if body is None else body)
    return Portal(URL, tmp_path, fetcher=site), site


# Reading and the copy on disk

def test_reads_the_site_and_keeps_a_copy_for_the_next_start(tmp_path):
    p, site = portal(tmp_path)
    assert p.refresh() is True and site.calls == 1
    assert p.data["live"][0]["title"] == "Legends Cars a Oulton Park"
    assert p.status()["has_data"] and p.status()["error"] == ""
    assert (tmp_path / CACHE_FILE).exists()
    again = Portal(URL, tmp_path, fetcher=Site(PortalError("giù")))
    assert again.data["live"][0]["id"] == 51 and again.updated_at == p.updated_at


def test_without_the_site_the_last_reading_stays(tmp_path):
    p, site = portal(tmp_path)
    p.refresh()
    site.body = PortalError("il sito non risponde (timed out)")
    assert p.refresh() is False
    assert p.data["next"][0]["id"] == 52  # still the old one
    assert "non risponde" in p.error and "Resta la lettura delle" in p.error
    site.body = sample()
    assert p.refresh() is True and p.error == ""


def test_not_json_is_an_error_not_a_crash(tmp_path):
    p, _ = portal(tmp_path, b"<html>errore 500</html>")
    assert p.refresh() is False and "non è JSON" in p.error and p.data is None


def test_another_version_is_refused_with_a_warning(tmp_path):
    p, site = portal(tmp_path)
    p.refresh()
    site.body = {**sample(), "version": 2, "live": []}
    assert p.refresh() is False
    assert "versione 2" in p.warning and p.data["live"]  # the version-1 copy stays
    (tmp_path / CACHE_FILE).write_text(json.dumps({"data": {"version": 3}}), "utf-8")
    assert Portal(URL, tmp_path).data is None


def test_null_and_unknown_fields_are_tolerated(tmp_path):
    body = sample()
    body.update(live=None, site=None, rankings=None, season=None)
    body["competitions"] = [None, {"id": ""}, {"id": True}]
    body["next"][0].update(sessions=None, image_url="javascript:alert(1)", results=None)
    body["next"].append("non un evento")
    body["last"][0]["results"][0]["avatar_url"] = 12
    p, _ = portal(tmp_path, body)
    assert p.refresh() is True
    d = p.data
    assert d["live"] == [] and d["competitions"] == [] and d["rankings"]["dr"] == []
    assert d["site"]["logo_url"] is None and d["season"] == {}
    assert d["next"][0]["sessions"] == [] and d["next"][0]["image_url"] is None
    assert len(d["next"]) == 5 and d["next"][0]["campo_nuovo_sconosciuto"] == {"x": 1}
    assert d["last"][0]["results"][0]["avatar_url"] is None
    assert catalogue(d)  # and every screen still works out
    for screen in catalogue(d):
        resolve(screen["key"], d, Choices(None).options(screen["key"]))


def test_an_empty_address_turns_it_off(tmp_path):
    p = Portal("", tmp_path, fetcher=Site(sample()))
    assert p.refresh() is False and p.status()["enabled"] is False


def test_the_address_must_be_a_web_address():
    with pytest.raises(ValueError):
        Config(portal_url="file:///c:/x.json").check()
    Config(portal_url="").check()


# The screens

def data() -> dict:
    p = Portal(URL, None, fetcher=Site(sample()))
    p.refresh()
    return p.data


def test_upcoming_events_with_rows_and_types():
    d = data()
    options = Choices(None).options("prossimi")
    assert len(resolve("prossimi", d, options)["events"]) == 5
    picked = resolve("prossimi", d, {**options, "rows": 2, "types": ["hotlap"]})
    assert [e["id"] for e in picked["events"]] == [52, 56]
    assert "missing" in resolve("prossimi", d, {**options, "types": []})


def test_standings_follow_the_event_on_now():
    d = data()
    choices = Choices(None)
    auto = resolve("classifica:auto", d, choices.options("classifica:auto"))
    assert auto["competition"]["id"] == 7 and len(auto["competition"]["standings"]) == 10
    only_hotlap = {**choices.options("classifica:auto"), "types": ["hotlap"]}
    assert resolve("classifica:auto", d, only_hotlap)["competition"]["id"] == 8
    plain = {**choices.options("classifica:10"), "rows": 20, "avatars": False, "teams": False}
    rows = resolve("classifica:10", d, plain)["competition"]["standings"]
    assert len(rows) == 15 and all(r["avatar_url"] is None and r["team"] is None for r in rows)
    assert "missing" in resolve("classifica:99", d, plain)


def test_driver_rankings_event_results_and_summary():
    d = data()
    o = Choices(None).options
    assert resolve("piloti:dr", d, o("piloti:dr"))["rows"][0]["value"] == "1800"
    assert "non la pubblica" in resolve("piloti:ta", d, o("piloti:ta"))["missing"]
    assert resolve("evento:auto", d, o("evento:auto"))["event"]["id"] == 51  # on now
    no_4fun = {**o("evento:auto"), "types": ["campionato"]}
    assert resolve("evento:auto", d, no_4fun)["event"]["id"] == 53
    assert resolve("evento:45", d, o("evento:45"))["event"]["status"] == "concluso"
    last = resolve("risultati:ultimo", d, {**o("risultati:ultimo"), "rows": 5})
    assert last["event"]["id"] == 45 and len(last["event"]["results"]) == 5
    assert "missing" in resolve("risultati:52", d, o("risultati:52"))  # not run yet
    summary = resolve("riepilogo", d, o("riepilogo"))
    assert summary["season"]["pilots"] == 38 and summary["competitions"] == 3
    assert resolve("prossimi", None, o("prossimi"))["missing"]
    assert resolve("../x", d, {})["missing"]


def test_the_list_of_screens_comes_from_the_data():
    keys = [s["key"] for s in catalogue(data())]
    assert keys[:4] == ["prossimi", "riepilogo", "evento:auto", "classifica:auto"]
    for key in ("evento:51", "evento:56", "classifica:7", "classifica:10", "piloti:dr",
                "piloti:sr", "risultati:ultimo", "risultati:45", "risultati:44"):
        assert key in keys
    assert "piloti:ta" not in keys  # the site has no TA ranking in the sample
    assert [s["key"] for s in catalogue(None)][:4] == keys[:4]


# The director's choices

def test_choices_start_from_sensible_defaults_and_stay(tmp_path):
    choices = Choices(tmp_path)
    assert [lu["name"] for lu in choices.data["lineups"]] == ["Pre-diretta", "Pausa"]
    assert choices.data["curtain"] == "pre-diretta"
    assert choices.options("classifica:7") == {
        "rows": 10, "types": ["timeattack", "hotlap", "4fun", "campionato"],
        "avatars": True, "teams": True,
    }
    choices.set_options("classifica:7", {"rows": 15, "teams": False})
    choices.set_lineups(
        [{"name": "Pausa lunga", "items": [{"key": "prossimi", "seconds": 20}]},
         {"id": "pausa", "name": "Pausa", "items": []}],
        curtain="pausa-lunga",
    )
    again = Choices(tmp_path)
    kept = again.options("classifica:7")
    assert kept["rows"] == 15 and not kept["teams"]
    assert [lu["id"] for lu in again.data["lineups"]] == ["pausa-lunga", "pausa"]
    assert again.lineup(None)["name"] == "Pausa lunga"
    again.set_lineups([again.data["lineups"][1]])  # the curtain's one is deleted
    assert again.data["curtain"] == "" and again.lineup(None) is None


def test_choices_are_checked(tmp_path):
    choices = Choices(tmp_path)
    for options in ({"rows": 0}, {"rows": "5"}, {"types": ["gt3"]}, {"avatars": 1}, {"x": 1}):
        with pytest.raises(ValueError):
            choices.set_options("classifica:7", options)
    with pytest.raises(ValueError):
        choices.set_options("../../x", {})
    bad = [
        [{"name": "", "items": []}],
        [{"name": "A", "items": [{"key": "boh", "seconds": 10}]}],
        [{"name": "A", "items": [{"key": "prossimi", "seconds": 1}]}],
        [{"name": "A" * 41, "items": []}],
        "non una lista",
    ]
    for lineups in bad:
        with pytest.raises(ValueError):
            choices.set_lineups(lineups)
    assert not (tmp_path / CHOICES_FILE).exists()  # nothing saved by the refused ones
    two = check_lineups([{"name": "Così è", "items": []}, {"name": "Così è", "items": []}])
    assert [lu["id"] for lu in two] == ["cosi-e", "cosi-e-2"]


def test_a_broken_choices_file_means_the_defaults(tmp_path):
    (tmp_path / CHOICES_FILE).write_text("{non json", "utf-8")
    assert Choices(tmp_path).data["curtain"] == "pre-diretta"
    (tmp_path / CHOICES_FILE).write_text(json.dumps({"lineups": [{"name": 5}]}), "utf-8")
    assert len(Choices(tmp_path).data["lineups"]) == 2


# The API and the pages

@pytest.fixture
def client(tmp_path):
    config, game = Config(), FakeGame()
    director = Director(config, game)
    director.run = lambda: asyncio.sleep(3600)
    p, site = portal(tmp_path)
    p.refresh()
    app = create_app(config, director, game, None, p, Choices(tmp_path))
    with TestClient(app, base_url=BASE) as c:
        c.site, c.folder = site, tmp_path
        yield c


def post(client, path, body):
    return client.post(path, json=body, headers=H)


def test_state_of_the_reading_and_the_screens(client):
    state = client.get("/api/portale").json()
    assert state["enabled"] and state["has_data"] and state["error"] == ""
    assert state["generated_at"] == "2026-12-23T21:40:00+01:00"
    assert any(s["key"] == "classifica:7" and s["options"]["rows"] == 10 for s in state["screens"])
    assert state["curtain"] == "pre-diretta" and state["on_air"]["key"] is None
    screen = client.get("/api/portale/schermata", params={"key": "piloti:sr"}).json()
    assert screen["rows"][0]["value"] == "3,90" and screen["site"]["name"] == "MDS-Portal"


def test_choosing_what_goes_on_air(client):
    assert client.get("/api/portale/onda").json()["items"] == []
    assert post(client, "/api/portale/onda", {"key": "classifica:7"}).status_code == 200
    on = client.get("/api/portale/onda").json()
    assert [i["key"] for i in on["items"]] == ["classifica:7"]
    assert client.get("/api/portale").json()["on_air"]["label"] == "4Fun 2026"
    assert post(client, "/api/portale/onda", {"lineup": "pre-diretta"}).status_code == 200
    on2 = client.get("/api/portale/onda").json()
    assert on2["seq"] > on["seq"] and on2["lineup"] == "pre-diretta"
    # the curtain's card is left out of /schermo, and so are the screens without data
    assert [i["key"] for i in on2["items"]] == [
        "prossimi", "evento:auto", "classifica:auto", "piloti:dr", "riepilogo"]
    assert all(i["seconds"] >= 4 for i in on2["items"])
    assert post(client, "/api/portale/onda", {}).status_code == 200
    assert client.get("/api/portale/onda").json()["items"] == []
    assert post(client, "/api/portale/onda", {"lineup": "nessuna"}).status_code == 400
    assert post(client, "/api/portale/onda", {"key": "cartello"}).status_code == 400
    assert client.post("/api/portale/onda", json={"key": "prossimi"}).status_code == 403


def test_the_curtain_plays_its_running_order(client):
    curtain = client.get("/api/portale/scaletta").json()
    assert curtain["name"] == "Pre-diretta" and curtain["items"][0]["key"] == "cartello"
    reply = post(client, "/api/portale/scalette", {
        "lineups": [{"name": "Solo classifiche", "items": [
            {"key": "classifica:8", "seconds": 10}, {"key": "piloti:ta", "seconds": 10}]}],
        "curtain": "solo-classifiche",
    })
    assert reply.status_code == 200 and reply.json()["curtain"] == "solo-classifiche"
    items = client.get("/api/portale/scaletta").json()["items"]
    assert [i["key"] for i in items] == ["classifica:8"]  # no TA ranking on the site
    saved = json.loads((client.folder / CHOICES_FILE).read_text("utf-8"))
    assert saved["lineups"][0]["name"] == "Solo classifiche"


def test_deleting_the_running_order_on_air_takes_it_off(client):
    post(client, "/api/portale/onda", {"lineup": "pausa"})
    post(client, "/api/portale/scalette", {"lineups": []})
    assert client.get("/api/portale/onda").json()["lineup"] is None
    assert client.get("/api/portale/scaletta").json()["items"] == []


def test_options_are_saved_and_used(client):
    reply = post(client, "/api/portale/opzioni", {"key": "prossimi", "options": {"rows": 3}})
    assert reply.status_code == 200 and reply.json()["options"]["rows"] == 3
    events = client.get("/api/portale/schermata", params={"key": "prossimi"}).json()["events"]
    assert len(events) == 3
    bad = post(client, "/api/portale/opzioni", {"key": "prossimi", "options": {"rows": 99}})
    assert bad.status_code == 400 and "Righe" in bad.json()["detail"]


def test_refresh_now(client):
    calls = client.site.calls
    assert post(client, "/api/portale/aggiorna", {}).json()["has_data"]
    assert client.site.calls == calls + 1


def test_the_pages_for_obs_and_for_composing(client):
    for path in ("/schermo", "/schermo/prossimi", "/schermo/classifica?id=7", "/portale"):
        assert client.get(path).status_code == 200
    csp = client.get("/schermo/piloti").headers["content-security-policy"]
    assert "img-src 'self' https:" in csp and "frame-ancestors 'self'" in csp
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]
    assert client.get("/schermo/cartello").status_code == 404
    assert client.get("/schermo/nulla").status_code == 404
    assert "/static/schermo-render.js" in client.get("/sipario").text


def test_competition_ids_from_the_site_are_text() -> None:
    # Site ids are text («serie1»): reading, keys, lookups and "auto" must keep them.
    raw = sample()
    for comp in raw["competitions"]:
        comp["id"] = f"serie{comp['id']}"
    for event in raw["live"] + raw["next"] + raw["last"]:
        if event.get("competition_id") is not None:
            event["competition_id"] = f"serie{event['competition_id']}"
    body = json.dumps(raw).encode("utf-8")
    p = Portal(URL, None, fetcher=Site(body))
    p.refresh()
    d = p.data
    assert len(d["competitions"]) == len(raw["competitions"])
    shown = resolve("classifica:serie10", d, {"rows": 10})
    assert shown["competition"]["id"] == "serie10"
    assert "competition" in resolve("classifica:auto", d, {"rows": 10})
    assert "missing" in resolve("classifica:serie99", d, {"rows": 10})
    assert "classifica:serie10" in [s["key"] for s in catalogue(d)]
