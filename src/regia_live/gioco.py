"""rFactor 2 set up for the broadcast while the regia uses it, and put back when the game closes.

Before starting the game the regia changes only these values, keeping a dated copy (.bak-) of
each file it touches and writing down the old values in ripristino.json:

- UserData\\Config_DX11.ini: VideoResW, VideoResH and CustomVidRes (1920x1080), WindowedMode=1
  (in a window) and Borderless=0: with Borderless=1 the game fills the whole screen at the
  desktop's resolution, whatever VideoResW/H say (seen on a director PC, 2026-12-19; that
  CustomVidRes is what fixes the size is DA VERIFICARE);
- UserData\\player\\player.JSON: "Max Visible Vehicles" (20);
- UserData\\player\\CustomPluginVariables.JSON: rF2autocam_x64.dll " Enabled":1 (camera plugin on).

The game writes these files again when it quits, so they are put back only once rFactor 2 is
closed: the old values return and the camera plugin is switched off. Files are edited as text,
byte for byte, so the rest of each file stays exactly as the game wrote it.
"""

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .plugin import STEAM, running

STEAM_APP = "steam://rungameid/365960"  # rFactor 2 on Steam
RECORD = "ripristino.json"
INI = Path("UserData") / "Config_DX11.ini"
PLAYER = Path("UserData") / "player" / "player.JSON"
PLUGINS = Path("UserData") / "player" / "CustomPluginVariables.JSON"
PLUGIN_DLL = "rF2autocam_x64.dll"


@dataclass(frozen=True)
class Setting:
    file: Path
    key: str
    value: str
    label: str


def settings(width: int, height: int, visible_cars: int) -> list[Setting]:
    return [
        Setting(INI, "VideoResW", str(width), "larghezza"),
        Setting(INI, "VideoResH", str(height), "altezza"),
        Setting(INI, "CustomVidRes", f"({width}, {height})", "risoluzione"),
        Setting(INI, "WindowedMode", "1", "in finestra"),
        Setting(INI, "Borderless", "0", "finestra con bordo"),
        Setting(PLAYER, "Max Visible Vehicles", str(visible_cars), "auto visibili"),
        Setting(PLUGINS, PLUGIN_DLL, "1", "plugin camera"),
    ]


def _pattern(setting: Setting) -> re.Pattern[str]:
    if setting.file.suffix.lower() == ".ini":
        return re.compile(rf"^({re.escape(setting.key)}\s*=\s*)([^\r\n/]*?)(\s*)$", re.MULTILINE)
    return re.compile(rf'("{re.escape(setting.key)}"\s*:\s*)(-?\d+(?:\.\d+)?|true|false)')


def get_set(text: str, setting: Setting, value: str | None = None) -> tuple[str, str]:
    """(new text, old value). The key must be there exactly once, or nothing is touched."""
    if setting.key == PLUGIN_DLL:
        return _plugin(text, value)
    pattern = _pattern(setting)
    found = pattern.findall(text)
    if len(found) != 1:
        raise ValueError(f"{setting.file.name}: «{setting.key}» non trovata una volta sola")
    old = found[0][1].strip()
    if value is None:
        return text, old
    def put(m: re.Match[str]) -> str:
        return m.group(1) + value + (m.group(3) if m.re.groups == 3 else "")

    return pattern.sub(put, text), old


