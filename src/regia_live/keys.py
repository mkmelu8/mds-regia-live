"""Ctrl+A for the rF2autocam plugin (2015): it switches its automatic camera on and off.

The plugin reads the keyboard with GetAsyncKeyState, so a key sent with SendInput reaches it
whichever window is in front. Whether it also needs the game in front is DA VERIFICARE.
The plugin tells nobody whether it is on: the program keeps its own count.
"""

import ctypes
import sys
import time

VK_CONTROL, VK_A = 0x11, 0x41
KEYUP = 0x0002


def press_ctrl_a() -> None:
    if sys.platform != "win32":
        raise OSError("Solo su Windows")
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    for key, flags in ((VK_CONTROL, 0), (VK_A, 0)):
        user32.keybd_event(key, 0, flags, 0)
        time.sleep(0.03)
    time.sleep(0.3)  # held long enough for a plugin that looks a few times a second
    for key in (VK_A, VK_CONTROL):
        user32.keybd_event(key, 0, KEYUP, 0)
        time.sleep(0.03)
