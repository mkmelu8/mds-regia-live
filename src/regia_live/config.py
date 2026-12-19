"""Settings of the director PC, in config.json inside the data folder (never in git).

The program runs on the PC that does the direction and answers only on that PC: no
password, nothing reachable from the network.
"""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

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

    def check(self) -> None:
        if not 1024 <= self.port <= 65535 or not 1 <= self.game_port <= 65535:
            raise ValueError("porta non valida")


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
