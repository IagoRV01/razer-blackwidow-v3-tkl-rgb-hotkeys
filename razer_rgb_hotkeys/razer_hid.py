"""
Direct USB HID driver for Razer BlackWidow V3 Tenkeyless (VID 0x1532, PID 0x0A24).
Talks directly to interface MI_02 via 90-byte Razer Extended Matrix feature reports:
  - No Razer Synapse or OpenRGB required
  - Dirty-row optimization (only sends rows that changed -> low latency & near-0% CPU)
  - Automatic custom-frame keepalive & USB reconnect recovery
"""

from __future__ import annotations

import threading
import time
from typing import List, Optional, Tuple

import hid

from .keymap import COLS, ROWS

VID = 0x1532
PID = 0x0A24
TXN_ID = 0x1F


class RazerBlackWidowV3TKL:
    def __init__(self, vid: int = VID, pid: int = PID):
        self.vid = vid
        self.pid = pid
        self._dev: Optional[hid.device] = None
        self._lock = threading.Lock()
        self._last_rows: List[Optional[bytes]] = [None] * ROWS
        self._last_mode_refresh: float = 0.0
        self._last_full_refresh: float = 0.0
        self._connected: bool = False

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        with self._lock:
            return self._connect_locked()

    def _connect_locked(self) -> bool:
        self._close_locked()
        path = None
        for d in hid.enumerate(self.vid, self.pid):
            if d["interface_number"] == 2:
                path = d["path"]
                break
        if path is None:
            self._connected = False
            return False
        try:
            dev = hid.device()
            dev.open_path(path)
            self._dev = dev
            self._connected = True
            self._last_rows = [None] * ROWS
            self._enable_custom_frame_locked()
            return True
        except Exception:
            self._close_locked()
            return False

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            except Exception:
                pass
            self._dev = None
        self._connected = False

    def _build_packet(self, cmd_class: int, cmd_id: int, args: bytes) -> bytes:
        pkt = bytearray(90)
        pkt[0] = 0x00  # status: new command
        pkt[1] = TXN_ID
        pkt[5] = len(args)
        pkt[6] = cmd_class
        pkt[7] = cmd_id
        pkt[8 : 8 + len(args)] = args
        crc = 0
        for b in pkt[2:88]:
            crc ^= b
        pkt[88] = crc
        return bytes([0x00]) + bytes(pkt)

    def _send_cmd_locked(self, cmd_class: int, cmd_id: int, args: bytes, wait_resp: bool = False) -> Optional[bytes]:
        if self._dev is None:
            return None
        pkt = self._build_packet(cmd_class, cmd_id, args)
        self._dev.send_feature_report(pkt)
        if wait_resp:
            time.sleep(0.004)
            resp = bytes(self._dev.get_feature_report(0x00, 91))
            return resp[1:] if len(resp) == 91 else resp
        time.sleep(0.0014)
        return None

    def _enable_custom_frame_locked(self) -> None:
        # Ensure max hardware brightness so software scaling is smooth and full-range
        self._send_cmd_locked(0x0F, 0x04, bytes([0x00, 0x05, 0xFF]), wait_resp=False)
        # Extended Matrix Effect -> Custom Frame (0x08), NOSTORE
        self._send_cmd_locked(0x0F, 0x02, bytes([0x00, 0x00, 0x08, 0x00, 0x00, 0x00]), wait_resp=True)
        self._last_mode_refresh = time.monotonic()

    def send_frame(self, matrix: List[List[Tuple[int, int, int]]], force_all: bool = False) -> bool:
        """
        Send a 6x18 RGB matrix (values 0..255) to the keyboard.
        Only transmits rows whose bytes changed since the previous frame,
        with a periodic refresh to prevent drift after sleep/wake.
        """
        with self._lock:
            if not self._connected and not self._connect_locked():
                return False

            now = time.monotonic()
            try:
                if now - self._last_mode_refresh > 12.0:
                    self._enable_custom_frame_locked()
                    force_all = True

                if now - self._last_full_refresh > 3.0:
                    force_all = True

                sent_any = False
                for row in range(ROWS):
                    buf = bytearray(COLS * 3)
                    row_data = matrix[row]
                    idx = 0
                    for col in range(COLS):
                        r, g, b = row_data[col]
                        buf[idx] = r
                        buf[idx + 1] = g
                        buf[idx + 2] = b
                        idx += 3
                    row_bytes = bytes(buf)
                    if force_all or self._last_rows[row] != row_bytes:
                        args = bytes([0x00, 0x00, row, 0, COLS - 1]) + row_bytes
                        self._send_cmd_locked(0x0F, 0x03, args, wait_resp=False)
                        self._last_rows[row] = row_bytes
                        sent_any = True

                if force_all:
                    self._last_full_refresh = now
                return True
            except Exception:
                self._close_locked()
                return False

    def clear_all(self) -> None:
        black = [[(0, 0, 0)] * COLS for _ in range(ROWS)]
        self.send_frame(black, force_all=True)

    def restore_hardware_wave(self) -> None:
        """Optionally restore native firmware wave mode on exit."""
        with self._lock:
            if not self._connected:
                return
            try:
                self._send_cmd_locked(0x0F, 0x02, bytes([0x01, 0x05, 0x04, 0x02, 0x28, 0x00]), wait_resp=False)
            except Exception:
                pass
