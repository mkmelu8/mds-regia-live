"""Marks on the timeline of the session: where a replay is worth starting.

`Detector` reads the running order of every tick and finds what the race watcher cannot
see: a car off the track, a car that loses a lot of speed at once (a spin, a crash), two
cars that touch. `MarkBook` keeps the marks of the session: each one starts a few seconds
before its event, so the replay shows how it happened.

The thresholds are first guesses from the physics of a GT car: DA VERIFICARE in a race.
"""

import itertools
import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

Car = dict[str, Any]
Race = dict[str, Any]

PREROLL_S = 10.0
MAX_MARKS = 300
MERGE_S = 6.0  # a second mark of the same cars this close is the same story
WATCHED = ("overtake", "leader", "out", "finish")  # race moments worth a replay

OFF_MARGIN_M = 0.8  # beyond the edge of the track by this much: off
OFF_MIN_SPEED = 8.0  # m/s: slower than this, a car beside the track is parked, not off
BACK_ON_S = 5.0  # on the track this long before a new excursion counts

LOSS_WINDOW_S = 1.5
LOSS_MPS = 22.0  # speed lost within the window that no braking explains...
LOSS_SHARE = 0.6  # ...and the car is left with less than this share of it
NEAR_M = 8.0  # another car this close at that moment was involved
TOUCH_M = 3.0  # centres this close: side by side or nose to tail, touching
TOUCH_DIFF_MPS = 5.0  # and one of them changed speed this much more than the other
CAR_REST_S = 8.0  # after an incident a car gives no new one for this long


@dataclass
class Mark:
    id: int
    kind: str
    text: str
    score: int
    at: float
    """Session time of the event, in seconds."""
    slots: tuple[int, ...]
    preroll: float = PREROLL_S
    aired: bool = False
    created: float = 0.0
    """Clock of this program when the mark was made."""

    @property
    def start(self) -> float:
        return max(0.0, self.at - self.preroll)


@dataclass
class Event:
    kind: str
    text: str
    score: int
    cars: list[Car] = field(default_factory=list)


def running(car: Car) -> bool:
    return not car["out"] and not car["pit"] and not car["done"]


def bonus(car: Car) -> int:
    place = car["position"]
    return 20 if 0 < place <= 3 else 10 if 0 < place <= 8 else 0


def apart(a: Car, b: Car) -> float:
    if not a.get("place") or not b.get("place"):
        return math.inf
    return math.dist(a["place"], b["place"])


