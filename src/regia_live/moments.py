"""What is worth showing: reads the running order and tells the stories of the race.

Pure logic, no game: `Watcher` finds the moments of the race (overtakes, battles, stops,
flags, arrivals). The ones worth a replay become marks on the timeline.
"""

import itertools
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

Car = dict[str, Any]
Race = dict[str, Any]

LISTED_S = 60  # how long a past moment stays in the list
FRAMED_S = 12  # how long it deserves the camera
BATTLE_GAP_S, BATTLE_AFTER_S, BATTLE_LOST_S = 1.0, 4, 3
MAX_MOMENTS = 12
GREEN, YELLOW, STOPPED, OVER = 5, 6, 7, 8  # rF2's gamePhase


@dataclass
class Moment:
    id: int
    kind: str
    text: str
    score: int
    created: float
    slots: tuple[int, ...]
    """Cars involved; the first one is the car to frame."""
    seen: float = 0.0

    def live(self, now: float) -> bool:
        return self.kind == "battle" or now - self.created <= FRAMED_S


def running(car: Car) -> bool:
    return not car["out"] and not car["pit"] and not car["done"] and car["position"] > 0


def lap_time(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 60000}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


class Watcher:
    def __init__(self, name_of: Callable[[str], str] = lambda driver: driver):
        self._name_of = name_of
        self._ids = itertools.count(1)
        self._old: Race | None = None
        self._old_at = 0.0
        self._close: dict[tuple[int, int], float] = {}
        self._passes: dict[frozenset[int], float] = {}
        self.moments: list[Moment] = []

    def add(self, kind: str, text: str, score: int, now: float, cars: Iterable[Car] = ()) -> Moment:
        slots = tuple(c["slot"] for c in cars)
        moment = Moment(next(self._ids), kind, text, score, now, slots, now)
        self.moments.append(moment)
        return moment

    def update(self, race: Race | None, now: float) -> list[Moment]:
        """The moments that began since the last call."""
        self.moments = [
            m
            for m in self.moments
            if (now - m.seen <= BATTLE_LOST_S)
            or (m.kind != "battle" and now - m.created <= LISTED_S)
        ][-MAX_MOMENTS:]
        if not race or not race["cars"]:
            return []
        old, self._old = self._old, race
        # After a silence or in a new session there is nothing to compare with.
        stale = now - self._old_at > 5
        self._old_at = now
        if old and (old["session"], old["track"]) != (race["session"], race["track"]):
            self.moments.clear()
            stale = True
        if not old or stale:
            self._close.clear()
            self._passes.clear()
            return []

        last = self.moments[-1].id if self.moments else 0
        before = {c["slot"]: c for c in old["cars"]}
        if race["session"] == "race":
            self._flags(old, race, now)
            self._arrivals(before, race, now)
            if race["phase"] in (None, GREEN):
                self._order(before, race, now)
                self._battles(race, now)
            if race["phase"] in (None, GREEN, YELLOW):
                self._stops(before, race, now)
        self._best_laps(old, race, now)
        return [m for m in self.moments if m.id > last]

    def _name(self, car: Car) -> str:
        return self._name_of(car["driver"])

    def _flags(self, old: Race, race: Race, now: float) -> None:
        leader = race["cars"][:1]
        if race["phase"] != old["phase"]:
            if race["phase"] == YELLOW:
                self.add("flag", "Bandiera gialla su tutta la pista", 70, now, leader)
            elif race["phase"] == STOPPED:
                self.add("flag", "Gara fermata", 70, now, leader)
            elif race["phase"] == GREEN:
                text = "Si riparte" if old["phase"] in (YELLOW, STOPPED) else "Partenza"
                self.add("flag", text, 85, now, leader)
        total = race["laps_total"]
        if total and race["cars"][0]["laps"] == total - 1 > old["cars"][0]["laps"]:
            self.add("lap", "Ultimo giro", 60, now, leader)

    def _arrivals(self, before: dict[int, Car], race: Race, now: float) -> None:
        for c in race["cars"]:
            if c["done"] and c["slot"] in before and not before[c["slot"]]["done"]:
                place = c["position"]
                if place == 1:
                    self.add("finish", f"{self._name(c)} vince la gara", 100, now, [c])
                elif place in (2, 3):
                    self.add("finish", f"{self._name(c)} arriva {place}°", 90 - place, now, [c])

    def _order(self, before: dict[int, Car], race: Race, now: float) -> None:
        for c in race["cars"]:
            was = before.get(c["slot"])
            if not was or not running(c) or not 0 < c["position"] < was["position"]:
                continue
            # Places gained because somebody stopped are not overtakes.
            passed = [
                o
                for o in race["cars"]
                if (w := before.get(o["slot"]))
                and running(o)
                and running(w)
                and w["position"] < was["position"]
                and o["position"] > c["position"]
            ]
            place = c["position"]
            if place == 1:
                self.add("leader", f"{self._name(c)} è il nuovo leader", 95, now, [c, *passed])
            elif passed and c["laps"] > 0:  # the first lap is all overtakes
                pair = frozenset((c["slot"], passed[0]["slot"]))
                if now - self._passes.get(pair, -99) > 15:
                    text = f"{self._name(c)} passa {self._name(passed[0])} per il {place}° posto"
                    self.add("overtake", text, max(35, 82 - 4 * place), now, [c, *passed])
                self._passes[pair] = now

    def _battles(self, race: Race, now: float) -> None:
        close = {}
        for ahead, behind in itertools.pairwise(race["cars"]):
            near = behind["interval_laps"] == 0 and 0 < behind["interval"] <= BATTLE_GAP_S
            if not (near and running(ahead) and running(behind)):
                continue
            pair = (behind["slot"], ahead["slot"])
            close[pair] = self._close.get(pair, now)
            if now - close[pair] < BATTLE_AFTER_S:
                continue
            place = ahead["position"]
            gap = f"{behind['interval']:.1f}".replace(".", ",")
            text = (
                f"Duello per il {place}° posto: "
                f"{self._name(behind)} a {gap} s da {self._name(ahead)}"
            )
            score = max(30, 70 - 3 * place) + round((BATTLE_GAP_S - behind["interval"]) * 15)
            known = next((m for m in self.moments if m.kind == "battle" and m.slots == pair), None)
            if known:
                known.text, known.score, known.seen = text, score, now
            else:
                self.add("battle", text, score, now, [behind, ahead])
        self._close = close

    def _stops(self, before: dict[int, Car], race: Race, now: float) -> None:
        for c in race["cars"]:
            was = before.get(c["slot"])
            if not was:
                continue
            if c["out"] and not was["out"]:
                verb = "è squalificato" if c["out"] == "SQ" else "si ritira"
                self.add("out", f"{self._name(c)} {verb}", 75, now, [c])
            elif c["pit"] and not was["pit"] and not c["out"] and c["laps"] > 0:
                score = 50 if was["position"] <= 3 else 25
                text = f"{self._name(c)} ai box ({was['position']}°)"
                self.add("pit", text, score, now, [c])

    def _best_laps(self, old: Race, race: Race, now: float) -> None:
        def fastest(r: Race) -> Car | None:
            return min((c for c in r["cars"] if c["best"]), key=lambda c: c["best"], default=None)

        new, was = fastest(race), fastest(old)
        if not new or (was and new["best"] >= was["best"]):
            return
        in_race = race["session"] == "race"
        if in_race and new["laps"] < 3:
            return
        label, score = ("Giro più veloce", 50) if in_race else ("Miglior tempo", 75)
        text = f"{label}: {self._name(new)}, {lap_time(new['best'])}"
        self.add("best", text, score, now, [new])


def is_over(race: Race) -> bool:
    return race["phase"] == OVER or any(c["done"] for c in race["cars"])
