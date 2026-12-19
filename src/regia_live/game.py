"""The spectator client's own web interface (port 5397 in rF2): who is on camera, the
running order, the camera commands and the replay commands.

Field names come from the swagger of the real server; the answers of a client that joined
as a spectator are DA VERIFICARE.
"""

import http.client
import json
import math
import urllib.request
from typing import Any

MAX_BYTES = 2_000_000
CAMERAS = {
    "trackside": ("Bordo pista", "SCV_TRACKSIDE"),
    "cockpit": ("Abitacolo", "SCV_COCKPIT"),
    "nose": ("Muso", "SCV_NOSECAM"),
    "chase": ("Insegui", "SCV_SWINGMAN"),
}
SESSIONS = {
    "TESTDAY": ("practice", "Prove"),
    "PRACTICE": ("practice", "Prove libere"),
    "QUALIFY": ("qualifying", "Qualifica"),
    "WARMUP": ("practice", "Warm up"),
    "RACE": ("race", "Gara"),
}
# Graphics that show a list the control panel saves for them: grid, standings, results.
DATA_GRAPHICS = ("startingOrder", "midraceResults", "sessionResults")
OUT = {"FSTAT_DNF": "RIT", "FSTAT_DQ": "SQ"}
NO_LAP_LIMIT = 100_000


class GameError(Exception):
    """The game is unreachable or refused a command. The message is shown to the operator."""


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _whole(value: Any) -> int:
    return int(_number(value) or 0)


def _time(value: Any) -> float | None:
    """rF2 writes -1 or 0 for a time that does not exist."""
    number = _number(value)
    return number if number and number > 0 else None


def _vector(value: Any) -> tuple[float, float, float] | None:
    """rF2 writes vectors as {x, y, z}; a list is accepted too."""
    if isinstance(value, dict):
        value = [value.get(k) for k in ("x", "y", "z")]
    if isinstance(value, list) and len(value) == 3:
        numbers = [_number(v) for v in value]
        if all(n is not None for n in numbers):
            return numbers[0], numbers[1], numbers[2]  # type: ignore[return-value]
    return None


def _speed(value: Any) -> float | None:
    """Metres per second, from a number, {velocity: n} or a vector. DA VERIFICARE on a client."""
    if isinstance(value, dict) and "velocity" in value:
        value = value["velocity"]
    if (number := _number(value)) is not None:
        return abs(number)
    vector = _vector(value)
    return math.hypot(*vector) if vector else None


def car(raw: dict[str, Any]) -> dict[str, Any]:
    """Only what the graphics need: Steam IDs never leave this function."""
    return {
        "slot": raw["slotID"],
        "driver": _text(raw.get("driverName")),
        "number": _text(raw.get("carNumber")),
        "team": _text(raw.get("fullTeamName")),
        "class": _text(raw.get("carClass")),
        "position": _whole(raw.get("position")),
        "grid": _whole(raw.get("qualification")),
        "laps": _whole(raw.get("lapsCompleted")),
        "gap": _number(raw.get("timeBehindLeader")) or 0.0,
        "gap_laps": _whole(raw.get("lapsBehindLeader")),
        "interval": _number(raw.get("timeBehindNext")) or 0.0,
        "interval_laps": _whole(raw.get("lapsBehindNext")),
        "best": _time(raw.get("bestLapTime")),
        "last": _time(raw.get("lastLapTime")),
        "pit": bool(raw.get("pitting")) or bool(raw.get("inGarageStall")),
        "done": raw.get("finishStatus") == "FSTAT_FINISHED",
        "out": OUT.get(_text(raw.get("finishStatus")), ""),
        "focus": raw.get("hasFocus") is True,
        # For the incident detector: never shown.
        "lateral": _number(raw.get("pathLateral")),
        "edge": _number(raw.get("trackEdge")),
        "speed": _speed(raw.get("carVelocity")),
        "place": _vector(raw.get("carPosition")),
        "distance": _number(raw.get("lapDistance")),
        "control": _whole(raw.get("inControl")),
    }


def snapshot(info: Any, standings: Any) -> dict[str, Any]:
    info = info if isinstance(info, dict) else {}
    rows = standings if isinstance(standings, list) else []
    cars = [car(r) for r in rows if isinstance(r, dict) and isinstance(r.get("slotID"), int)]
    cars.sort(key=lambda c: (c["position"] or 999, c["slot"]))
    kind, label = SESSIONS.get(_text(info.get("session")).rstrip("0123456789"), ("", ""))
    now, end = _number(info.get("currentEventTime")), _number(info.get("endEventTime"))
    laps, phase = _number(info.get("maximumLaps")), _number(info.get("gamePhase"))
    return {
        "track": _text(info.get("trackName")),
        "session": kind,
        "session_label": label,
        "phase": int(phase) if phase is not None else None,
        "now": now,
        "time_left": max(0, round(end - now)) if now is not None and end and end > 0 else None,
        "laps_total": int(laps) if laps and 0 < laps < NO_LAP_LIMIT else None,
        "air_temp": _number(info.get("ambientTemp")),
        "track_temp": _number(info.get("trackTemp")),
        "rain": _number(info.get("raining")),
        "cars": cars,
    }


