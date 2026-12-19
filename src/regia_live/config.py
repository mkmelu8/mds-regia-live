"""Settings of the director PC, in config.json inside the data folder (never in git).

The program runs on the PC that does the direction and answers only on that PC: no
password, nothing reachable from the network.
"""

import json
import os
import re
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

HOST = "127.0.0.1"


@dataclass
class Config:
    port: int = 8097
    game_host: str = "127.0.0.1"
    game_port: int = 5397
    """Web interface of the spectator client: 5397 in rF2."""
    plugin_hotkey: bool = True
    """Press Ctrl+A to switch the rF2autocam plugin off while the director holds a car."""
    launch_game: bool = True
    """Start rFactor 2 set up for the broadcast when the regia starts, if it is not open yet."""
    game_width: int = 1920
    game_height: int = 1080
    """The game's resolution, in a window, for the broadcast."""
    visible_cars: int = 20
    """Cars the game draws ("Max Visible Vehicles")."""
    game_folder: str = ""
    """rFactor 2's folder; empty: the usual Steam one."""
    obs_launch: bool = True
    """OBS mode: put the panels in OBS and open it before the game, if it is not open yet."""
    obs_path: str = ""
    """obs64.exe; empty: the usual places."""
    obs_wait_s: int = 10
    """Seconds left to OBS to open before the game starts."""
    portal_url: str = "https://www.mds-portal.com/regia.json"
    """Public data of the drivers' site for the OBS screens; empty: no screens."""
    portal_every_s: int = 180
    """How often the regia reads it, in seconds."""
    portal_timeout_s: int = 6
    site_url: str = ""
    """Address of the site shown in the pop-ups; empty: the one the drivers' site gives."""

    def check(self) -> None:
        for name, field in FIELDS.items():
            value = getattr(self, name)
            kind = field["kind"]
            if kind == "bool":
                if type(value) is not bool:
                    raise ValueError(f"{field['label']}: sì o no")
            elif kind == "int":
                low, high = field["min"], field["max"]
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"{field['label']}: un numero intero da {low} a {high}")
            else:
                if not isinstance(value, str) or len(value) > field.get("max_len", 260):
                    raise ValueError(f"{field['label']}: testo troppo lungo")
                if kind == "url" and value and not value.startswith(("https://", "http://")):
                    raise ValueError(f"{field['label']}: un indirizzo http:// o https://, o vuoto")
                if kind == "host" and not re.fullmatch(r"[A-Za-z0-9.\-]{1,253}", value):
                    raise ValueError(f"{field['label']}: un nome o un indirizzo IP")

    def changed(self, changes: dict[str, Any]) -> "Config":
        """A copy with these changes, checked; unknown names are refused."""
        for name in changes:
            if name not in FIELDS:
                raise ValueError(f"Impostazione sconosciuta: {name}")
        config = replace(self, **changes)
        config.check()
        return config


def _f(label: str, kind: str, group: str, help: str = "", live: bool = False, **limits: Any):
    return {"label": label, "kind": kind, "group": group, "help": help, "live": live, **limits}


FIELDS: dict[str, dict[str, Any]] = {
    "port": _f("Porta della regia", "int", "Regia", "Pannelli e pagine di OBS: "
               "http://127.0.0.1:<porta>/", min=1024, max=65535),
    "plugin_hotkey": _f("Ctrl+A per il plugin delle camere", "bool", "Regia",
                        "Spegne rF2autocam quando scegli un pilota"),
    "game_host": _f("Indirizzo del gioco", "host", "Gioco",
                    "Dove risponde la WebUI del client spettatore"),
    "game_port": _f("Porta della WebUI del gioco", "int", "Gioco", "5397 in rFactor 2",
                    min=1, max=65535),
    "launch_game": _f("Avvia rFactor 2 con la regia", "bool", "Gioco",
                      "Impostato per la diretta, se non è già aperto"),
    "game_width": _f("Larghezza del gioco", "int", "Gioco", "In pixel, in finestra",
                     min=640, max=7680),
    "game_height": _f("Altezza del gioco", "int", "Gioco", "In pixel", min=360, max=4320),
    "visible_cars": _f("Auto visibili", "int", "Gioco", "Max Visible Vehicles", min=1, max=105),
    "game_folder": _f("Cartella di rFactor 2", "text", "Gioco",
                      "Vuota: quella solita di Steam"),
    "obs_launch": _f("Apri OBS con i pannelli", "bool", "OBS", "Solo in modalità OBS"),
    "obs_path": _f("Programma di OBS (obs64.exe)", "text", "OBS", "Vuoto: i posti soliti"),
    "obs_wait_s": _f("Attesa dopo l'apertura di OBS", "int", "OBS", "Secondi",
                     min=0, max=120),
    "portal_url": _f("Indirizzo dei dati del Portale piloti", "url", "Portale piloti",
                     "regia.json del sito; vuoto: schermate spente", live=True),
    "portal_every_s": _f("Ogni quanto leggerli", "int", "Portale piloti", "Secondi",
                         live=True, min=30, max=3600),
    "portal_timeout_s": _f("Attesa massima del sito", "int", "Portale piloti", "Secondi",
                           live=True, min=1, max=60),
    "site_url": _f("Indirizzo del sito nei pop-up", "url", "Portale piloti",
                   "Vuoto: quello indicato dal Portale piloti", live=True),
}


def save(folder: Path, config: Config) -> None:
    path = folder / "config.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(config), indent=2), "utf-8")
    tmp.replace(path)


def data_dir() -> Path:
    if custom := os.environ.get("REGIA_DATA"):
        return Path(custom)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MDS-Regia"


def load(folder: Path) -> Config:
    """Read config.json, creating it, adding new keys and dropping old ones."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.json"
    stored = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    known = {f.name for f in fields(Config)}
    config = Config(**{k: v for k, v in stored.items() if k in known})
    config.check()
    if stored.keys() != known:
        path.write_text(json.dumps(asdict(config), indent=2), "utf-8")
    return config
