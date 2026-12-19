"""The director: who is on camera, which marks go on the timeline, which replays go on air.

The automatic camera is the rF2autocam plugin's own. When the director picks a car the
plugin is switched off with Ctrl+A, and back on when the camera is given back to it.
Replays are the game's: the program jumps into the instant replay at the start of a mark,
plays it, and comes back to the live race.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from .config import Config
from .game import CAMERAS, DATA_GRAPHICS, GameError
from .marks import WATCHED, Detector, Mark, MarkBook
from .moments import Watcher
from .rf2gfx import (
    BY_SESSION,
    ENTRY_INFO,
    IN_GAME,
    LABELS,
    LIVE_WIPE_S,
    PAUSE_S,
    ROWS,
    WIPE_S,
    Graphics,
)

log = logging.getLogger(__name__)

GREEN = 5
SETTLE_S = 4  # an automatic replay waits for the incident to be over...
FRESH_S = 40  # ...and does not show what is too old to matter any more
REFUSED_AFTER = 4
LOST_AFTER = 3  # ticks without the game (half a second each) before the curtain comes down
CURTAIN_S = 6  # the curtain stays this long once the game answers again in the new session


@dataclass(frozen=True)
class Settings:
    replay_auto: bool = False
    replay_min: int = 75
    """Automatic replays: only marks scoring at least this."""
    replay_s: int = 14
    preroll_s: int = 10
    cooldown_s: int = 45
    slow: bool = False
    session_gfx: bool = False
    """At each new session, the graphics of BY_SESSION."""
    curtain_auto: bool = True
    """The curtain (page /sipario, in OBS over the game) covers the change of session."""

    LIMITS = {
        "replay_min": (0, 100),
        "replay_s": (5, 40),
        "preroll_s": (3, 20),
        "cooldown_s": (0, 600),
    }

    def updated(self, changes: dict[str, Any]) -> "Settings":
        names = {f.name for f in fields(self)}
        for key, value in changes.items():
            if key not in names:
                raise ValueError(f"Impostazione sconosciuta: {key}")
            if key in self.LIMITS:
                low, high = self.LIMITS[key]
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"{key}: un numero intero da {low} a {high}")
            elif type(value) is not bool:
                raise ValueError(f"{key}: sì o no")
        return replace(self, **changes)


@dataclass
class OnAir:
    mark: Mark
    started: float
    until: float
    slot: int | None = None
    """Car on camera in the replay."""


class Director:
    def __init__(
        self,
        config: Config,
        game: Any,
        settings_path: Path | None = None,
        name_of: Callable[[str], str] = lambda driver: driver,
        clock: Callable[[], float] = time.monotonic,
        press_key: Callable[[], None] | None = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ):
        self._config, self._game = config, game
        self._path, self._clock = settings_path, clock
        self._press = press_key if config.plugin_hotkey else None
        self._sleep = sleep
        self.settings = self._load()
        self.watcher = Watcher(name_of)
        self.detector = Detector(name_of)
        self.book = MarkBook(self.settings.preroll_s)
        self.race: dict[str, Any] | None = None
        self.held: int | None = None
        """Car the director wants on camera; None: the plugin chooses."""
        self.plugin_on = True
        """What the program believes: the plugin does not say."""
        self.on_air: OnAir | None = None
        self.gfx = Graphics()
        """The game's own broadcast graphics, drawn by the game itself."""
        self.gfx_error = ""
        self.error = ""
        self.camera_refused = False
        self._missed = 0
        self._last_end: float | None = None
        self.curtain: dict[str, Any] | None = None
        """What the curtain shows; None: it is up, the game is on air."""
        self._session: tuple[str, str] | None = None
        self._lost = 0
        self._lock = asyncio.Lock()
        self.wipe_s, self.live_wipe_s = WIPE_S, LIVE_WIPE_S
        """When to cut under the game's replay wipe: set from the transitions (studio.py)."""

    def _load(self) -> Settings:
        if self._path and self._path.exists():
            try:
                stored = json.loads(self._path.read_text("utf-8"))
                known = {f.name for f in fields(Settings)}
                return Settings().updated({k: v for k, v in stored.items() if k in known})
            except (ValueError, OSError, AttributeError):
                log.warning("settings.json unreadable, using the defaults")
        return Settings()

    async def _call(self, command: Callable[..., Any], *args: Any) -> Any:
        try:
            return await asyncio.to_thread(command, *args)
        except GameError as exc:
            raise ValueError(str(exc)) from exc

    # Commands from the panel

    async def change_settings(self, changes: dict[str, Any]) -> None:
        async with self._lock:
            self.settings = self.settings.updated(changes)
            self.book.preroll = self.settings.preroll_s
            if self._path:
                self._path.write_text(json.dumps(asdict(self.settings), indent=2), "utf-8")

    async def _plugin(self, on: bool) -> None:
        if self._press and self.plugin_on != on:
            await asyncio.to_thread(self._press)
            self.plugin_on = on

    async def hold(self, slot: int | None) -> None:
        """Keep one car on camera, or give the camera back to the plugin."""
        async with self._lock:
            if slot is None:
                self.held = None
                if not self.on_air:
                    await self._plugin(True)
                return
            if not self.race or all(c["slot"] != slot for c in self.race["cars"]):
                raise ValueError("Questo pilota non è in pista")
            if self.on_air:
                self.on_air.slot = slot  # another car in the same replay
            else:
                self.held = slot
                await self._plugin(False)
            await self._call(self._game.focus, slot)
            self._missed, self.camera_refused = 0, False

    async def toggle_plugin(self) -> None:
        """When the program's count and the plugin disagree: one more Ctrl+A."""
        if not self._press:
            raise ValueError("Il tasto Ctrl+A è spento nelle impostazioni")
        await asyncio.to_thread(self._press)
        self.plugin_on = not self.plugin_on

    async def camera(self, name: str) -> None:
        if name not in CAMERAS:
            raise ValueError("Camera sconosciuta")
        await self._call(self._game.camera, name)

    async def graphic(self, key: str) -> None:
        """Turn one of the game's graphics on or off, as its control panel does."""
        async with self._lock:
            if not self.gfx.state:
                raise ValueError("Le grafiche del gioco non sono ancora pronte: il gioco è aperto?")
            if key in DATA_GRAPHICS and not self.gfx.visible().get(key):
                try:
                    session = await asyncio.to_thread(self._game.graphic_data, key)
                except (GameError, ValueError) as exc:
                    raise ValueError("Il gioco non ha dato la classifica: riprova") from exc
                if session:
                    self.gfx.state[key].setdefault("settings", {})["selectedSession"] = session
            for i, state in enumerate(self.gfx.toggle(key)):
                if i:
                    await self._sleep(PAUSE_S)
                await self._write_gfx(state)

    async def driver_options(self, car_data: bool | None, entry_info: str | None) -> None:
        async with self._lock:
            if not self.gfx.state:
                raise ValueError("Le grafiche del gioco non sono ancora pronte: il gioco è aperto?")
            await self._write_gfx(self.gfx.set_driver_options(car_data, entry_info))

    async def _write_gfx(self, state: dict[str, Any]) -> None:
        try:
            await asyncio.to_thread(self._game.overlays_write, state)
            self.gfx_error = ""
        except GameError:
            self.gfx_error = "Il gioco non accetta le grafiche"

    async def toggle_curtain(self) -> None:
        """The director brings the curtain down, or up, by hand."""
        async with self._lock:
            if self.curtain:
                self.curtain = None
            else:
                race = self.race or {}
                self.curtain = {
                    "kicker": "Regia MDS",
                    "title": "Torniamo subito",
                    "sub": race.get("track") or "",
                    "manual": True,
                    "until": None,
                }

    async def _follow_session(self, race: dict[str, Any] | None, now: float) -> None:
        """A new session: curtain down while the game loads, the session's graphics on."""
        auto = self.settings.curtain_auto
        if self.curtain and self.curtain["manual"]:
            auto = False
        if not race:
            self._lost += 1
            if auto and self._session and self._lost == LOST_AFTER and not self.curtain:
                self.curtain = {"kicker": "Regia MDS", "title": "Cambio sessione",
                                "sub": self._session[1], "manual": False, "until": None}
            return
        self._lost = 0
        key = (race["session"], race["track"])
        if race["session"] and key != self._session:
            first = self._session is None
            self._session = key
            if auto and not first:
                self.curtain = {"kicker": "Prossima sessione", "title": race["session_label"],
                                "sub": race["track"], "manual": False, "until": now + CURTAIN_S}
            if self.settings.session_gfx and self.gfx.state and race["session"] in BY_SESSION:
                await self._write_gfx(self.gfx.only(BY_SESSION[race["session"]]))
        if self.curtain and not self.curtain["manual"]:
            if self.curtain["until"] is None:
                self.curtain["until"] = now + CURTAIN_S
            elif now >= self.curtain["until"]:
                self.curtain = None

    async def play(self, mark_id: int) -> None:
        async with self._lock:
            mark = self.book.get(mark_id)
            if not mark:
                raise ValueError("Mark non più disponibile")
            await self._play(mark)

    async def stop(self) -> None:
        async with self._lock:
            await self._back_to_live()

    async def _play(self, mark: Mark) -> None:
        wipe = self.gfx.state is not None
        if wipe:
            # As the game's panel does: the replay wipe covers the jump back in time.
            await self._write_gfx(self.gfx.replay_wipe())
            await self._sleep(self.wipe_s)
        now = self._clock()
        await self._call(self._game.replay, True)
        await self._call(self._game.replay_time, mark.start)
        if mark.slots:
            await self._call(self._game.focus, mark.slots[0])
        await self._call(self._game.replay_play, self.settings.slow)
        length = self.settings.replay_s * (2 if self.settings.slow else 1)
        self.on_air = OnAir(mark, now, now + length, mark.slots[0] if mark.slots else None)
        mark.aired = True
        if wipe:
            await self._write_gfx(self.gfx.replay_on())

    async def _back_to_live(self) -> None:
        if not self.on_air:
            return
        self.on_air = None
        self._last_end = self._clock()
        back = None
        if self.gfx.state is not None:
            # the wipe back to live starts first and covers the cut
            off, back = self.gfx.replay_off()
            await self._write_gfx(off)
            await self._sleep(self.live_wipe_s)
        await self._call(self._game.replay, False)
        if self.held is not None:
            await self._call(self._game.focus, self.held)
        if back is not None:
            await self._sleep(PAUSE_S)
            await self._write_gfx(back)

    # The loop

    async def tick(self) -> None:
        race = await asyncio.to_thread(self._game.read)
        async with self._lock:
            try:
                await self._tick(race)
                self.error = ""
            except ValueError as exc:
                self.error = str(exc)

    async def _tick(self, race: dict[str, Any] | None) -> None:
        now = self._clock()
        if self.on_air:
            # In the replay the game reports the past: nothing new is learnt from it.
            if now >= self.on_air.until:
                await self._back_to_live()
            return
        self.race = race
        if not race:
            await self._follow_session(None, now)
            return
        if self.gfx.state is None:
            found = await asyncio.to_thread(self._game.overlays_read)
            custom = await asyncio.to_thread(self._game.overlays_custom)
            self.gfx.adopt(found, custom)
        await self._follow_session(race, now)
        at = race["now"] if race["now"] is not None else now
        self.book.follow(race)
        for event in self.detector.update(race, at):
            slots = tuple(c["slot"] for c in event.cars)
            self.book.add(event.kind, event.text, event.score, at, slots, now)
        for moment in self.watcher.update(race, now):
            if moment.kind in WATCHED:
                self.book.add(moment.kind, moment.text, moment.score, at, moment.slots, now)
        await self._keep_held(race)
        await self._auto_replay(now)

    async def _keep_held(self, race: dict[str, Any]) -> None:
        if self.held is None:
            return
        if all(c["slot"] != self.held for c in race["cars"]):
            self.held = None
            return
        if any(c["slot"] == self.held and c["focus"] for c in race["cars"]):
            self._missed, self.camera_refused = 0, False
            return
        self._missed += 1
        self.camera_refused = self._missed >= REFUSED_AFTER
        try:
            await asyncio.to_thread(self._game.focus, self.held)
        except GameError:
            self.camera_refused = True

    async def _auto_replay(self, now: float) -> None:
        s = self.settings
        if not s.replay_auto:
            return
        if self._last_end is not None and now - self._last_end < s.cooldown_s:
            return
        ready = [
            m
            for m in self.book.marks
            if not m.aired and m.score >= s.replay_min and SETTLE_S <= now - m.created <= FRESH_S
        ]
        if ready:
            await self._play(max(ready, key=lambda m: (m.score, m.id)))

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("director step failed")
                self.error = "Errore interno della regia: vedi la finestra del programma"
            await asyncio.sleep(0.5)

    # What the panel shows

    def state(self) -> dict[str, Any]:
        now = self._clock()
        live_at = self.race["now"] if self.race and self.race["now"] is not None else None
        wait = 0
        if self._last_end is not None:
            wait = max(0, round(self.settings.cooldown_s - (now - self._last_end)))
        shown = self.gfx.visible()
        return {
            "settings": asdict(self.settings),
            "error": self.error,
            "held": self.held,
            "plugin_on": self.plugin_on,
            "hotkey": self._press is not None,
            "camera_refused": self.camera_refused,
            "session": self.race and self.race["session_label"],
            "curtain": self.curtain
            and {k: self.curtain[k] for k in ("kicker", "title", "sub", "manual")},
            "graphics": self.gfx.state
            and {
                "in_game": shown.get(IN_GAME, False),
                "custom": self.gfx.state.get("selectedCustomOverlay"),
                "items": [[k, label, shown.get(k, False)] for k, label in LABELS.items()],
                "rows": ROWS,
                "driver": self.gfx.driver_options(),
                "entry_choices": list(ENTRY_INFO.items()),
                "error": self.gfx_error,
            },
            "live_at": live_at,
            "cooldown_left": wait,
            "on_air": self.on_air
            and {
                "mark": self.on_air.mark.id,
                "slot": self.on_air.slot,
                "text": self.on_air.mark.text,
                "left": max(0, round(self.on_air.until - now)),
            },
            "marks": [
                {
                    "id": m.id,
                    "kind": m.kind,
                    "text": m.text,
                    "score": m.score,
                    "at": round(m.at, 1),
                    "start": round(m.start, 1),
                    "aired": m.aired,
                    "slots": list(m.slots),
                }
                for m in reversed(self.book.marks)
            ],
        }
