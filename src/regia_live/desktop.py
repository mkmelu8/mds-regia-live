"""The regia's panels floating over the game, and the game's window between them.

Each panel is an Edge window in app mode (no tabs, no address bar) on its own profile folder, so
the director's own Edge is never touched. The program finds the panels by their title, keeps
them always on top, and remembers where the director moved or resized them (layout.json).
The game's window is placed in the space the panels leave free, the largest 16:9 that fits.

Closing the controls panel, or "Chiudi la regia" in it, closes the regia.
"""

import ctypes
import ctypes.wintypes as wt
import json
import logging
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TITLES = {
    "mark": "Regia · Mark",
    "piloti": "Regia · Piloti",
    "comandi": "Regia · Comandi",
    "gioco": "Gioco simulato",
}
ON_TOP = ("mark", "piloti", "comandi")
EDGE = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)
GAME_IMAGE = "rFactor2.exe"
Rect = tuple[int, int, int, int]  # left, top, width, height


# Layout: pure arithmetic, tested without Windows

def default_layout(area: Rect) -> dict[str, Rect]:
    """Marks on the left, drivers on the right, the controls in a band across the bottom."""
    x, y, w, h = area
    side_l, side_r = max(260, w * 17 // 100), max(280, w * 18 // 100)
    band = max(230, h * 27 // 100)
    top_h = h - band
    return {
        "mark": (x, y, side_l, top_h),
        "piloti": (x + w - side_r, y, side_r, top_h),
        "comandi": (x, y + top_h, w, band),
    }


def game_rect(layout: dict[str, Rect], area: Rect) -> Rect:
    """The largest 16:9 between the two columns and above the band."""
    x, y, w, h = area
    left = layout["mark"][0] + layout["mark"][2]
    right = layout["piloti"][0]
    bottom = layout["comandi"][1]
    if right - left < 320 or bottom - y < 180:  # the panels were moved away: use the whole area
        left, right, bottom = x, x + w, y + h
    free_w, free_h = right - left, bottom - y
    width = min(free_w, free_h * 16 // 9)
    height = width * 9 // 16
    return (left + (free_w - width) // 2, y + (free_h - height) // 2, width, height)


def load_layout(path: Path, area: Rect) -> dict[str, Rect]:
    layout = default_layout(area)
    try:
        stored = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return layout
    for name in layout:
        rect = stored.get(name) if isinstance(stored, dict) else None
        if isinstance(rect, list) and len(rect) == 4 and all(isinstance(v, int) for v in rect):
            if rect[2] >= 160 and rect[3] >= 120:
                layout[name] = tuple(rect)  # type: ignore[assignment]
    return layout


# Windows

def _user32():
    user = ctypes.windll.user32  # type: ignore[attr-defined]
    user.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wt.UINT]
    user.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user.MessageBoxW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT]
    return user


HWND_TOPMOST = wt.HWND(-1)
SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x0010, 0x0002, 0x0001, 0x0040
WM_CLOSE, SW_RESTORE = 0x0010, 9
MB_YESNO, MB_OK, MB_ICONQUESTION, MB_ICONINFO, MB_TOPMOST, IDYES = 4, 0, 0x20, 0x40, 0x40000, 6


def work_area() -> Rect:
    rect = wt.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # type: ignore[attr-defined]
    return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


def _process_name(pid: int) -> str:
    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel.OpenProcess.restype = wt.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buffer, size = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value.rsplit("\\", 1)[-1].lower()
        return ""
    finally:
        kernel.CloseHandle(handle)


def top_windows() -> list[tuple[int, str, str, Rect]]:
    """(handle, process, title, rect) of the visible top-level windows."""
    user = _user32()
    found: list[tuple[int, str, str, Rect]] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def visit(hwnd, _):
        if not user.IsWindowVisible(hwnd) or user.GetWindow(hwnd, 4):  # 4: GW_OWNER
            return True
        length = user.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user.GetWindowTextW(hwnd, buffer, length + 1)
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = wt.RECT()
        user.GetWindowRect(hwnd, ctypes.byref(rect))
        size = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        found.append((int(hwnd), _process_name(pid.value), buffer.value, size))
        return True

    user.EnumWindows(visit, 0)
    return found


def place(hwnd: int, rect: Rect, on_top: bool) -> None:
    user = _user32()
    user.ShowWindow(hwnd, SW_RESTORE)
    after = HWND_TOPMOST if on_top else wt.HWND(0)
    flags = SWP_NOACTIVATE | SWP_SHOWWINDOW | (0 if on_top else 0x0004)  # 0x0004: keep the z-order
    user.SetWindowPos(hwnd, after, *rect, flags)


def keep_on_top(hwnd: int) -> None:
    _user32().SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE)


def close_window(hwnd: int) -> None:
    _user32().PostMessageW(hwnd, WM_CLOSE, 0, 0)


def ask(text: str, title: str = "Regia live") -> bool:
    answer = _user32().MessageBoxW(None, text, title, MB_YESNO | MB_ICONQUESTION | MB_TOPMOST)
    return answer == IDYES


def tell(text: str, title: str = "Regia live") -> None:
    _user32().MessageBoxW(None, text, title, MB_OK | MB_ICONINFO | MB_TOPMOST)


def edge() -> Path | None:
    return next((p for p in EDGE if p.is_file()), None)


class Desktop:
    """Runs in its own thread next to the web server."""

    def __init__(
        self,
        url: str,
        data: Path,
        panels: tuple[str, ...],
        on_quit: Callable[[], None],
        place_game: bool,
    ):
        self._url, self._data, self._panels = url, data, panels
        self._on_quit, self._place_game = on_quit, place_game
        self._layout_path = data / "layout.json"
        self._profile = data / "edge-pannelli"
        self._area = work_area()
        self.layout = load_layout(self._layout_path, self._area)
        self._handles: dict[str, int] = {}
        self._seen_controls = False
        self._game_placed = False
        self._requests: list[str] = []
        self._lock = threading.Lock()
        self.note = ""
        self.closing = False

    # Requests from the page (any thread)

    def request(self, what: str) -> None:
        with self._lock:
            self._requests.append(what)

    def state(self) -> dict[str, Any]:
        return {"note": self.note}

    # The loop

    def run(self) -> None:
        browser = edge()
        if not browser:
            tell("Non trovo Microsoft Edge: serve per i pannelli della regia.")
            self._on_quit()
            return
        self._browser = browser
        for name in self._panels:
            self._open(name)
        tick = 0
        while not self.closing:
            time.sleep(0.5)
            tick += 1
            try:
                self._step(tick)
            except Exception:  # never let a window hiccup stop the regia
                log.exception("desktop step failed")

    def _open(self, name: str) -> None:
        x, y, w, h = self._target(name)
        subprocess.Popen(
            [
                str(self._browser),
                f"--app={self._url}?p={name}",
                f"--user-data-dir={self._profile}",
                f"--window-position={x},{y}",
                f"--window-size={w},{h}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def _find(self) -> tuple[dict[str, tuple[int, Rect]], tuple[int, Rect] | None]:
        panels, game = {}, None
        for hwnd, process, title, rect in top_windows():
            if process == "msedge.exe":
                for name in self._panels:
                    if title.startswith(TITLES[name]):
                        panels[name] = (hwnd, rect)
            elif process == GAME_IMAGE.lower() and rect[2] >= 400 and rect[3] >= 300:
                game = game or (hwnd, rect)
        return panels, game

    def _step(self, tick: int) -> None:
        with self._lock:
            requests, self._requests = self._requests, []
        panels, game = self._find()
        if "quit" in requests:
            self.quit(panels)
            return
        if "layout" in requests:
            self.layout = default_layout(self._area)
            self._save()
            self._game_placed = False
            for name, (hwnd, _) in panels.items():
                place(hwnd, self._target(name), name in ON_TOP)
        if "reopen" in requests:
            for name in self._panels:
                if name not in panels:
                    self._open(name)
        for name, (hwnd, rect) in panels.items():
            if hwnd != self._handles.get(name):
                self._handles[name] = hwnd
                # exactly where it belongs, whatever size Edge made of it
                place(hwnd, self._target(name), name in ON_TOP)
            elif name in ON_TOP:
                if tick % 4 == 0:
                    keep_on_top(hwnd)  # the game, or a fresh window, may have gone above
                if rect != self.layout[name] and rect[2] >= 160 and rect[3] >= 120:
                    self.layout[name] = rect
                    self._save()
        if "comandi" in panels:
            self._seen_controls = True
        elif self._seen_controls:
            self.quit(panels)  # the director closed the controls panel
            return
        if self._place_game and game and not self._game_placed:
            place(game[0], game_rect(self.layout, self._area), False)
            self._game_placed = True
            self.note = "Gioco sistemato tra i pannelli."

    def _target(self, name: str) -> Rect:
        return game_rect(self.layout, self._area) if name == "gioco" else self.layout[name]

    def _save(self) -> None:
        self._layout_path.write_text(json.dumps(self.layout), "utf-8")

    def quit(self, panels: dict[str, tuple[int, Rect]]) -> None:
        self.closing = True
        for hwnd, _ in panels.values():
            close_window(hwnd)
        self._on_quit()
