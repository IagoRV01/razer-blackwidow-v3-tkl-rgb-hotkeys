"""
Pure Win32 ctypes backend for:
  1. Global low-level keyboard hook (WH_KEYBOARD_LL) for real-time per-key RGB
     events AND global hotkey interception (Ctrl + LAlt + ... without breaking AltGr!).
  2. Minimal Windows System Tray icon (Shell_NotifyIconW) with right-click menu,
     tooltip status, optional non-intrusive toast notifications, and Startup toggle.
  3. Single-instance Win32 mutex.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

# 64-bit safe types
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
WPARAM = wt.WPARAM
LPARAM = wt.LPARAM
HWND = wt.HWND
HHOOK = wt.HHOOK
HMENU = wt.HMENU
HICON = wt.HICON
HINSTANCE = wt.HINSTANCE

# Constants
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIM_SETVERSION = 0x00000004
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001
NIIF_NOSOUND = 0x00000010

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_CHECKED = 0x00000008
MF_GRAYED = 0x00000001
MF_POPUP = 0x00000010
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020
TPM_LEFTALIGN = 0x0000

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_APPLICATION = 32512

# Virtual keys for hotkeys
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4   # Left Alt
VK_RMENU = 0xA5   # AltGr (Right Alt) - explicitly excluded from Ctrl+Alt hotkeys!
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_PRIOR = 0x21   # Page Up
VK_NEXT = 0x22    # Page Down
VK_F12 = 0x7B


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", HWND),
        ("message", wt.UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", wt.DWORD),
        ("pt", POINT),
    ]


WNDPROCTYPE = ctypes.WINFUNCTYPE(LRESULT, HWND, wt.UINT, WPARAM, LPARAM)
HOOKPROCTYPE = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROCTYPE),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HINSTANCE),
        ("hIcon", HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", HICON),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uTimeoutOrVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
    ]


# Function prototypes (64-bit safe)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROCTYPE, HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = HHOOK
user32.CallNextHookEx.argtypes = [HHOOK, ctypes.c_int, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [HHOOK]
user32.UnhookWindowsHookEx.restype = wt.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wt.SHORT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    HWND, HMENU, HINSTANCE, wt.LPVOID,
]
user32.CreateWindowExW.restype = HWND
user32.DefWindowProcW.argtypes = [HWND, wt.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.DestroyWindow.argtypes = [HWND]
user32.DestroyWindow.restype = wt.BOOL
user32.PostMessageW.argtypes = [HWND, wt.UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), HWND, wt.UINT, wt.UINT]
user32.GetMessageW.restype = wt.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.CreatePopupMenu.restype = HMENU
user32.AppendMenuW.argtypes = [HMENU, wt.UINT, ULONG_PTR, wt.LPCWSTR]
user32.AppendMenuW.restype = wt.BOOL
user32.DestroyMenu.argtypes = [HMENU]
user32.SetForegroundWindow.argtypes = [HWND]
user32.TrackPopupMenu.argtypes = [HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND, wt.LPVOID]
user32.TrackPopupMenu.restype = wt.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.LoadIconW.argtypes = [HINSTANCE, wt.LPCWSTR]
user32.LoadIconW.restype = HICON
user32.LoadImageW.argtypes = [HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.LoadImageW.restype = wt.HANDLE
user32.MessageBoxW.argtypes = [HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT]
user32.MessageBoxW.restype = ctypes.c_int
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wt.BOOL
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = HINSTANCE
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetLastError.restype = wt.DWORD


def acquire_single_instance_mutex(name: str = "Global\\RazerBWV3TKL_RGB_Hotkeys_Mutex") -> Optional[wt.HANDLE]:
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def generate_tray_icon(icon_path: Path) -> Optional[Path]:
    """Generate a crisp RGB rainbow keyboard tray icon (.ico) using Pillow if available."""
    try:
        from PIL import Image, ImageDraw
        import colorsys

        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        # Rounded dark chassis
        draw.rounded_rectangle((4, 14, 60, 50), radius=9, fill=(22, 24, 30, 255), outline=(120, 220, 255, 255), width=2)
        # 3 rows of colorful RGB keys
        for r in range(3):
            for c in range(6):
                hue = (c / 6.0 + r * 0.12) % 1.0
                cr, cg, cb = [int(v * 255) for v in colorsys.hsv_to_rgb(hue, 0.95, 1.0)]
                x0 = 10 + c * 7
                y0 = 20 + r * 8
                draw.rectangle((x0, y0, x0 + 5, y0 + 5), fill=(cr, cg, cb, 255))
        icon_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(icon_path), format="ICO", sizes=[(16, 16), (32, 32), (64, 64)])
        return icon_path
    except Exception:
        return None


def get_startup_vbs_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "RazerRGBHotkeys.vbs"


def is_autostart_enabled() -> bool:
    return get_startup_vbs_path().exists()


def toggle_autostart(launcher_vbs: Path) -> bool:
    target = get_startup_vbs_path()
    if target.exists():
        target.unlink(missing_ok=True)
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    # Create a tiny wrapper VBS in shell:startup pointing to the project launcher
    content = (
        'Set sh = CreateObject("WScript.Shell")\n'
        f'sh.Run """{launcher_vbs}""", 0, False\n'
    )
    target.write_text(content, encoding="utf-8")
    return True


class Win32KeyboardAndTray:
    """
    Runs the Win32 message loop hosting both WH_KEYBOARD_LL and the System Tray icon.
    """

    def __init__(
        self,
        on_key: Callable[[int, int, bool, bool], None],
        on_hotkey: Callable[[str], None],
        on_menu_cmd: Callable[[int], None],
        build_menu_items: Callable[[], List[Tuple[str, int, bool]]],
        icon_path: Path,
    ):
        self._on_key = on_key
        self._on_hotkey = on_hotkey
        self._on_menu_cmd = on_menu_cmd
        self._build_menu_items = build_menu_items
        self._icon_path = icon_path

        self._hwnd: Optional[HWND] = None
        self._hhook: Optional[HHOOK] = None
        self._hicon: Optional[HICON] = None
        self._nid: Optional[NOTIFYICONDATAW] = None
        self._wndproc_ref = WNDPROCTYPE(self._wndproc)
        self._hookproc_ref = HOOKPROCTYPE(self._hookproc)

        # Track consumed hotkeys so we also swallow their KEYUP cleanly
        self._consumed_vks: Set[int] = set()
        self._lock = threading.Lock()
        self._running = False

    def _is_ctrl_lalt_active(self) -> bool:
        """
        True when (LCtrl or RCtrl) AND Left Alt are held, and Right Alt (AltGr) is NOT held.
        This guarantees Spanish AltGr combinations (@, #, €, [, ], {, }, \\) NEVER trigger hotkeys!
        """
        ralt = bool(user32.GetAsyncKeyState(VK_RMENU) & 0x8000)
        if ralt:
            return False
        lalt = bool(user32.GetAsyncKeyState(VK_LMENU) & 0x8000)
        if not lalt:
            return False
        lctrl = bool(user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000)
        rctrl = bool(user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000)
        return lctrl or rctrl

    def _match_hotkey(self, vk: int) -> Optional[str]:
        if vk == VK_RIGHT:
            return "next_anim"
        if vk == VK_LEFT:
            return "prev_anim"
        if vk == VK_UP:
            return "bright_up"
        if vk == VK_DOWN:
            return "bright_down"
        if vk == VK_PRIOR:
            return "speed_up"
        if vk == VK_NEXT:
            return "speed_down"
        if vk == ord("C"):
            return "next_palette"
        if vk == ord("R"):
            return "goto_reactive"
        if vk == ord("W"):
            return "goto_wave"
        if vk == ord("0"):
            return "toggle_off"
        if ord("1") <= vk <= ord("9"):
            return f"slot_{vk - ord('1')}"
        if vk == VK_F12:
            return "quit"
        return None

    def _hookproc(self, nCode: int, wParam: WPARAM, lParam: LPARAM) -> LRESULT:
        if nCode >= 0:
            kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = int(kb.vkCode)
            scan = int(kb.scanCode)
            is_ext = bool(kb.flags & LLKHF_EXTENDED)
            is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
            is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)

            if is_down or is_up:
                # Notify animation engine for per-key reactive effects
                try:
                    self._on_key(vk, scan, is_ext, is_down)
                except Exception:
                    pass

                # Check Ctrl + LeftAlt global hotkeys
                if is_down and self._is_ctrl_lalt_active():
                    action = self._match_hotkey(vk)
                    if action is not None:
                        self._consumed_vks.add(vk)
                        try:
                            # Dispatch on worker thread so WH_KEYBOARD_LL never blocks
                            threading.Thread(target=self._on_hotkey, args=(action,), daemon=True).start()
                        except Exception:
                            pass
                        return 1  # Swallow hotkey so it doesn't type into focused app
                elif is_up and vk in self._consumed_vks:
                    self._consumed_vks.discard(vk)
                    return 1

        return user32.CallNextHookEx(self._hhook, nCode, wParam, lParam)

    def _wndproc(self, hwnd: HWND, msg: int, wParam: WPARAM, lParam: LPARAM) -> LRESULT:
        if msg == WM_TRAYICON:
            if lParam in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._show_context_menu()
                return 0
            if lParam == WM_LBUTTONDBLCLK:
                threading.Thread(target=self._on_hotkey, args=("next_anim",), daemon=True).start()
                return 0
        elif msg == WM_COMMAND:
            cmd_id = wParam & 0xFFFF
            threading.Thread(target=self._on_menu_cmd, args=(cmd_id,), daemon=True).start()
            return 0
        elif msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wParam, lParam)

    def _show_context_menu(self) -> None:
        if not self._hwnd:
            return
        menu = user32.CreatePopupMenu()
        items = self._build_menu_items()
        for label, cmd_id, checked in items:
            if label == "---":
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            elif cmd_id < 0:
                user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, 0, label)
            else:
                flags = MF_STRING | (MF_CHECKED if checked else 0)
                user32.AppendMenuW(menu, flags, cmd_id, label)
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self._hwnd)
        user32.TrackPopupMenu(menu, TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON, pt.x, pt.y, 0, self._hwnd, None)
        user32.PostMessageW(self._hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)

    def update_tray(self, tooltip: str, balloon_title: Optional[str] = None, balloon_text: Optional[str] = None) -> None:
        with self._lock:
            if not self._nid or not self._hwnd:
                return
            self._nid.uFlags = NIF_TIP
            self._nid.szTip = tooltip[:127]
            if balloon_title and balloon_text:
                self._nid.uFlags |= NIF_INFO
                self._nid.szInfoTitle = balloon_title[:63]
                self._nid.szInfo = balloon_text[:255]
                self._nid.dwInfoFlags = NIIF_INFO | NIIF_NOSOUND
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))

    def show_info_dialog(self, title: str, text: str) -> None:
        user32.MessageBoxW(None, text, title, 0x00000040)

    def stop(self) -> None:
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)

    def run_loop(self, initial_tooltip: str) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "RazerRGBHotkeysTrayClass"

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        self._hwnd = user32.CreateWindowExW(
            0, cls_name, "Razer RGB Hotkeys", 0,
            0, 0, 0, 0, None, None, hinst, None,
        )

        # Load icon
        icon_file = generate_tray_icon(self._icon_path)
        if icon_file and icon_file.exists():
            self._hicon = user32.LoadImageW(None, str(icon_file), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not self._hicon:
            self._hicon = user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wt.LPCWSTR))

        # Add system tray icon
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = initial_tooltip[:127]
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        self._nid = nid

        # Install global keyboard hook
        self._hhook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hookproc_ref, None, 0)
        if not self._hhook:
            err = ctypes.get_last_error()
            raise RuntimeError(f"SetWindowsHookExW(WH_KEYBOARD_LL) failed with Win32 error {err}")

        self._running = True
        msg = MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._running = False
            if self._hhook:
                user32.UnhookWindowsHookEx(self._hhook)
                self._hhook = None
            if self._nid:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                self._nid = None
            if self._hwnd:
                user32.DestroyWindow(self._hwnd)
                self._hwnd = None