def _plugin(text: str, value: str | None) -> tuple[str, str]:
    """The plugin's " Enabled" in CustomPluginVariables.JSON; its block is added if missing."""
    block = re.search(rf'"{re.escape(PLUGIN_DLL)}"\s*:\s*\{{([^}}]*)\}}', text)
    if block:
        enabled = re.search(r'(" Enabled"\s*:\s*)(\d+)', block.group(1))
        if not enabled:
            raise ValueError(f"{PLUGINS.name}: «{PLUGIN_DLL}» senza « Enabled»")
        old = enabled.group(2)
        if value is None:
            return text, old
        start = block.start(1) + enabled.start(2)
        return text[:start] + value + text[block.start(1) + enabled.end(2):], old
    if value is None:
        return text, "0"
    opening = text.find("{")
    if opening < 0:
        raise ValueError(f"{PLUGINS.name} non è un file JSON")
    nl = "\r\n" if "\r\n" in text else "\n"
    entry = f'{nl}  "{PLUGIN_DLL}":{{{nl}    " Enabled":{value}{nl}  }}'
    rest = text[opening + 1:]
    entry += "," if rest.strip() != "}" else ""
    return text[:opening + 1] + entry + rest, "0"


def _read(path: Path) -> str:
    return path.read_bytes().decode("latin-1")  # byte for byte, whatever the game wrote


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("latin-1"))


def prepare(game: Path, data: Path, wanted: list[Setting], stamp: str) -> str:
    """Change the game's settings for the broadcast. Returns a line for the director."""
    record = pending(data)
    olds: dict[str, dict[str, str]] = record["files"] if record else {}
    changed, problems = [], []
    by_file: dict[Path, list[Setting]] = {}
    for setting in wanted:
        by_file.setdefault(setting.file, []).append(setting)
    for relative, group in by_file.items():
        path = game / relative
        if not path.is_file():
            problems.append(f"manca {relative}")
            continue
        text = original = _read(path)
        for setting in group:
            try:
                text, old = get_set(text, setting, setting.value)
            except ValueError as exc:
                problems.append(str(exc))
                continue
            # the first value seen is the one to go back to, even across two regia sessions
            olds.setdefault(str(path), {}).setdefault(setting.key, old)
            if old != setting.value:
                changed.append(setting.label)
        if text != original:
            shutil.copy2(path, path.with_name(f"{path.name}.bak-{stamp}"))
            _write(path, text)
    if olds:
        (data / RECORD).write_text(json.dumps({"files": olds}, indent=2), "utf-8")
    note = "rFactor 2 impostato per la diretta"
    note += f" ({', '.join(changed)})." if changed else ": era già a posto."
    if problems:
        note += " Non cambiato: " + "; ".join(problems) + "."
    return note


def pending(data: Path) -> dict | None:
    """What the regia changed and has not put back yet."""
    try:
        record = json.loads((data / RECORD).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    if "files" not in record and record.get("ini"):  # left by the first versions of the regia
        record = {"files": {record["ini"]: {"WindowedMode": str(record.get("WindowedMode", "0"))}}}
    return record if isinstance(record.get("files"), dict) else None


def put_back(data: Path) -> str:
    """Old values back, camera plugin off. Only with the game closed: it rewrites the files."""
    record = pending(data)
    problems = []
    for name, values in (record or {}).get("files", {}).items():
        path = Path(name)
        if not path.is_file():
            continue
        text = original = _read(path)
        for key, old in values.items():
            if key == PLUGIN_DLL:
                old = "0"  # the director wants the camera plugin off outside the broadcast
            try:
                text, _ = get_set(text, Setting(Path(path.name), key, old, key), old)
            except ValueError as exc:
                problems.append(str(exc))
        if text != original:
            _write(path, text)
    forget(data)
    if problems:
        return "Impostazioni di rFactor 2 rimesse in parte: " + "; ".join(problems) + "."
    return "rFactor 2 chiuso: impostazioni di prima rimesse e plugin della camera spento."


def forget(data: Path) -> None:
    (data / RECORD).unlink(missing_ok=True)


def game_folder(configured: str = "") -> Path:
    return Path(configured) if configured else STEAM


def game_running() -> bool:
    return running("rFactor2.exe")


def server_here() -> bool:
    return running("rFactor2 Dedicated.exe")


def launch() -> None:
    os.startfile(STEAM_APP)  # type: ignore[attr-defined]  # Windows only
