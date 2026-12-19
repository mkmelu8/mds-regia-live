"""Off-tracks, spins and contacts found in the running order, and the marks they leave."""

import math

from regia_live.marks import Detector, MarkBook


def car(slot, position, distance, speed=50.0, lateral=0.0, **extra):
    """A car on a straight line: `distance` is its place along the track, in metres."""
    return {
        "slot": slot,
        "driver": f"D{slot}",
        "position": position,
        "speed": speed,
        "lateral": lateral,
        "edge": 6.0,
        "place": (distance, 0.0, 0.0),
        "pit": False,
        "out": "",
        "done": False,
        **extra,
    }


def field(**changes):
    """Three cars 100 m apart; `changes` maps a slot to what is different."""
    cars = [car(1, 1, 300.0), car(2, 2, 200.0), car(3, 3, 100.0)]
    for c in cars:
        c.update(changes.get(f"c{c['slot']}", {}))
    return {"session": "race", "track": "T", "phase": 5, "cars": cars}


def run(*steps, dt=0.5):
    detector, at, found = Detector(), 100.0, []
    for step in steps:
        at += dt
        found += [(e.kind, e.text) for e in detector.update(step, at)]
    return found


def test_a_quiet_race_gives_nothing():
    assert run(*[field() for _ in range(10)]) == []


def test_off_the_track_once_per_excursion():
    off = field(c2={"lateral": 7.5})
    steps = [field()] * 3 + [off] * 4 + [field()] * 3 + [off] * 2
    assert run(*steps) == [("offtrack", "D2 esce di pista")]  # back too soon for a second one
    later = [field()] * 3 + [off] + [field()] * 20 + [off]  # past the 8 s rest of the car
    assert [k for k, _ in run(*later)] == ["offtrack", "offtrack"]


def test_off_the_track_needs_speed_and_known_edges():
    slow = {"c2": {"speed": 3.0}}
    assert run(field(**slow), field(c2={"lateral": 9.0, "speed": 3.0})) == []
    assert run(field(), field(c2={"lateral": 9.0, "edge": None})) == []


def test_braking_is_not_a_spin_but_losing_most_of_the_speed_is():
    braking = [field(c2={"speed": s}) for s in (50, 44, 38, 32)]
    assert run(*braking) == []
    spin = [field(c2={"speed": s}) for s in (50, 48, 15)]
    assert run(*spin) == [("spin", "D2 perde il controllo")]


def test_a_crash_with_a_car_nearby_is_a_contact():
    close = {"c3": {"place": (195.0, 0.0, 0.0)}}
    steps = [field(**close), field(c2={"speed": 12.0}, **close)]
    assert run(*steps) == [("contact", "Contatto tra D2 e D3")]


def test_two_cars_that_touch_and_change_speed_differently():
    side = {"c3": {"place": (201.5, 2.0, 0.0)}}
    steps = [field(**side), field(c2={"speed": 43.0}, **side)]
    assert run(*steps) == [("contact", "Contatto tra D2 e D3")]
    both = {"c2": {"speed": 47.0}, "c3": {"speed": 47.0, **side["c3"]}}
    together = [field(**side), field(**both)]
    assert run(*together) == []


def test_one_incident_per_car_for_a_while():
    spin = [field(c2={"speed": s}) for s in (50, 48, 15, 50, 48, 15)]
    assert len(run(*spin)) == 1


def test_nothing_under_a_stopped_race_or_after_a_jump_in_time():
    stopped = field()
    stopped["phase"] = 7
    assert run(field(), {**field(c2={"speed": 5.0}), "phase": 7}) == []
    detector = Detector()
    detector.update(field(), 100.0)
    assert detector.update(field(c2={"speed": 5.0}), 50.0) == []  # a replay goes back in time
    assert math.isclose(len(detector.update(field(), 50.5)), 0)


def test_marks_start_before_the_event_and_merge_the_same_story():
    book = MarkBook(preroll=10)
    first = book.add("offtrack", "D2 esce di pista", 55, 300.0, (2,), now=1.0)
    again = book.add("contact", "Contatto tra D2 e D3", 85, 303.0, (2, 3), now=1.5)
    other = book.add("spin", "D1 perde il controllo", 60, 304.0, (1,), now=2.0)
    assert first is again and first.kind == "contact" and first.start == 290.0
    assert [m.id for m in book.marks] == [first.id, other.id]
    assert book.add("offtrack", "D2", 40, 320.0, (2,), now=3.0) is not first


def test_a_new_session_starts_a_new_timeline():
    book = MarkBook()
    book.follow({"session": "race", "track": "T"})
    book.add("spin", "x", 60, 5.0, (1,), now=0)
    book.follow({"session": "race", "track": "T"})
    assert len(book.marks) == 1
    book.follow({"session": "qualifying", "track": "T"})
    assert book.marks == []
