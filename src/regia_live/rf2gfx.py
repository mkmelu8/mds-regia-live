"""rFactor 2's own broadcast graphics, driven the way its control panel drives them.

The game keeps one object with every graphic (tower, driver box, battle, results, replay wipe...)
at /webdata/overlays: the control panel at localhost:5397/overlays/controlpanel.html changes it and
posts it back whole. With "ingameOverlay" visible the game draws the graphics on its own picture,
so OBS capturing the game gets camera, replay and graphics in one image.

rf2_overlays.json is the panel's starting object (BroadcastService.getDefaultElementConfig in the
game's overlays folder, December 2022 version). The rules below copy the panel's own: turning one
graphic on turns off those it clashes with. Protocol not documented by Studio 397: DA VERIFICARE
on a spectator client.
"""

import copy
import json
from pathlib import Path
from typing import Any

DEFAULTS = Path(__file__).with_name("rf2_overlays.json")

# What the director sees, in Italian, in the order of the buttons.
LABELS = {
    "standingsTower": "Torre",
    "sessionInfo": "Sessione",
    "driverInfo": "Box pilota",
    "battleBox": "Duello",
    "extendedBattleBox": "Gruppo",
    "qualifyingBox": "Qualifica",
    "standingsTicker": "Banner",
    "raceUpdateBox": "Aggiornamenti",
    "startingOrder": "Griglia",
    "midraceResults": "Classifica",
    "sessionResults": "Risultati",
    "introSlide": "Intro",
    "eventSlide": "Evento",
    "countdown": "Countdown",
    "scheduleSlide": "Calendario",
    "seasonStandings": "Campionato",
    "inraceSeasonStandings": "Camp. gara",
    "videoSlide": "Video",
    "broll": "B-roll",
}
# The buttons in the controls panel, row by row (Mirko, 2026-12-18). The race update box has no
# button: it goes on and off with the session box, as in the game's panel.
ROWS = [
    ["sessionInfo", "standingsTower", "standingsTicker"],
    ["battleBox", "extendedBattleBox"],
    ["driverInfo", "qualifyingBox"],
    ["countdown", "introSlide", "eventSlide"],
    ["scheduleSlide", "seasonStandings", "inraceSeasonStandings"],
    ["videoSlide", "broll"],
    ["startingOrder", "midraceResults", "sessionResults"],
]
# Driver box options, shared by the other boxes with a driver in them (battle, qualifying, results)
ENTRY_INFO = {
    "driverAndTeam": "Pilota + squadra",
    "driverAndDescription": "Pilota + descr.",
    "teamAndDescription": "Squadra + descr.",
}
# Graphics the regia turns on by itself when a session starts, if the director wants it: a
# proposal (2026-12-19), Mirko to confirm. All the others go off, the in-game switch stays.
BY_SESSION = {
    "practice": ["sessionInfo", "standingsTower"],
    "qualifying": ["sessionInfo", "standingsTower", "qualifyingBox"],
    "race": ["sessionInfo", "standingsTower"],
}
IN_GAME = "ingameOverlay"
REPLAY = "replayTransition"
PAUSE_S = 1.0  # the panel lets a graphic slide out before the next one slides in
# The replay wipe covers the cut: jump back in time, or back to live, once it covers the screen.
# Timed on the MDS wipe in package/overlay-MDS/custom.css (0.8 s each way, screen covered from 0.1 s
# to 0.7 s), plus up to half a second before the game notices the change (it reads the graphics'
# state every 500 ms): a cut at 0.6 s falls under the wipe either way. DA VERIFICARE in game.
WIPE_S = 0.6
LIVE_WIPE_S = 0.6


def defaults() -> dict[str, Any]:
    return json.loads(DEFAULTS.read_text("utf-8"))


