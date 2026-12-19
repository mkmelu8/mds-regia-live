"""A game to try the program alone (--simulate): ten invented drivers on a round track.

It answers like the game's web interface: running order, session time, camera and replay
commands. Overtakes, off-tracks and contacts happen by themselves in the demo, or on demand
from the simulation buttons.
"""

import math
import time
from typing import Any

LAP_M = 3000.0
SPEED = 50.0  # m/s, about 180 km/h
SPACING = 140.0  # metres between two cars at the start
ROUND_S = 25  # every round a car catches and passes the one ahead
PHASES = {"grid": 2, "start": 5, "yellow": 6, "finish": 8}
SESSIONS = (("practice", "Prove libere"), ("qualifying", "Qualifica"), ("race", "Gara"))
LOADING_S = 3.0  # the game does not answer while it loads the next session
DRIVERS = (  # invented: name in the game, readable name, team
    ("racer_77", "Marco Prova", "Scuderia Alfa"),
    ("Speedy-G", "Giulio Esempio", "Scuderia Alfa"),
    ("xX_Lupo_Xx", "Andrea Finto", "Team Beta"),
    ("thebrake", "Luca Modello", "Team Beta"),
    ("KERB.hunter", "Paolo Campione", "Gamma Corse"),
    ("nonno_gas", "Dario Simulato", "Gamma Corse"),
    ("apex99", "Elio Provvisorio", "Delta Racing"),
    ("Sottosterzo", "Fabio Inventato", "Delta Racing"),
    ("ghiaia", "Ivo Segnaposto", "Epsilon"),
    ("boxboxbox", "Nino Virtuale", "Epsilon"),
)


