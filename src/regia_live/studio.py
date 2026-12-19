"""What the regia adds over the game for OBS: transitions, countdown, pop-ups, extra pictures.

Everything the director chooses lives in grafiche.json in the data folder (next to
scelte.json), the uploaded pictures in the folder "immagini" beside it: nothing in the code,
each director their own. What is on air (pop-up queue, countdown running, picture on screen)
is only in memory.
"""

import json
import logging
import re
import secrets
import threading
import time
import unicodedata
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

STUDIO_FILE = "grafiche.json"
IMAGES_DIR = "immagini"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 60
MAX_CARDS = 40
PRESETS = [0.3, 0.5, 0.8, 1.0, 1.5, 2.0]
"""Ready durations of the transitions, in seconds."""

STYLES = {
    "taglio": "Taglio",
    "dissolvenza": "Dissolvenza",
    "tendina": "Tendina",
    "scorrimento": "Scorrimento",
    "alto": "Scende dall'alto",
    "basso": "Sale dal basso",
}
TRANSITIONS: dict[str, dict[str, Any]] = {
    "replay": {
        "label": "Tendina del replay (nel gioco)",
        "help": "La disegna rFactor 2 con le grafiche MDS. Almeno 0,7 s: la regia taglia "
        "sotto la tendina, che il gioco fa partire fino a mezzo secondo dopo.",
        "styles": ["tendina"], "min": 0.7, "default": {"style": "tendina", "s": 0.8},
    },
    "curtain_in": {
        "label": "Sipario: entrata", "help": "Quando il sipario scende sul gioco.",
        "styles": ["taglio", "dissolvenza", "tendina", "scorrimento"],
        "default": {"style": "dissolvenza", "s": 0.6},
    },
    "curtain_out": {
        "label": "Sipario: uscita", "help": "Quando il sipario si alza.",
        "styles": ["taglio", "dissolvenza", "tendina", "scorrimento"],
        "default": {"style": "dissolvenza", "s": 0.6},
    },
    "curtain_change": {
        "label": "Sipario: cambio schermata", "help": "Tra una schermata e l'altra della scaletta.",
        "styles": ["taglio", "dissolvenza", "tendina", "scorrimento"],
        "default": {"style": "dissolvenza", "s": 0.5},
    },
    "screen_change": {
        "label": "Schermo: entrata, uscita e cambio",
        "help": "Le schermate e le immagini a schermo intero su /schermo.",
        "styles": ["taglio", "dissolvenza", "tendina", "scorrimento"],
        "default": {"style": "dissolvenza", "s": 0.5},
    },
    "bug": {
        "label": "Logo in un angolo: entrata e uscita", "help": "",
        "styles": ["taglio", "dissolvenza", "scorrimento"],
        "default": {"style": "dissolvenza", "s": 0.5},
    },
    "countdown": {
        "label": "Conto alla rovescia: entrata e uscita", "help": "",
        "styles": ["taglio", "dissolvenza", "alto", "basso"],
        "default": {"style": "dissolvenza", "s": 0.8},
    },
    "popup_in": {
        "label": "Pop-up: entrata (predefinita delle schede nuove)", "help": "",
        "styles": ["taglio", "dissolvenza", "alto", "basso"],
        "default": {"style": "basso", "s": 0.5},
    },
    "popup_out": {
        "label": "Pop-up: uscita (predefinita delle schede nuove)", "help": "",
        "styles": ["taglio", "dissolvenza", "alto", "basso"],
        "default": {"style": "dissolvenza", "s": 0.5},
    },
}
POSITIONS = {
    "alto-sinistra": "In alto a sinistra", "alto-centro": "In alto al centro",
    "alto-destra": "In alto a destra", "basso-sinistra": "In basso a sinistra",
    "basso-centro": "In basso al centro", "basso-destra": "In basso a destra",
}
CORNERS = {k: v for k, v in POSITIONS.items() if not k.endswith("centro")}
CARD_TYPES = {
    "sponsor": "Sponsor",
    "evento": "Prossimo evento",
    "portale": "Funzioni del portale",
    "canale": "Canale",
}
PLATFORMS = {"youtube": "YouTube", "twitch": "Twitch", "instagram": "Instagram",
             "facebook": "Facebook", "tiktok": "TikTok", "discord": "Discord", "altro": "Altro"}
