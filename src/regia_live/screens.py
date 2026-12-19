"""The OBS screens made from the drivers' site data, and the director's choices about them.

A screen has a key: "prossimi", "riepilogo", "classifica:12", "piloti:dr", "evento:51",
"risultati:45", or the automatic ones "classifica:auto", "evento:auto", "risultati:ultimo".
"cartello" is the curtain's own card (logo and title), only meaningful in the curtain.

The choices (rows, event types, avatars and teams for each screen; the running orders,
"scalette"; which one the curtain uses) live in scelte.json in the data folder: each
director has their own, and they stay across restarts.
"""

import json
import logging
import re
import threading
import unicodedata
from collections.abc import Iterable
from copy import deepcopy
from pathlib import Path
from typing import Any

from .portal import RANKINGS, TYPES

log = logging.getLogger(__name__)

CHOICES_FILE = "scelte.json"
KEY = re.compile(
    r"^(prossimi|riepilogo|cartello|(classifica|evento|risultati):(auto|ultimo|[A-Za-z0-9_-]{1,40})"
    r"|piloti:(dr|sr|ta))$"
)
KINDS = {
    "prossimi": "Prossimi eventi",
    "classifica": "Classifica",
    "piloti": "Classifica piloti",
    "evento": "Prima della gara",
    "risultati": "Risultati",
    "riepilogo": "Riepilogo",
    "cartello": "Cartello del sipario",
}
ROWS = {"prossimi": (1, 10, 6), "classifica": (3, 20, 10), "piloti": (3, 20, 10),
        "risultati": (3, 10, 10)}
"""Rows each kind can show: lowest, highest, default."""
LIMITS = {"name": 40, "lineups": 20, "items": 30, "seconds": (4, 300)}

DEFAULT_LINEUPS = [
    {
        "id": "pre-diretta",
        "name": "Pre-diretta",
        "items": [
            {"key": "cartello", "seconds": 10},
            {"key": "prossimi", "seconds": 12},
            {"key": "evento:auto", "seconds": 12},
            {"key": "classifica:auto", "seconds": 14},
            {"key": "piloti:dr", "seconds": 12},
            {"key": "riepilogo", "seconds": 10},
        ],
    },
    {
        "id": "pausa",
        "name": "Pausa",
        "items": [
            {"key": "cartello", "seconds": 8},
            {"key": "risultati:ultimo", "seconds": 15},
            {"key": "classifica:auto", "seconds": 14},
            {"key": "prossimi", "seconds": 12},
        ],
    },
]
DEFAULTS = {"screens": {}, "lineups": DEFAULT_LINEUPS, "curtain": "pre-diretta"}


def kind_of(key: str) -> str:
    return key.split(":", 1)[0]


def default_options(kind: str) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if kind in ROWS:
        options["rows"] = ROWS[kind][2]
    if kind in ("prossimi", "evento", "classifica", "risultati"):
        options["types"] = list(TYPES)
    if kind in ("classifica", "piloti", "risultati"):
        options["avatars"] = True
        options["teams"] = True
    return options


def check_options(key: str, options: Any) -> dict[str, Any]:
    if not KEY.match(key):
        raise ValueError("Schermata sconosciuta")
    if not isinstance(options, dict):
        raise ValueError("Opzioni non valide")
    clean = default_options(kind_of(key))
    for name, value in options.items():
        if name not in clean:
            raise ValueError(f"Opzione sconosciuta: {name}")
        if name == "rows":
            low, high, _ = ROWS[kind_of(key)]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Righe: un numero da {low} a {high}")
        elif name == "types":
            if not isinstance(value, list) or any(t not in TYPES for t in value):
                raise ValueError("Tipi di evento non validi")
            value = [t for t in TYPES if t in value]
        elif type(value) is not bool:
            raise ValueError(f"{name}: sì o no")
        clean[name] = value
    return clean


def _slug(name: str, taken: Iterable[str]) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:30] or "scaletta"
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def check_lineups(lineups: Any) -> list[dict[str, Any]]:
    """The running orders as the page sends them: new ones get an id, everything is checked."""
    if not isinstance(lineups, list) or len(lineups) > LIMITS["lineups"]:
        raise ValueError(f"Scalette: al massimo {LIMITS['lineups']}")
    low, high = LIMITS["seconds"]
    clean: list[dict[str, Any]] = []
    for lineup in lineups:
        if not isinstance(lineup, dict):
            raise ValueError("Scaletta non valida")
        name = str(lineup.get("name") or "").strip()
        if not name or len(name) > LIMITS["name"]:
            raise ValueError(f"Nome della scaletta: da 1 a {LIMITS['name']} caratteri")
        items = lineup.get("items")
        if not isinstance(items, list) or len(items) > LIMITS["items"]:
            raise ValueError(f"{name}: al massimo {LIMITS['items']} schermate")
        checked = []
        for item in items:
            key = item.get("key") if isinstance(item, dict) else None
            seconds = item.get("seconds") if isinstance(item, dict) else None
            if not isinstance(key, str) or not KEY.match(key):
                raise ValueError(f"{name}: schermata sconosciuta")
            if type(seconds) is not int or not low <= seconds <= high:
                raise ValueError(f"{name}: durata da {low} a {high} secondi")
            checked.append({"key": key, "seconds": seconds})
        taken = [c["id"] for c in clean]
        lineup_id = lineup.get("id")
        if not isinstance(lineup_id, str) or not re.fullmatch(r"[a-z0-9-]{1,40}", lineup_id) \
                or lineup_id in taken:
            lineup_id = _slug(name, taken)
        clean.append({"id": lineup_id, "name": name, "items": checked})
    return clean