class GameLink:
    """Blocking: call in a thread. Only the fixed paths below are ever requested."""

    def __init__(self, host: str, port: int):
        self._base = f"http://{host}:{port}"
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _request(self, path: str, method: str = "GET", data: bytes | None = None) -> bytes:
        request = urllib.request.Request(self._base + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "text/plain")  # as the game's own panel sends it
        try:
            with self._open(request, timeout=2) as reply:
                body = reply.read(MAX_BYTES + 1)
        except (OSError, http.client.HTTPException) as exc:
            raise GameError("Il gioco non risponde") from exc
        if len(body) > MAX_BYTES:
            raise GameError("Risposta del gioco troppo grande")
        return body

    def read(self) -> dict[str, Any] | None:
        try:
            info = json.loads(self._request("/rest/watch/sessionInfo"))
            data = snapshot(info, json.loads(self._request("/rest/watch/standings")))
            if data["cars"] and not any(c["focus"] for c in data["cars"]):
                slot = json.loads(self._request("/rest/watch/focus"))
                for c in data["cars"]:
                    c["focus"] = c["slot"] == slot
        except (GameError, ValueError):
            return None
        return data

    def focus(self, slot: int) -> None:
        self._request(f"/rest/watch/focus/{int(slot)}", "PUT")

    def camera(self, name: str) -> None:
        self._request(f"/rest/watch/focus/{CAMERAS[name][1]}/GROUP1/false", "PUT")

    # Replay: the game's own instant replay. Whether a spectator client accepts these
    # commands during an online race is DA VERIFICARE.

    def replay_active(self) -> bool:
        return json.loads(self._request("/rest/watch/replay/isActive")) is True

    def replay(self, on: bool) -> None:
        if self.replay_active() != on:
            self._request("/rest/watch/replay/toggleActive", "PUT")

    def replay_time(self, seconds: float) -> None:
        self._request(f"/rest/watch/replayTime/{max(0.0, seconds):.2f}", "PUT")

    def replay_play(self, slow: bool = False) -> None:
        command = "VCRCOMMAND_SLOW" if slow else "VCRCOMMAND_PLAY"
        self._request(f"/rest/watch/replayCommand/{command}", "PUT")

    # The game's broadcast graphics (see rf2gfx): one object, read and written whole.

    def overlays_read(self) -> dict[str, Any] | None:
        """None when the game has none yet (it answers 404 until a panel writes one)."""
        try:
            return json.loads(self._request("/webdata/overlays"))
        except (GameError, ValueError):
            return None

    def overlays_custom(self) -> str | None:
        """The league's own graphics folder named in overlays-config.json, if it exists."""
        try:
            name = json.loads(self._request("/overlays/overlays-config.json")).get("customConfig")
            folders = json.loads(self._request("/overlays/overlays-list.json"))
        except (GameError, ValueError, AttributeError):
            return None
        return name if name and name in folders else None

    def overlays_write(self, state: dict[str, Any]) -> None:
        self._request("/webdata/overlays", "POST", json.dumps(state).encode("utf-8"))

    def _post(self, path: str, data: Any) -> None:
        self._request(path, "POST", json.dumps(data).encode("utf-8"))

    def graphic_data(self, key: str) -> str | None:
        """Hand the game the list a graphic shows, as the game's control panel does when its
        button is pressed: the grid, the standings and the results don't read the race by
        themselves, they show what the panel saved under /webdata (empty: only the title).
        For the results, returns the session's name, which the graphic must be set to."""
        if key not in DATA_GRAPHICS:
            return None
        info = json.loads(self._request("/rest/watch/sessionInfo"))
        rows = json.loads(self._request("/rest/watch/standings"))
        rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        rows.sort(key=lambda r: _whole(r.get("position")) or 999)
        if key != "sessionResults":
            self._post(f"/webdata/{key}", rows)
            return None
        session = _text(info.get("session") if isinstance(info, dict) else "")
        if not session.isalnum():
            raise GameError("Sessione del gioco sconosciuta")
        self._post(f"/webdata/results/{session}", rows)
        try:
            names = json.loads(self._request("/webdata/resultSessions"))
        except (GameError, ValueError):
            names = []
        names = [n for n in names if isinstance(n, str)] if isinstance(names, list) else []
        self._post("/webdata/resultSessions", [*names, session] if session not in names else names)
        return session
