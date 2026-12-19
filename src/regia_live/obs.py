"""OBS on the director PC: the regia's three panels as OBS's custom browser docks, then OBS opened.

OBS keeps its custom browser docks in [BasicWindow] ExtraBrowserDocks of its user settings, a
one-line JSON array of {"title", "url", "uuid"}:
- OBS 31 and later: %APPDATA%\\obs-studio\\user.ini;
- OBS 30: %APPDATA%\\obs-studio\\global.ini.
(OBS source, frontend/widgets/OBSBasic_Browser.cpp and frontend/OBSApp.cpp, December 2026.)
OBS rewrites the whole file when it quits, so the docks are added only while OBS is closed. The
docks already there are kept; a copy .bak- of the file is made before it is changed. That a dock
added this way shows up docked and visible, not only in the Docks menu, is DA VERIFICARE.
"""

import json
import os
import re
import subprocess
import uuid
from pathlib import Path

from .plugin import running

OBS_EXE = "obs64.exe"
PLACES = (
    Path(r"C:\Program Files\obs-studio\bin\64bit") / OBS_EXE,
    Path(r"C:\Program Files (x86)\Steam\steamapps\common\OBS Studio\bin\64bit") / OBS_EXE,
)
V31 = 31 << 24  # LastVersion in global.ini is (major << 24) | (minor << 16) | patch
SECTION = "BasicWindow"
KEY = "ExtraBrowserDocks"


def docks(port: int) -> list[tuple[str, str]]:
    base = f"http://127.0.0.1:{port}/?p="
    return [(f"Regia · {name.capitalize()}", base + name) for name in ("comandi", "mark", "piloti")]


def find(configured: str = "") -> Path | None:
    for place in ((Path(configured),) if configured else PLACES):
        if place.is_file():
            return place
    return None


def obs_running() -> bool:
    return running(OBS_EXE)


def settings_file(folder: Path) -> Path:
    """user.ini from OBS 31 on, global.ini before."""
    user, glob = folder / "user.ini", folder / "global.ini"
    version = None
    if glob.is_file():
        found = re.search(r"^LastVersion=(\d+)", glob.read_text("utf-8-sig", "replace"), re.M)
        version = int(found.group(1)) if found else None
    if version is not None:
        return user if version >= V31 else glob
    return user if user.is_file() or not glob.is_file() else glob


def _unescape(value: str) -> str:
    # libobs config-file.c: only backslash, CR and LF are escaped
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r"}.get(m.group(1), m.group(1)), value)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def add_docks(path: Path, wanted: list[tuple[str, str]], stamp: str) -> str:
    """Put the regia's docks in OBS's settings (OBS closed). Returns a line for the director."""
    raw = path.read_bytes() if path.is_file() else b""
    bom = raw.startswith(b"\xef\xbb\xbf") or not raw
    text = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in text or not text else "\n"
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == f"[{SECTION}]"), None)
    end = len(lines)
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), end)
    at = None
    current: list = []
    if start is not None:
        for i in range(start + 1, end):
            if lines[i].startswith(f"{KEY}="):
                at = i
                try:
                    current = json.loads(_unescape(lines[i][len(KEY) + 1:]) or "[]")
                except ValueError:
                    return "Pannelli in OBS non aggiunti: non capisco i pannelli che ci sono già."
                if not isinstance(current, list):
                    return "Pannelli in OBS non aggiunti: non capisco i pannelli che ci sono già."
    changed = False
    for title, url in wanted:
        if any(isinstance(d, dict) and d.get("url") == url for d in current):
            continue  # already there, maybe under another name given by hand
        dock = next((d for d in current if isinstance(d, dict) and d.get("title") == title), None)
        if dock is None:
            current.append({"title": title, "url": url, "uuid": uuid.uuid4().hex})
            changed = True
        elif dock.get("url") != url:
            dock["url"] = url
            changed = True
    if not changed:
        return "Pannelli della regia già in OBS."
    line = f"{KEY}=" + _escape(json.dumps(current, ensure_ascii=False))
    if at is not None:
        lines[at] = line
    elif start is not None:
        lines.insert(start + 1, line)
    else:
        lines += ([""] if lines and lines[-1].strip() else []) + [f"[{SECTION}]", line]
    if raw:
        path.with_name(f"{path.name}.bak-{stamp}").write_bytes(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + (nl.join(lines) + nl).encode("utf-8"))
    return "Pannelli della regia aggiunti in OBS."


def config_folder() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "obs-studio"


def launch(exe: Path) -> None:
    # OBS finds its own files only when started from its folder
    subprocess.Popen([str(exe), "--disable-updater"], cwd=exe.parent)  # noqa: S603