class Detector:
    def __init__(self, name_of: Callable[[str], str] = lambda driver: driver):
        self._name_of = name_of
        self._speeds: dict[int, deque[tuple[float, float]]] = {}
        self._off: dict[int, bool] = {}
        self._on_since: dict[int, float] = {}
        self._rest: dict[int, float] = {}
        self._old: dict[int, Car] = {}
        self._old_at: float | None = None

    def reset(self) -> None:
        self._speeds.clear()
        self._off.clear()
        self._on_since.clear()
        self._rest.clear()
        self._old.clear()
        self._old_at = None

    def _name(self, car: Car) -> str:
        return self._name_of(car["driver"])

    def update(self, race: Race | None, at: float) -> list[Event]:
        """`at` is the session time; it must move forward between calls."""
        if not race or not race["cars"]:
            return []
        if self._old_at is not None and not 0 < at - self._old_at < 5:
            self.reset()  # a pause, a jump back or a new session: nothing to compare
        old, old_at = self._old, self._old_at
        self._old, self._old_at = {c["slot"]: c for c in race["cars"]}, at
        if race.get("phase") not in (None, 5, 6):  # only with cars racing
            return []
        events: list[Event] = []
        for car in race["cars"]:
            slot = car["slot"]
            if not running(car) or car["speed"] is None:
                self._speeds.pop(slot, None)
                continue
            history = self._speeds.setdefault(slot, deque())
            history.append((at, car["speed"]))
            while history and at - history[0][0] > LOSS_WINDOW_S:
                history.popleft()
            off = self._offtrack(car, at)  # always: it keeps track of where the car is
            if at < self._rest.get(slot, -math.inf):
                continue
            event = self._loss(car, race, history) or off
            if event:
                events.append(event)
                self._rest[slot] = at + CAR_REST_S
        if old and old_at is not None:
            events += self._touches(race, old, at)
        return events

    def _loss(self, car: Car, race: Race, history: deque[tuple[float, float]]) -> Event | None:
        fastest = max(speed for _, speed in history)
        if fastest - car["speed"] < LOSS_MPS or car["speed"] > LOSS_SHARE * fastest:
            return None
        others = [o for o in race["cars"] if o is not car and running(o)]
        near = min(others, key=lambda o: apart(car, o), default=None)
        if near and apart(car, near) <= NEAR_M:
            text = f"Contatto tra {self._name(car)} e {self._name(near)}"
            return Event("contact", text, 70 + max(bonus(car), bonus(near)), [car, near])
        return Event("spin", f"{self._name(car)} perde il controllo", 60 + bonus(car), [car])

    def _offtrack(self, car: Car, at: float) -> Event | None:
        """Once per excursion, and only after the car was back on the track for a while."""
        slot = car["slot"]
        lateral, edge = car["lateral"], car["edge"]
        if lateral is None or edge is None or car["speed"] < OFF_MIN_SPEED:
            return None
        was_off = self._off.get(slot)  # None: first look, nothing to compare with
        if abs(lateral) <= abs(edge) + OFF_MARGIN_M:
            if was_off:
                self._on_since[slot] = at
            self._off[slot] = False
            return None
        self._off[slot] = True
        if was_off is not False:
            return None
        if at - self._on_since.get(slot, -math.inf) < BACK_ON_S:
            return None
        return Event("offtrack", f"{self._name(car)} esce di pista", 45 + bonus(car), [car])

    def _touches(self, race: Race, old: dict[int, Car], at: float) -> list[Event]:
        """Two cars that touch: one of them slows down much more than the other."""
        found = []
        cars = [c for c in race["cars"] if running(c) and c["speed"] is not None]
        for a, b in itertools.combinations(cars, 2):
            if apart(a, b) > TOUCH_M or at < max(
                self._rest.get(a["slot"], -1e9), self._rest.get(b["slot"], -1e9)
            ):
                continue
            was_a, was_b = old.get(a["slot"]), old.get(b["slot"])
            if not was_a or not was_b or was_a["speed"] is None or was_b["speed"] is None:
                continue
            change_a, change_b = a["speed"] - was_a["speed"], b["speed"] - was_b["speed"]
            if abs(change_a - change_b) < TOUCH_DIFF_MPS:
                continue
            text = f"Contatto tra {self._name(a)} e {self._name(b)}"
            found.append(Event("contact", text, 65 + max(bonus(a), bonus(b)), [a, b]))
            self._rest[a["slot"]] = self._rest[b["slot"]] = at + CAR_REST_S
        return found


class MarkBook:
    def __init__(self, preroll: float = PREROLL_S):
        self.preroll = preroll
        self.marks: list[Mark] = []
        self._ids = itertools.count(1)
        self._session: tuple[str, str] | None = None

    def follow(self, race: Race | None) -> None:
        """A new session starts a new timeline."""
        if not race:
            return
        session = (race["session"], race["track"])
        if self._session and session != self._session:
            self.marks.clear()
        self._session = session

    def add(
        self, kind: str, text: str, score: int, at: float, slots: tuple[int, ...], now: float
    ) -> Mark:
        for mark in reversed(self.marks):
            if at - mark.at > MERGE_S:
                break
            if set(slots) & set(mark.slots) and not mark.aired:
                if score > mark.score:
                    mark.kind, mark.text, mark.score = kind, text, score
                return mark
        mark = Mark(next(self._ids), kind, text, score, at, slots, self.preroll, created=now)
        self.marks = [*self.marks, mark][-MAX_MARKS:]
        return mark

    def get(self, mark_id: int) -> Mark | None:
        return next((m for m in self.marks if m.id == mark_id), None)