class Choices:
    """scelte.json: read at start (defaults the first time), written at every change."""

    def __init__(self, folder: Path | None):
        self._path = folder / CHOICES_FILE if folder else None
        self._lock = threading.Lock()
        self.data = deepcopy(DEFAULTS)
        if self._path and self._path.exists():
            try:
                stored = json.loads(self._path.read_text("utf-8"))
                self.data["lineups"] = check_lineups(stored.get("lineups", DEFAULT_LINEUPS))
                screens = stored.get("screens") or {}
                self.data["screens"] = {
                    k: check_options(k, v) for k, v in screens.items() if KEY.match(k)
                }
                self.data["curtain"] = stored.get("curtain", "")
                self._fix_curtain()
            except (ValueError, OSError, AttributeError, TypeError):
                log.warning("%s unreadable: starting from the defaults", CHOICES_FILE)
                self.data = deepcopy(DEFAULTS)

    def _fix_curtain(self) -> None:
        if self.data["curtain"] not in {lu["id"] for lu in self.data["lineups"]}:
            self.data["curtain"] = ""

    def _save(self) -> None:
        if self._path:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
            tmp.replace(self._path)

    def options(self, key: str) -> dict[str, Any]:
        return {**default_options(kind_of(key)), **self.data["screens"].get(key, {})}

    def set_options(self, key: str, options: dict[str, Any]) -> None:
        with self._lock:
            self.data["screens"][key] = check_options(key, {**self.options(key), **options})
            self._save()

    def set_lineups(self, lineups: Any, curtain: Any = None) -> None:
        checked = check_lineups(lineups)
        with self._lock:
            self.data["lineups"] = checked
            if curtain is not None:
                self.data["curtain"] = curtain if isinstance(curtain, str) else ""
            self._fix_curtain()
            self._save()

    def lineup(self, lineup_id: str | None) -> dict[str, Any] | None:
        wanted = self.data["curtain"] if lineup_id is None else lineup_id
        return next((lu for lu in self.data["lineups"] if lu["id"] == wanted), None)


# What each screen shows

def _cut(rows: list[dict[str, Any]], options: dict[str, Any]) -> list[dict[str, Any]]:
    rows = rows[: options.get("rows", len(rows))]
    if not options.get("avatars", True):
        rows = [{**r, "avatar_url": None} for r in rows]
    if not options.get("teams", True):
        rows = [{**r, "team": None} for r in rows]
    return rows


def _typed(events: list[dict[str, Any]], options: dict[str, Any]) -> list[dict[str, Any]]:
    types = options.get("types")
    if types is None or set(types) >= set(TYPES):
        return events  # every type, unknown new ones too
    return [e for e in events if e.get("type") in types]


def _find(items: list[dict[str, Any]], wanted: Any) -> dict[str, Any] | None:
    """Ids compared as text: events have numbers, competitions names like «serie1»."""
    if wanted is None:
        return None
    wanted = str(wanted)
    return next((i for i in items if i.get("id") is not None and str(i["id"]) == wanted), None)


def resolve(key: str, data: dict[str, Any] | None, options: dict[str, Any]) -> dict[str, Any]:
    """What a screen shows now: {"key", "kind", ...}, or {"key", "missing": why}."""
    if not KEY.match(key):
        return {"key": key, "kind": None, "missing": "Schermata sconosciuta"}
    kind, _, ref = key.partition(":")
    out: dict[str, Any] = {"key": key, "kind": kind, "options": options}
    if kind == "cartello":
        return out  # the curtain draws it itself
    if data is None:
        return {**out, "missing": "Nessun dato dal Portale piloti"}
    live, coming, done = data["live"], data["next"], data["last"]
    if kind == "prossimi":
        events = _typed(coming, options)[: options["rows"]]
        if not events:
            return {**out, "missing": "Nessun evento in programma"}
        return {**out, "events": events}
    if kind == "riepilogo":
        season = data["season"]
        return {**out, "season": season, "live": live[:2], "next": coming[:1],
                "competitions": len(data["competitions"])}
    if kind == "piloti":
        rows = _cut(data["rankings"].get(ref, []), options)
        if not rows:
            return {**out, "missing": f"{RANKINGS[ref]}: il sito non la pubblica"}
        return {**out, "ranking": ref, "title": RANKINGS[ref], "rows": rows}
    if kind == "classifica":
        comps = data["competitions"]
        if ref == "auto":
            comp = None
            for event in _typed(live, options) + _typed(coming, options):
                comp = _find(comps, event.get("competition_id"))
                if comp:
                    break
            if comp is None:
                comp = next(iter(_typed(comps, options)), None)
        else:
            comp = _find(comps, ref)
        if not comp:
            return {**out, "missing": "Competizione non trovata"}
        return {**out, "competition": {**comp, "standings": _cut(comp["standings"], options)}}
    if kind == "evento":
        if ref == "auto":
            pool = _typed(live, options) + _typed(coming, options)
            event = pool[0] if pool else None
        else:
            event = _find(live + coming + done, ref)
        if not event:
            return {**out, "missing": "Nessun evento in corso o in programma"}
        return {**out, "event": event}
    if kind == "risultati":
        if ref in ("auto", "ultimo"):
            pool = _typed(done, options)
            event = pool[0] if pool else None
        else:
            event = _find(done, ref)
        if not event or not event.get("results"):
            return {**out, "missing": "Nessun risultato"}
        return {**out, "event": {**event, "results": _cut(event["results"], options)}}
    return {**out, "missing": "Schermata sconosciuta"}


