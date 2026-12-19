"""Public data of the drivers' site (the "Portale piloti"), for the OBS screens.

The site publishes one JSON file (contract: docs/site-regia.md of the portal, version 1).
The regia reads it every few minutes from the address in config.json, keeps the last good
copy in its data folder and shows that one when the site does not answer. An empty address
turns the whole thing off.

Fields the regia does not know are kept and ignored; a field may be null anywhere. Only a
different "version" makes the regia refuse new data (and keep the copy it has).
"""

import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

VERSION = 1
CACHE_FILE = "portale.json"
MAX_BYTES = 4 * 1024 * 1024
LISTS = ("live", "next", "last", "competitions")
RANKINGS = {"dr": "Classifica DR", "sr": "Classifica SR", "ta": "Classifica TA"}
TYPES = {
    "timeattack": "Time Attack",
    "hotlap": "Hotlap Challenge",
    "4fun": "4Fun",
    "campionato": "Campionato",
}


def _now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _url(value: Any) -> str | None:
    """Only plain web addresses reach the pages: anything else becomes "no image"."""
    if isinstance(value, str) and value.startswith(("https://", "http://")):
        return value
    return None


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _people(rows: Any) -> list[dict[str, Any]]:
    clean = []
    for row in _dicts(rows):
        row = dict(row)
        row["avatar_url"] = _url(row.get("avatar_url"))
        clean.append(row)
    return clean


def _event(event: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(event.get("id"), int):
        return None
    event = dict(event)
    for key in ("image_url", "track_image_url", "url"):
        event[key] = _url(event.get(key))
    event["sessions"] = _dicts(event.get("sessions"))
    event["results"] = _people(event.get("results"))
    if not isinstance(event.get("fastest_lap"), dict):
        event["fastest_lap"] = None
    return event


def clean(data: dict[str, Any]) -> dict[str, Any]:
    """The site's JSON with every list a list and every item usable: nothing else changes."""
    data = dict(data)
    site = data.get("site") if isinstance(data.get("site"), dict) else {}
    data["site"] = {**site, "logo_url": _url(site.get("logo_url")), "url": _url(site.get("url"))}
    for key in ("live", "next", "last"):
        data[key] = [e for e in map(_event, _dicts(data.get(key))) if e]
    competitions = []
    for comp in _dicts(data.get("competitions")):
        ref = comp.get("id")
        # The site sends text ids («serie1»); numbers are fine too.
        number = isinstance(ref, int) and not isinstance(ref, bool)
        if number or (isinstance(ref, str) and ref.strip()):
            competitions.append({**comp, "standings": _people(comp.get("standings"))})
    data["competitions"] = competitions
    rankings = data.get("rankings") if isinstance(data.get("rankings"), dict) else {}
    data["rankings"] = {key: _people(rankings.get(key)) for key in RANKINGS}
    data["season"] = data.get("season") if isinstance(data.get("season"), dict) else {}
    return data


class PortalError(Exception):
    pass


def fetch(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "MDS-Regia", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
            body = reply.read(MAX_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise PortalError(f"il sito non risponde ({reason})") from exc
    if len(body) > MAX_BYTES:
        raise PortalError("risposta troppo grande")
    return body


class Portal:
    """Reads the site's data, keeps the last good copy, says how the last reading went."""

    def __init__(
        self,
        url: str,
        folder: Path | None,
        every_s: int = 180,
        timeout_s: float = 6,
        fetcher: Callable[[str, float], bytes] = fetch,
    ):
        self.url, self.every_s, self.timeout_s = url, every_s, timeout_s
        self._cache = folder / CACHE_FILE if folder else None
        self._fetch = fetcher
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._started = self._run_thread = False
        self.data: dict[str, Any] | None = None
        self.updated_at: str | None = None
        """When the copy in use was read from the site (this PC's clock)."""
        self.checked_at: str | None = None
        self.error = ""
        self.warning = ""
        self._load_cache()

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    def _load_cache(self) -> None:
        if not self._cache or not self._cache.exists():
            return
        try:
            stored = json.loads(self._cache.read_text("utf-8"))
            data = stored["data"]
            if data.get("version") != VERSION:
                return
            self.data, self.updated_at = clean(data), stored.get("fetched_at")
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            log.warning("%s unreadable: waiting for the site", CACHE_FILE)

    def refresh(self) -> bool:
        """One reading. True when new data is in use."""
        if not self.enabled:
            return False
        with self._lock:
            self.checked_at = _now_text()
            try:
                body = self._fetch(self.url, self.timeout_s)
                try:
                    data = json.loads(body.decode("utf-8-sig"))
                except (UnicodeDecodeError, ValueError) as exc:
                    raise PortalError("risposta non valida (non è JSON)") from exc
                if not isinstance(data, dict):
                    raise PortalError("risposta non valida")
            except PortalError as exc:
                self.error = f"Portale piloti: {exc}."
                if self.data:
                    self.error += f" Resta la lettura delle {self.updated_at[11:16]}."
                log.warning(self.error)
                return False
            self.error = ""
            if data.get("version") != VERSION:
                self.warning = (
                    f"Il Portale piloti manda i dati in versione {data.get('version')}: questa "
                    f"regia legge la versione {VERSION}. Aggiorna la regia."
                )
                log.warning(self.warning)
                return False
            self.warning = ""
            self.data, self.updated_at = clean(data), self.checked_at
            if self._cache:
                tmp = self._cache.with_suffix(".tmp")
                stored = {"fetched_at": self.updated_at, "data": data}
                tmp.write_text(json.dumps(stored, ensure_ascii=False), "utf-8")
                tmp.replace(self._cache)
            return True

    def run(self) -> None:
        """Background thread: read now, then every every_s seconds or when asked."""
        while not self._stop.is_set():
            try:
                self.refresh()
            except Exception:  # never let the thread die: the copy stays in use
                log.exception("portal reading failed")
            self._wake.wait(self.every_s)
            self._wake.clear()

    def start(self) -> None:
        """The reading thread; with the address empty it starts once one is set."""
        self._run_thread = True
        if self.enabled and not self._started:
            self._started = True
            threading.Thread(target=self.run, name="portale", daemon=True).start()

    def reconfigure(self, url: str, every_s: int, timeout_s: float) -> None:
        """New settings from the panel: read again at once with the new address."""
        changed = url != self.url
        self.url, self.every_s, self.timeout_s = url, every_s, timeout_s
        if changed:
            self.error = self.warning = ""
        if self._run_thread and self.enabled and not self._started:
            self.start()
        elif changed:
            self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def status(self) -> dict[str, Any]:
        data = self.data or {}
        return {
            "enabled": self.enabled,
            "url": self.url,
            "has_data": self.data is not None,
            "updated_at": self.updated_at,
            "generated_at": data.get("generated_at"),
            "checked_at": self.checked_at,
            "error": self.error,
            "warning": self.warning,
            "site": data.get("site") or {},
        }

