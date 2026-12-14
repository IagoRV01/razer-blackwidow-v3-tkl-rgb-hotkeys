"""
Keymap & physical geometry for Razer BlackWidow V3 Tenkeyless (Spanish ISO).
Combines the 6x18 Razer Extended Matrix with exact physical (x, y) millimeter
coordinates dumped from the keyboard's HID LampArray firmware descriptor, plus
Windows Set-1 Hardware Scan Code mappings for real-time per-key reactive effects.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROWS = 6
COLS = 18


@dataclass(frozen=True)
class KeyInfo:
    row: int
    col: int
    hid_usage: int
    label: str
    x_mm: float
    y_mm: float
    nx: float  # normalized 0..1 across keyboard width
    ny: float  # normalized 0..1 across keyboard height


# (scan_code, is_extended) -> HID Usage ID (Spanish ISO layout)
SCANCODE_TO_HID: Dict[Tuple[int, bool], int] = {
    # Row 0: Esc, F1..F12, PrtSc, ScrLk, Pause
    (0x01, False): 0x29,  # Esc
    (0x3B, False): 0x3A,  # F1
    (0x3C, False): 0x3B,  # F2
    (0x3D, False): 0x3C,  # F3
    (0x3E, False): 0x3D,  # F4
    (0x3F, False): 0x3E,  # F5
    (0x40, False): 0x3F,  # F6
    (0x41, False): 0x40,  # F7
    (0x42, False): 0x41,  # F8
    (0x43, False): 0x42,  # F9
    (0x44, False): 0x43,  # F10
    (0x57, False): 0x44,  # F11
    (0x58, False): 0x45,  # F12
    (0x37, True):  0x46,  # PrtSc
    (0x46, False): 0x47,  # ScrLk
    (0x45, False): 0x48,  # Pause
    (0x46, True):  0x48,  # Ctrl+Break / Pause

    # Row 1: º, 1..0, ', ¡, Backspace, Ins, Home, PgUp
    (0x29, False): 0x35,  # º
    (0x02, False): 0x1E,  # 1
    (0x03, False): 0x1F,  # 2
    (0x04, False): 0x20,  # 3
    (0x05, False): 0x21,  # 4
    (0x06, False): 0x22,  # 5
    (0x07, False): 0x23,  # 6
    (0x08, False): 0x24,  # 7
    (0x09, False): 0x25,  # 8
    (0x0A, False): 0x26,  # 9
    (0x0B, False): 0x27,  # 0
    (0x0C, False): 0x2D,  # '
    (0x0D, False): 0x2E,  # ¡
    (0x0E, False): 0x2A,  # Backspace
    (0x52, True):  0x49,  # Insert
    (0x47, True):  0x4A,  # Home
    (0x49, True):  0x4B,  # PgUp

    # Row 2: Tab, Q..P, `, +, Del, End, PgDn
    (0x0F, False): 0x2B,  # Tab
    (0x10, False): 0x14,  # Q
    (0x11, False): 0x1A,  # W
    (0x12, False): 0x08,  # E
    (0x13, False): 0x15,  # R
    (0x14, False): 0x17,  # T
    (0x15, False): 0x1C,  # Y
    (0x16, False): 0x18,  # U
    (0x17, False): 0x0C,  # I
    (0x18, False): 0x12,  # O
    (0x19, False): 0x13,  # P
    (0x1A, False): 0x2F,  # `
    (0x1B, False): 0x30,  # +
    (0x53, True):  0x4C,  # Delete
    (0x4F, True):  0x4D,  # End
    (0x51, True):  0x4E,  # PgDn

    # Row 3: CapsLock, A..L, Ñ, ´, Ç, Enter
    (0x3A, False): 0x39,  # CapsLock
    (0x1E, False): 0x04,  # A
    (0x1F, False): 0x16,  # S
    (0x20, False): 0x07,  # D
    (0x21, False): 0x09,  # F
    (0x22, False): 0x0A,  # G
    (0x23, False): 0x0B,  # H
    (0x24, False): 0x0D,  # J
    (0x25, False): 0x0E,  # K
    (0x26, False): 0x0F,  # L
    (0x27, False): 0x33,  # Ñ
    (0x28, False): 0x34,  # ´
    (0x2B, False): 0x32,  # Ç
    (0x1C, False): 0x28,  # Enter
    (0x1C, True):  0x28,  # Numpad Enter fallback

    # Row 4: LShift, <, Z..M, ,, ., -, RShift, Up
    (0x2A, False): 0xE1,  # LShift
    (0x56, False): 0x64,  # < (ISO extra key)
    (0x2C, False): 0x1D,  # Z
    (0x2D, False): 0x1B,  # X
    (0x2E, False): 0x06,  # C
    (0x2F, False): 0x19,  # V
    (0x30, False): 0x05,  # B
    (0x31, False): 0x11,  # N
    (0x32, False): 0x10,  # M
    (0x33, False): 0x36,  # ,
    (0x34, False): 0x37,  # .
    (0x35, False): 0x38,  # -
    (0x36, False): 0xE5,  # RShift
    (0x36, True):  0xE5,  # RShift (some drivers set ext flag)
    (0x48, True):  0x52,  # Up

    # Row 5: LCtrl, LWin, LAlt, Space, AltGr, Menu, RCtrl, Left, Down, Right
    (0x1D, False): 0xE0,  # LCtrl
    (0x5B, True):  0xE3,  # LWin
    (0x38, False): 0xE2,  # LAlt
    (0x39, False): 0x2C,  # Space
    (0x38, True):  0xE6,  # AltGr
    (0x5D, True):  0x65,  # Menu
    (0x1D, True):  0xE4,  # RCtrl
    (0x4B, True):  0x50,  # Left
    (0x50, True):  0x51,  # Down
    (0x4D, True):  0x4F,  # Right
}

# Virtual-key fallback for special keys (like Pause/PrtSc) whose scan codes vary
VK_FALLBACK_TO_HID: Dict[int, int] = {
    0x13: 0x48,  # VK_PAUSE
    0x2C: 0x46,  # VK_SNAPSHOT (PrtSc)
    0x5B: 0xE3,  # VK_LWIN
    0x5D: 0x65,  # VK_APPS
    0xA0: 0xE1,  # VK_LSHIFT
    0xA1: 0xE5,  # VK_RSHIFT
    0xA2: 0xE0,  # VK_LCONTROL
    0xA3: 0xE4,  # VK_RCONTROL
    0xA4: 0xE2,  # VK_LMENU
    0xA5: 0xE6,  # VK_RMENU
}


class KeyboardLayout:
    def __init__(self, keys: List[KeyInfo]):
        self.keys: List[KeyInfo] = keys
        self.by_rc: Dict[Tuple[int, int], KeyInfo] = {(k.row, k.col): k for k in keys}
        self.by_hid: Dict[int, KeyInfo] = {k.hid_usage: k for k in keys}

        xs = [k.x_mm for k in keys]
        ys = [k.y_mm for k in keys]
        self.min_x = min(xs)
        self.max_x = max(xs)
        self.min_y = min(ys)
        self.max_y = max(ys)
        self.width_mm = max(1.0, self.max_x - self.min_x)
        self.height_mm = max(1.0, self.max_y - self.min_y)
        self.center_x = (self.min_x + self.max_x) * 0.5
        self.center_y = (self.min_y + self.max_y) * 0.5

    def key_from_event(self, vk_code: int, scan_code: int, is_extended: bool) -> Optional[KeyInfo]:
        hid_id = SCANCODE_TO_HID.get((scan_code, is_extended))
        if hid_id is None and is_extended:
            hid_id = SCANCODE_TO_HID.get((scan_code, False))
        if hid_id is None:
            hid_id = VK_FALLBACK_TO_HID.get(vk_code)
        if hid_id is None:
            return None
        return self.by_hid.get(hid_id)


def load_layout() -> KeyboardLayout:
    dump_path = Path(__file__).resolve().parent.parent / "keyboard_dump" / "matrix_map.json"
    if dump_path.exists():
        data = json.loads(dump_path.read_text(encoding="utf-8"))
        raw_keys = data["keys"]
    else:
        raise FileNotFoundError(
            f"Missing {dump_path}. Run dump_keyboard.py first to extract keyboard geometry."
        )

    xs = [k["x_mm"] for k in raw_keys if k["x_mm"] is not None]
    ys = [k["y_mm"] for k in raw_keys if k["y_mm"] is not None]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)

    keys: List[KeyInfo] = []
    for k in raw_keys:
        x = float(k["x_mm"]) if k["x_mm"] is not None else (k["col"] / 17.0) * span_x + min_x
        y = float(k["y_mm"]) if k["y_mm"] is not None else (k["row"] / 5.0) * span_y + min_y
        keys.append(
            KeyInfo(
                row=int(k["row"]),
                col=int(k["col"]),
                hid_usage=int(k["hid_usage_int"]),
                label=str(k["key_label_es"]),
                x_mm=x,
                y_mm=y,
                nx=(x - min_x) / span_x,
                ny=(y - min_y) / span_y,
            )
        )
    return KeyboardLayout(keys)
