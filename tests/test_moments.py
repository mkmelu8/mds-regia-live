"""The race watcher: which moments of the race are found."""

from regia_live.moments import Watcher


def race(order="ABCDE", gaps=None, phase=5, session="race", **cars):
    """Cars named by letter; gaps and cars are given by letter too."""
    rows = []
    for place, name in enumerate(order, 1):
        rows.append(
            {
                "slot": ord(name),
                "driver": name,
                "position": place,
                "grid": place,
                "laps": 5,
                "interval": (gaps or {}).get(name, 3.0) if place > 1 else 0.0,
                "interval_laps": 0,
                "best": 100.0 + ord(name),
                "pit": False,
                "out": "",
                "done": False,
                "focus": False,
                **cars.get(name, {}),
            }
        )
    return {"track": "T", "session": session, "phase": phase, "laps_total": 20, "cars": rows}


def story(*steps, pause=1.0):
    watcher, now, texts = Watcher(), 100.0, []
    for step in steps:
        now += pause
        texts += [m.text for m in watcher.update(step, now)]
    return texts


def test_overtakes_and_leader():
    assert story(race(), race("ACBDE")) == ["C passa B per il 2° posto"]
    assert story(race(), race("BACDE")) == ["B è il nuovo leader"]
    # Swapping places again and again is told once.
    assert len(story(race(), race("ACBDE"), race(), race("ACBDE"))) == 1


def test_places_gained_by_a_stop_are_not_overtakes():
    assert story(race(), race("ACDBE", B={"pit": True})) == ["B ai box (2°)"]
    assert story(race(), race("ACDEB", B={"out": "RIT"})) == ["B si ritira"]


def test_first_lap_is_not_a_list_of_overtakes():
    start = {n: {"laps": 0} for n in "ABCDE"}
    assert story(race(**start), race("ACBED", **start)) == []


def test_a_battle_is_one_moment_while_it_lasts():
    watcher = Watcher()
    for second in range(10):
        watcher.update(race(gaps={"C": 0.8 - second / 50}), 100.0 + second)
    (battle,) = watcher.moments
    assert battle.text == "Duello per il 2° posto: C a 0,6 s da B"
    watcher.update(race(), 114.0)
    assert watcher.moments == []


def test_flags_best_laps_and_arrival():
    assert story(race(phase=4), race(), race(phase=6), race()) == [
        "Partenza",
        "Bandiera gialla su tutta la pista",
        "Si riparte",
    ]
    assert story(race(), race(D={"best": 61.2345})) == ["Giro più veloce: D, 1:01,234"]
    assert story(race(phase=8), race(phase=8, A={"done": True})) == ["A vince la gara"]


def test_nothing_is_invented_after_a_silence_or_a_new_session():
    assert story(race(), race("EDCBA"), pause=10) == []
    assert story(race(session="qualifying"), race("EDCBA")) == []
    assert story(None, race(), None, race()) == []