def _when(event: dict[str, Any]) -> str:
    start = event.get("race_start") or event.get("start") or ""
    return f"{start[8:10]}/{start[5:7]} {start[11:16]}" if len(start) >= 16 else ""


def _comp_label(comp: dict[str, Any]) -> str:
    """Name with the year when the name lacks it: the site has a «4Fun» for every year."""
    name = comp.get("name") or f"Competizione {comp['id']}"
    year = comp.get("year")
    if isinstance(year, int) and str(year) not in name:
        return f"{name} {year}"
    return name


def catalogue(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every screen the data allows, in groups, for the page that composes them."""
    screens: list[dict[str, Any]] = [
        {"key": "prossimi", "group": "Generali", "label": "Prossimi eventi"},
        {"key": "riepilogo", "group": "Generali", "label": "Riepilogo della stagione"},
        {"key": "evento:auto", "group": "Eventi", "label": "Evento in corso o prossimo"},
        {"key": "classifica:auto", "group": "Competizioni",
         "label": "Competizione dell'evento in corso o prossimo"},
    ]
    data = data or {"live": [], "next": [], "last": [], "competitions": [], "rankings": {}}
    for event in data["live"] + data["next"]:
        label = event.get("title") or f"Evento {event['id']}"
        state = "in corso" if event in data["live"] else _when(event)
        screens.append({"key": f"evento:{event['id']}", "group": "Eventi",
                        "label": f"{label} · {state}".strip(" ·"), "type": event.get("type")})
    for comp in data["competitions"]:
        screens.append({"key": f"classifica:{comp['id']}", "group": "Competizioni",
                        "label": _comp_label(comp),
                        "type": comp.get("type")})
    for ref, label in RANKINGS.items():
        if data["rankings"].get(ref):
            screens.append({"key": f"piloti:{ref}", "group": "Classifiche piloti",
                            "label": label})
    screens.append({"key": "risultati:ultimo", "group": "Risultati",
                    "label": "Ultimo evento concluso"})
    for event in data["last"]:
        if event.get("results"):
            screens.append({"key": f"risultati:{event['id']}", "group": "Risultati",
                            "label": f"{event.get('title') or event['id']} · {_when(event)}",
                            "type": event.get("type")})
    for screen in screens:
        screen["kind"] = kind_of(screen["key"])
    return screens


def label_of(key: str, data: dict[str, Any] | None) -> str:
    for screen in catalogue(data):
        if screen["key"] == key:
            return screen["label"]
    kind = kind_of(key)
    return KINDS.get(kind, key) + ("" if ":" not in key else f" {key.split(':', 1)[1]}")


def playlist(
    items: list[dict[str, Any]], data: dict[str, Any] | None, choices: Choices, curtain: bool
) -> list[dict[str, Any]]:
    """A running order as the pages play it: screens without data are left out, and the
    curtain's card only stays in the curtain."""
    shown = []
    for item in items:
        if item["key"] == "cartello" and not curtain:
            continue
        screen = resolve(item["key"], data, choices.options(item["key"]))
        if "missing" not in screen:
            shown.append({**screen, "seconds": item["seconds"]})
    return shown


class Stage:
    """What /schermo has on air: one screen, a running order in rotation, or nothing."""

    def __init__(self) -> None:
        self.seq = 0
        """Grows at every change: the page starts the rotation again."""
        self.key: str | None = None
        self.lineup: str | None = None

    def show(self, key: str | None = None, lineup: str | None = None) -> None:
        if key is not None and (not KEY.match(key) or key == "cartello"):
            raise ValueError("Schermata sconosciuta")
        self.key, self.lineup = key, None if key else lineup
        self.seq += 1

    def state(self) -> dict[str, Any]:
        return {"seq": self.seq, "key": self.key, "lineup": self.lineup}