def _elements(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [v for v in state.values() if isinstance(v, dict) and "key" in v and "visible" in v]


def disable_others(state: dict[str, Any], key: str) -> bool:
    """The panel's disableOtherOverlays: True if something was turned off."""
    current = state[key]
    rule = current.get("disableOverlays")
    if not rule:
        return False
    changed = False
    for other in _elements(state):
        if other["key"] == key or other.get("disallowAutomaticDisabling"):
            continue
        theirs = other.get("disableOverlays")
        if isinstance(theirs, dict) and theirs.get("group") == "all":
            if key not in (theirs.get("except") or []) and other["visible"]:
                other["visible"] = False
                changed = True
    if isinstance(rule, dict) and rule.get("group") == "all":
        keep = rule.get("except") or []
        for other in _elements(state):
            if other["key"] in (key, *keep) or other.get("disallowAutomaticDisabling"):
                continue
            if other["visible"]:
                other["visible"] = False
                changed = True
    elif isinstance(rule, list):
        for name in rule:
            other = state.get(name)
            if isinstance(other, dict) and other.get("visible"):
                other["visible"] = False
                changed = True
    return changed


def enable_others(state: dict[str, Any], key: str) -> None:
    for name in (state[key].get("enableOverlays") or {}).get("overlays", []):
        if isinstance(state.get(name), dict):
            state[name]["visible"] = True


class Graphics:
    """The director's copy of the game's graphics object."""

    def __init__(self) -> None:
        self.state: dict[str, Any] | None = None
        self._before_replay: list[str] = []

    def adopt(self, from_game: dict[str, Any] | None, custom: str | None = None) -> None:
        """Start from what the game already has, else from the panel's defaults."""
        state = from_game if isinstance(from_game, dict) and REPLAY in from_game else defaults()
        if custom and not state.get("selectedCustomOverlay"):
            state["selectedCustomOverlay"] = custom
        self.state = state

    def visible(self) -> dict[str, bool]:
        if not self.state:
            return {}
        return {e["key"]: bool(e["visible"]) for e in _elements(self.state)}

    def toggle(self, key: str) -> list[dict[str, Any]]:
        """The objects to post, in order, with PAUSE_S between them."""
        if not self.state or key not in self.state or key == REPLAY:
            raise ValueError("Grafica sconosciuta")
        target = self.state[key]
        turning_on = not target["visible"]
        steps = []
        rule = target.get("disableOverlays")
        instantly = not isinstance(rule, dict) or rule.get("disableInstantly") is not False
        if turning_on and instantly and disable_others(self.state, key):
            steps.append(copy.deepcopy(self.state))
        target["visible"] = turning_on
        if key == "sessionInfo" and isinstance(self.state.get("raceUpdateBox"), dict):
            self.state["raceUpdateBox"]["visible"] = turning_on  # the panel ties them together
        steps.append(copy.deepcopy(self.state))
        return steps

    def only(self, keys: list[str]) -> dict[str, Any]:
        """These graphics on, the others off (the in-game switch and the replay wipe untouched)."""
        assert self.state
        wanted = set(keys)
        if "sessionInfo" in wanted:
            wanted.add("raceUpdateBox")  # the panel ties them together
        for element in _elements(self.state):
            if element["key"] in (IN_GAME, REPLAY) or element.get("disallowAutomaticDisabling"):
                continue
            element["visible"] = element["key"] in wanted
        return copy.deepcopy(self.state)

    def driver_options(self) -> dict[str, Any]:
        settings = ((self.state or {}).get("driverInfo") or {}).get("settings") or {}
        return {
            "car_data": bool(settings.get("showCarData")),
            "entry_info": settings.get("entryInfo") or "driverAndTeam",
        }

    def set_driver_options(self, car_data: bool | None, entry_info: str | None) -> dict[str, Any]:
        """The driver box's "car data" and which names it shows."""
        if not self.state or not isinstance(self.state.get("driverInfo"), dict):
            raise ValueError("Grafica sconosciuta")
        if entry_info is not None and entry_info not in ENTRY_INFO:
            raise ValueError("Scelta sconosciuta")
        settings = self.state["driverInfo"].setdefault("settings", {})
        if car_data is not None:
            settings["showCarData"] = bool(car_data)
        if entry_info is not None:
            settings["entryInfo"] = entry_info
        return copy.deepcopy(self.state)

    def replay_wipe(self) -> dict[str, Any]:
        """First step of a replay: remember what is on, start the wipe."""
        assert self.state
        if not self.state[REPLAY].get("replayIsActive"):
            self._before_replay = [k for k, on in self.visible().items() if on and k != REPLAY]
        self.state[REPLAY]["visible"] = True
        return copy.deepcopy(self.state)

    def replay_on(self) -> dict[str, Any]:
        """Second step, once the game is in the replay: only the replay graphics stay."""
        assert self.state
        self.state[REPLAY]["replayIsActive"] = True
        disable_others(self.state, REPLAY)
        enable_others(self.state, REPLAY)
        return copy.deepcopy(self.state)

    def replay_off(self) -> list[dict[str, Any]]:
        """Back to live: wipe out, then what was on before comes back."""
        assert self.state
        self.state[REPLAY]["visible"] = False
        self.state[REPLAY]["replayIsActive"] = False
        first = copy.deepcopy(self.state)
        for element in _elements(self.state):
            if element["key"] in self._before_replay:
                element["visible"] = True
            elif element["key"] in ("sessionInfo", "driverInfo"):
                element["visible"] = False
        return [first, copy.deepcopy(self.state)]