CARD_TEXT = {"name": 40, "title": 60, "text": 160, "url": 300, "event_id": 40}
TEXT = {"title": 60, "end_text": 40}

DEFAULT_CARDS = [
    {"id": "prossimo-evento", "name": "Prossimo evento", "type": "evento", "title": "",
     "text": "Iscriviti sul sito", "image": "", "url": "", "event_id": "", "platform": "",
     "position": "basso-sinistra", "seconds": 12},
    {"id": "canale-youtube", "name": "Canale YouTube", "type": "canale", "title": "",
     "text": "Iscriviti al canale", "image": "", "url": "", "event_id": "",
     "platform": "youtube", "position": "basso-destra", "seconds": 10},
]
DEFAULTS: dict[str, Any] = {
    "transitions": {k: dict(v["default"]) for k, v in TRANSITIONS.items()},
    "countdown": {"seconds": 600, "title": "La diretta inizia tra", "end_text": "Si parte",
                  "position": "centro", "hide_after_s": 10},
    "cards": DEFAULT_CARDS,
    "rotation": {"enabled": False, "every_min": 10, "cards": ["prossimo-evento"]},
    "images": [],
}
COUNTDOWN_POSITIONS = {"centro": "Al centro", **CORNERS}


def wipe_cut(seconds: float) -> float:
    """When the regia cuts under the replay wipe: covered from 12 % to 88 % of the wipe, which
    the game starts up to half a second late (it reads the graphics every 500 ms)."""
    return round(0.12 * seconds + 0.5, 2)


# Checks