class FakeGame:
    def __init__(self, demo: bool = False, clock=time.monotonic) -> None:
        self._clock = clock
        self._demo, self._round = demo, 0
        self._start = clock()
        self.phase = 5
        self._order = list(range(len(DRIVERS)))
        self._focus = 1
        self.camera_name = "trackside"
        self._effects: dict[int, tuple[float, str]] = {}  # slot -> (until, what)
        self._next_trouble = 20.0
        self._trouble = 0
        self.replaying = False
        self._replay_from = 0.0  # session time shown when the replay started
        self._replay_at = 0.0  # clock when it started
        self.commands: list[str] = []
        self.plugin_on = True
        self._plugin_switch = 0.0
        self.overlays: dict[str, Any] | None = None
        """The game's graphics object, as the regia last wrote it."""
        self.session = 2  # in SESSIONS: the race
        self._loading_until = 0.0

    def press_ctrl_a(self) -> None:
        """The plugin's hotkey."""
        self.plugin_on = not self.plugin_on
        self.commands.append("ctrl+a")

    # Session time: the live one, or the replay's
    def _live(self) -> float:
        return self._clock() - self._start

    def session_time(self) -> float:
        if self.replaying:
            return self._replay_from + (self._clock() - self._replay_at)
        return self._live()

    def trigger(self, event: str) -> None:
        if event == "leader":
            self._order[:2] = reversed(self._order[:2])
        elif event in PHASES:
            self.phase = PHASES[event]
        elif event == "session":  # the next session, after a few seconds of loading
            self.session = (self.session + 1) % len(SESSIONS)
            self._loading_until = self._clock() + LOADING_S
        elif event in ("offtrack", "contact"):
            self._make_trouble(event)
        else:
            raise ValueError("Evento sconosciuto")

    def _make_trouble(self, what: str) -> None:
        self._trouble += 1
        place = 1 + self._trouble * 3 % (len(DRIVERS) - 2)
        until = self._live() + 3
        self._effects[self._order[place]] = (until, what)
        if what == "contact":
            self._effects[self._order[place - 1]] = (until, "touched")

    def read(self) -> dict[str, Any] | None:
        if self._clock() < self._loading_until:
            return None
        live = self._live()
        if self._demo and self.phase == 5 and not self.replaying:
            done = int(live // ROUND_S)
            if done > self._round:
                at = (3, 2, 5, 4)[self._round % 4]
                self._order[at - 1 : at + 1] = reversed(self._order[at - 1 : at + 1])
                self._round = done
            if live >= self._next_trouble:
                self._make_trouble("offtrack" if self._trouble % 2 else "contact")
                self._next_trouble = live + 30
        if self.plugin_on and not self.replaying and live - self._plugin_switch >= 10:
            # As the plugin does: the closest fight near the front.
            self._focus = self._order[(1, 3, 0, 4, 2)[int(live // 10) % 5]]
            self._plugin_switch = live
        t = self.session_time()
        cars, gap = [], 0.0
        radius = LAP_M / (2 * math.pi)
        for place, slot in enumerate(self._order, 1):
            interval = 0.0 if place == 1 else 2.8
            gap += interval
            distance = (LAP_M - place * SPACING + SPEED * t) % LAP_M
            speed, lateral = SPEED, 0.0
            until, what = self._effects.get(slot, (0.0, ""))
            if t < until and not self.replaying:
                if what == "offtrack":
                    lateral = 9.0
                elif what == "contact":
                    speed = 12.0
                    distance = (LAP_M - (place - 1) * SPACING - 4 + SPEED * t) % LAP_M
                elif what == "touched":
                    speed = SPEED - 2
            angle = distance / radius
            cars.append(
                {
                    "slot": slot,
                    "driver": DRIVERS[slot][1],
                    "number": str(slot * 11 + 3),
                    "team": DRIVERS[slot][2],
                    "class": "GT3 di prova",
                    "position": place,
                    "grid": slot + 1,
                    "laps": int(t * SPEED // LAP_M),
                    "gap": gap,
                    "gap_laps": 0,
                    "interval": interval,
                    "interval_laps": 0,
                    "best": 101.2 + slot * 0.137,
                    "last": 102.4 + slot * 0.21,
                    "pit": slot == 7,
                    "done": self.phase == 8 and slot != 9,
                    "out": "RIT" if slot == 9 else "",
                    "focus": slot == self._focus,
                    "lateral": lateral,
                    "edge": 6.0,
                    "speed": speed,
                    "place": (radius * math.cos(angle), 0.0, radius * math.sin(angle)),
                    "distance": distance,
                    "control": 2,
                }
            )
        return {
            "track": "Autodromo di prova",
            "session": SESSIONS[self.session][0],
            "session_label": SESSIONS[self.session][1],
            "phase": self.phase,
            "now": round(t, 2),
            "time_left": max(0, 1800 - round(t)),
            "laps_total": 20,
            "air_temp": 22.0,
            "track_temp": 31.0,
            "rain": 0.0,
            "cars": cars,
        }

    def focus(self, slot: int) -> None:
        self._focus = slot
        self.commands.append(f"focus {slot}")

    def camera(self, name: str) -> None:
        self.camera_name = name
        self.commands.append(f"camera {name}")

    def replay_active(self) -> bool:
        return self.replaying

    def replay(self, on: bool) -> None:
        if on and not self.replaying:
            self._replay_from, self._replay_at = self._live(), self._clock()
        self.replaying = on
        self.commands.append(f"replay {'on' if on else 'off'}")

    def replay_time(self, seconds: float) -> None:
        self._replay_from, self._replay_at = seconds, self._clock()
        self.commands.append(f"time {seconds:.1f}")

    def replay_play(self, slow: bool = False) -> None:
        self.commands.append("slow" if slow else "play")

    def overlays_read(self) -> dict[str, Any] | None:
        return self.overlays

    def overlays_custom(self) -> str | None:
        return None

    def graphic_data(self, key: str) -> str | None:
        self.commands.append(f"data {key}")
        return "RACE1" if key == "sessionResults" else None

    def overlays_write(self, state: dict[str, Any]) -> None:
        self.overlays = state
        self.commands.append("graphics")

    def view(self) -> dict[str, Any]:
        """What a camera would show: for the simulated picture in the panel."""
        shown = []
        if self.overlays and self.overlays.get("ingameOverlay", {}).get("visible"):
            shown = [
                v["name"]
                for v in self.overlays.values()
                if isinstance(v, dict)
                and v.get("visible")
                and v.get("key") not in ("ingameOverlay", "ingamePanels")
            ]
        return {
            "driver": DRIVERS[self._focus][1],
            "camera": self.camera_name,
            "replay": self.replaying,
            "time": round(self.session_time(), 1),
            "graphics": shown,
        }