def _text(value: Any, name: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{name}: testo fino a {limit} caratteri")
    return value.strip()


def _url(value: Any, name: str) -> str:
    value = _text(value, name, 300)
    if value and not value.startswith(("https://", "http://")):
        raise ValueError(f"{name}: un indirizzo http:// o https://")
    return value


def check_transition(key: str, value: Any) -> dict[str, Any]:
    if key not in TRANSITIONS:
        raise ValueError(f"Transizione sconosciuta: {key}")
    info = TRANSITIONS[key]
    if not isinstance(value, dict):
        raise ValueError("Transizione non valida")
    style, seconds = value.get("style"), value.get("s")
    if style not in info["styles"]:
        raise ValueError(f"{info['label']}: tipo non adatto")
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        raise ValueError(f"{info['label']}: durata in secondi")
    low = info.get("min", 0.1)
    if style == "taglio":
        seconds = 0
    elif not low <= seconds <= 5:
        raise ValueError(f"{info['label']}: durata da {str(low).replace('.', ',')} a 5 s")
    return {"style": style, "s": round(float(seconds), 2)}


def check_countdown(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Conto alla rovescia non valido")
    out = {**DEFAULTS["countdown"], **value}
    if set(out) != set(DEFAULTS["countdown"]):
        raise ValueError("Conto alla rovescia: voce sconosciuta")
    seconds, hide = out["seconds"], out["hide_after_s"]
    if type(seconds) is not int or not 10 <= seconds <= 4 * 3600:
        raise ValueError("Durata: da 10 secondi a 4 ore")
    if type(hide) is not int or not 0 <= hide <= 600:
        raise ValueError("Resta a zero: da 0 a 600 secondi")
    if out["position"] not in COUNTDOWN_POSITIONS:
        raise ValueError("Posizione sconosciuta")
    for name, limit in TEXT.items():
        out[name] = _text(out[name], name, limit)
    return out


def check_card(card: Any, images: set[str]) -> dict[str, Any]:
    if not isinstance(card, dict):
        raise ValueError("Scheda non valida")
    out = {"id": card.get("id")}
    for name, limit in CARD_TEXT.items():
        out[name] = _text(card.get(name), name, limit)
    if not out["name"]:
        raise ValueError("La scheda ha bisogno di un nome")
    if card.get("type") not in CARD_TYPES:
        raise ValueError(f"{out['name']}: tipo di scheda sconosciuto")
    out["type"] = card["type"]
    out["url"] = _url(card.get("url"), f"{out['name']}: indirizzo")
    image = card.get("image") or ""
    if image and image not in images:
        raise ValueError(f"{out['name']}: immagine non trovata")
    out["image"] = image
    platform = card.get("platform") or ""
    if platform and platform not in PLATFORMS:
        raise ValueError(f"{out['name']}: piattaforma sconosciuta")
    out["platform"] = platform
    if card.get("position") not in POSITIONS:
        raise ValueError(f"{out['name']}: posizione sconosciuta")
    out["position"] = card["position"]
    seconds = card.get("seconds")
    if type(seconds) is not int or not 3 <= seconds <= 300:
        raise ValueError(f"{out['name']}: a schermo da 3 a 300 secondi")
    out["seconds"] = seconds
    for side in ("enter", "exit"):
        if card.get(side) is not None:
            out[side] = check_transition("popup_in" if side == "enter" else "popup_out",
                                         card[side])
    return out


def _slug(text: str, taken: set[str], fallback: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:30] or fallback
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def check_cards(cards: Any, images: set[str]) -> list[dict[str, Any]]:
    if not isinstance(cards, list) or len(cards) > MAX_CARDS:
        raise ValueError(f"Schede: al massimo {MAX_CARDS}")
    out: list[dict[str, Any]] = []
    for card in cards:
        clean = check_card(card, images)
        taken = {c["id"] for c in out}
        cid = clean["id"]
        if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9-]{1,40}", cid) or cid in taken:
            clean["id"] = _slug(clean["name"], taken, "scheda")
        out.append(clean)
    return out


def check_rotation(value: Any, cards: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Rotazione non valida")
    out = {**DEFAULTS["rotation"], **value}
    if type(out["enabled"]) is not bool:
        raise ValueError("Rotazione: accesa o spenta")
    if type(out["every_min"]) is not int or not 1 <= out["every_min"] <= 180:
        raise ValueError("Rotazione: ogni 1-180 minuti")
    ids = {c["id"] for c in cards}
    if not isinstance(out["cards"], list):
        raise ValueError("Rotazione: elenco di schede")
    out["cards"] = [c for c in out["cards"] if c in ids]
    return {k: out[k] for k in DEFAULTS["rotation"]}


# Pictures

SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
)
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def picture_type(head: bytes) -> str | None:
    """PNG, JPEG or WebP from the first bytes, whatever the file name says."""
    for signature, ext, _ in SIGNATURES:
        if head.startswith(signature):
            return ext
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def safe_name(name: str) -> str:
    """A readable label from the uploaded file name: no folders, no odd characters."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name)
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 _-]+", "", plain).strip()[:40] or "immagine"


FILE_NAME = re.compile(r"^[a-z0-9-]{1,48}\.(png|jpg|webp)$")


class Studio:
    """grafiche.json and the pictures: read at start (defaults the first time), saved at once."""

    def __init__(self, folder: Path | None):
        self._folder = folder
        self._path = folder / STUDIO_FILE if folder else None
        self._lock = threading.Lock()
        self.data = deepcopy(DEFAULTS)
        if self._path and self._path.exists():
            try:
                self.data = self._checked(json.loads(self._path.read_text("utf-8")))
            except (ValueError, OSError, AttributeError, TypeError, KeyError):
                log.warning("%s unreadable: starting from the defaults", STUDIO_FILE)
                self.data = deepcopy(DEFAULTS)

    def _checked(self, stored: dict[str, Any]) -> dict[str, Any]:
        images = [i for i in stored.get("images", []) if isinstance(i, dict)
                  and isinstance(i.get("file"), str) and FILE_NAME.match(i["file"])
                  and self.images_dir and (self.images_dir / i["file"]).exists()]
        ids = {i["id"] for i in images}
        transitions = dict(DEFAULTS["transitions"])
        for key, value in (stored.get("transitions") or {}).items():
            if key in TRANSITIONS:
                transitions[key] = check_transition(key, value)
        cards = check_cards(stored.get("cards", DEFAULT_CARDS), ids)
        return {
            "transitions": transitions,
            "countdown": check_countdown(stored.get("countdown") or {}),
            "cards": cards,
            "rotation": check_rotation(stored.get("rotation") or {}, cards),
            "images": images,
        }

    @property
    def images_dir(self) -> Path | None:
        return self._folder / IMAGES_DIR if self._folder else None

    def _save(self) -> None:
        if self._path:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
            tmp.replace(self._path)

    def image_ids(self) -> set[str]:
        return {i["id"] for i in self.data["images"]}

    def set_transitions(self, changes: Any) -> None:
        if not isinstance(changes, dict):
            raise ValueError("Transizioni non valide")
        checked = {k: check_transition(k, v) for k, v in changes.items()}
        with self._lock:
            self.data["transitions"].update(checked)
            self._save()

    def set_countdown(self, value: Any) -> None:
        checked = check_countdown({**self.data["countdown"], **(value or {})})
        with self._lock:
            self.data["countdown"] = checked
            self._save()

    def set_cards(self, cards: Any, rotation: Any = None) -> None:
        checked = check_cards(cards, self.image_ids())
        with self._lock:
            self.data["cards"] = checked
            self.data["rotation"] = check_rotation(
                rotation if rotation is not None else self.data["rotation"], checked)
            self._save()

    def set_rotation(self, rotation: Any) -> None:
        with self._lock:
            self.data["rotation"] = check_rotation(
                {**self.data["rotation"], **(rotation or {})}, self.data["cards"])
            self._save()

    def card(self, card_id: str) -> dict[str, Any] | None:
        return next((c for c in self.data["cards"] if c["id"] == card_id), None)

    def transition(self, key: str) -> dict[str, Any]:
        return self.data["transitions"][key]

    def add_image(self, name: str, body: bytes) -> dict[str, Any]:
        if not self.images_dir:
            raise ValueError("Nessuna cartella dei dati")
        if len(body) > MAX_IMAGE_BYTES:
            raise ValueError(f"Immagine troppo grande: al massimo {MAX_IMAGE_BYTES // 1048576} MB")
        if not body:
            raise ValueError("File vuoto")
        ext = picture_type(body[:16])
        if not ext:
            raise ValueError("Solo immagini PNG, JPG o WebP")
        with self._lock:
            if len(self.data["images"]) >= MAX_IMAGES:
                raise ValueError(f"Al massimo {MAX_IMAGES} immagini: eliminane qualcuna")
            label = safe_name(name)
            image_id = _slug(label, self.image_ids(), "immagine")
            file = f"{image_id}-{secrets.token_hex(3)}.{ext}"
            self.images_dir.mkdir(parents=True, exist_ok=True)
            (self.images_dir / file).write_bytes(body)
            image = {"id": image_id, "name": label, "file": file, "type": MEDIA_TYPES[ext],
                     "bytes": len(body)}
            self.data["images"].append(image)
            self._save()
            return image

    def remove_image(self, image_id: str) -> None:
        with self._lock:
            image = next((i for i in self.data["images"] if i["id"] == image_id), None)
            if not image:
                raise ValueError("Immagine non trovata")
            self.data["images"].remove(image)
            for card in self.data["cards"]:
                if card["image"] == image_id:
                    card["image"] = ""
            self._save()
            if self.images_dir:
                (self.images_dir / image["file"]).unlink(missing_ok=True)

    def image(self, image_id: str) -> dict[str, Any] | None:
        return next((i for i in self.data["images"] if i["id"] == image_id), None)

    def image_path(self, file: str) -> Path | None:
        """The file of an uploaded picture, only for names the regia itself gave."""
        if not self.images_dir or not FILE_NAME.match(file):
            return None
        if not any(i["file"] == file for i in self.data["images"]):
            return None
        path = self.images_dir / file
        return path if path.is_file() else None


# What is on air

class OnAir:
    """Pop-ups (one at a time, the others queued, the rotation), the countdown, the picture
    on the whole screen and the logo in a corner. Time from `clock`, moved on at each read."""

    def __init__(self, studio: Studio, clock: Callable[[], float] = time.time):
        self._studio, self._clock = studio, clock
        self._lock = threading.Lock()
        self.popup: dict[str, Any] | None = None
        """{"seq", "card", "until", "gone"}: shown until `until`, leaving until `gone`."""
        self.queue: list[str] = []
        self._seq = 0
        self._next_rotation: float | None = None
        self._rotation_index = 0
        self.countdown: dict[str, Any] | None = None
        """{"ends", "seconds"} while it runs, with "paused_left" when paused."""
        self.picture: dict[str, Any] | None = None
        self.bug: dict[str, Any] | None = None

    # Pop-ups

    def send(self, card_id: str) -> None:
        if not self._studio.card(card_id):
            raise ValueError("Scheda non trovata")
        with self._lock:
            self._move()
            if self.popup is None:
                self._start(card_id)
            elif card_id not in self.queue and card_id != self.popup["card"]:
                self.queue.append(card_id)

    def clear(self) -> None:
        """Togli: the pop-up on screen leaves, the queue is emptied."""
        with self._lock:
            self.queue.clear()
            if self.popup and self._clock() < self.popup["until"]:
                now = self._clock()
                self.popup["until"] = now
                self.popup["gone"] = now + self._exit_s(self.popup["card"])

    def _exit_s(self, card_id: str) -> float:
        card = self._studio.card(card_id) or {}
        return (card.get("exit") or self._studio.transition("popup_out"))["s"]

    def _start(self, card_id: str) -> None:
        card = self._studio.card(card_id)
        if not card:
            return
        now = self._clock()
        enter = (card.get("enter") or self._studio.transition("popup_in"))["s"]
        until = now + enter + card["seconds"]
        self._seq += 1
        self.popup = {"seq": self._seq, "card": card_id, "until": until,
                      "gone": until + self._exit_s(card_id)}

    def _move(self) -> None:
        now = self._clock()
        rotation = self._studio.data["rotation"]
        if rotation["enabled"] and rotation["cards"]:
            if self._next_rotation is None:
                self._next_rotation = now
            if now >= self._next_rotation:
                self._next_rotation = now + rotation["every_min"] * 60
                for _ in rotation["cards"]:  # the next one not already waiting
                    card = rotation["cards"][self._rotation_index % len(rotation["cards"])]
                    self._rotation_index += 1
                    if card not in self.queue and (not self.popup or self.popup["card"] != card):
                        self.queue.append(card)
                        break
        else:
            self._next_rotation = None
        if self.popup and now >= self.popup["gone"]:
            self.popup = None
        while self.popup is None and self.queue:
            card = self.queue.pop(0)
            if self._studio.card(card):
                self._start(card)

    def rotation_restart(self) -> None:
        with self._lock:
            self._next_rotation = None

    def popup_state(self) -> dict[str, Any]:
        with self._lock:
            self._move()
            now = self._clock()
            rotation = self._studio.data["rotation"]
            out: dict[str, Any] = {
                "queue": list(self.queue),
                "rotation_next_s": round(self._next_rotation - now)
                if rotation["enabled"] and self._next_rotation else None,
                "current": None,
            }
            if self.popup:
                out["current"] = {
                    "seq": self.popup["seq"], "card": self.popup["card"],
                    "leaving": now >= self.popup["until"],
                    "left_s": max(0, round(self.popup["until"] - now, 1)),
                }
            return out

    # Countdown

    def countdown_start(self) -> None:
        seconds = self._studio.data["countdown"]["seconds"]
        with self._lock:
            self.countdown = {"ends": self._clock() + seconds, "seconds": seconds}

    def countdown_pause(self) -> None:
        with self._lock:
            c = self.countdown
            if not c:
                return
            if "paused_left" in c:
                c["ends"] = self._clock() + c.pop("paused_left")
            else:
                c["paused_left"] = max(0.0, c["ends"] - self._clock())

    def countdown_stop(self) -> None:
        with self._lock:
            self.countdown = None

    def countdown_state(self) -> dict[str, Any] | None:
        with self._lock:
            c = self.countdown
            if not c:
                return None
            now = self._clock()
            left = c["paused_left"] if "paused_left" in c else max(0.0, c["ends"] - now)
            settings = self._studio.data["countdown"]
            if left == 0 and "paused_left" not in c and settings["hide_after_s"] and \
                    now - c["ends"] > settings["hide_after_s"]:
                self.countdown = None
                return None
            return {"left_ms": round(left * 1000), "paused": "paused_left" in c,
                    "seconds": c["seconds"]}

    # Pictures on screen

    def show_picture(self, image_id: str | None) -> None:
        if image_id and not self._studio.image(image_id):
            raise ValueError("Immagine non trovata")
        self.picture = {"image": image_id} if image_id else None

    def show_bug(self, image_id: str | None, corner: str = "alto-destra", size: int = 12) -> None:
        if image_id and not self._studio.image(image_id):
            raise ValueError("Immagine non trovata")
        if corner not in CORNERS:
            raise ValueError("Angolo sconosciuto")
        if type(size) is not int or not 4 <= size <= 40:
            raise ValueError("Misura del logo: da 4 a 40 (% dell'altezza)")
        self.bug = {"image": image_id, "corner": corner, "size": size} if image_id else None

    def forget_image(self, image_id: str) -> None:
        if self.picture and self.picture["image"] == image_id:
            self.picture = None
        if self.bug and self.bug["image"] == image_id:
            self.bug = None


# The game's own files: the replay wipe and the countdown of the MDS graphics

DURATION = re.compile(r"(animation-duration:\s*)[0-9.]+s|(animation:\s*mds-[a-z]+\s+)[0-9.]+s")
COUNTDOWN_SECONDS = re.compile(r'("countdownSeconds"\s*:\s*)\d+')


def write_game_graphics(game: Path, wipe_s: float, countdown_s: int | None, stamp: str) -> str:
    """Puts the durations in <rFactor 2>\\overlays\\MDS (custom.css and config.json), each file
    with a .bak- copy first. The game reads them when its graphics load (DA VERIFICARE)."""
    folder = game / "overlays" / "MDS"
    css, conf = folder / "custom.css", folder / "config.json"
    if not css.is_file():
        raise ValueError("Grafiche MDS non installate nel gioco: usa installa-plugin.bat")
    done = []
    text = css.read_text("utf-8")
    seconds = f"{wipe_s:g}s"
    new = DURATION.sub(lambda m: f"{m.group(1) or m.group(2)}{seconds}", text)
    if new != text:
        (folder / f"custom.css.bak-{stamp}").write_text(text, "utf-8")
        css.write_text(new, "utf-8")
        done.append(f"tendina del replay a {seconds}")
    if countdown_s is not None and conf.is_file():
        text = conf.read_text("utf-8-sig")
        new = COUNTDOWN_SECONDS.sub(lambda m: f"{m.group(1)}{countdown_s}", text)
        if new != text:
            (folder / f"config.json.bak-{stamp}").write_text(text, "utf-8")
            conf.write_text(new, "utf-8")
            done.append(f"conto alla rovescia del gioco a {countdown_s} s")
    if not done:
        return "Grafiche del gioco già così."
    return "Grafiche del gioco: " + ", ".join(done) + " (copie .bak- accanto)."
