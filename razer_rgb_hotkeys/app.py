#!/usr/bin/env python3
"""
Razer BlackWidow V3 TKL — Hotkey-Driven RGB Background Daemon.

No bulky UI window: runs silently in the background with a minimal tray icon,
controlled entirely by global keyboard shortcuts (Ctrl + Alt Izq + ...).
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
from pathlib import Path
from typing import List, Tuple

from .animations import ANIMATIONS, PALETTES, AnimationEngine
from .keymap import load_layout
from .razer_hid import RazerBlackWidowV3TKL
from .win_hooks import (
    Win32KeyboardAndTray,
    acquire_single_instance_mutex,
    is_autostart_enabled,
    toggle_autostart,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
ICON_PATH = ROOT_DIR / "razer_rgb_hotkeys" / "tray_icon.ico"
LAUNCHER_VBS = ROOT_DIR / "Iniciar_Teclado_RGB.vbs"

CMD_ANIM_BASE = 1000
CMD_PALETTE_NEXT = 2001
CMD_TOGGLE_OFF = 2002
CMD_TOGGLE_NOTIFY = 2003
CMD_TOGGLE_AUTOSTART = 2004
CMD_SHOW_SHORTCUTS = 2005
CMD_QUIT = 2999

SHORTCUTS_HELP = (
    "ATAJOS GLOBALES (usa Ctrl + Alt Izquierdo — AltGr funciona normal):\n\n"
    "  Ctrl + Alt + → / ←        Siguiente / Anterior animación\n"
    "  Ctrl + Alt + ↑ / ↓        Subir / Bajar brillo\n"
    "  Ctrl + Alt + RePág/AvPág  Subir / Bajar velocidad\n"
    "  Ctrl + Alt + C            Cambiar paleta de colores\n"
    "  Ctrl + Alt + R            Modo Reactivo Puro (solo tecla pulsada)\n"
    "  Ctrl + Alt + W            Modo Ola Arcoíris\n"
    "  Ctrl + Alt + 1..9         Salto directo a animaciones 1–9\n"
    "  Ctrl + Alt + 0            Apagar / Encender luces\n"
    "  Ctrl + Alt + F12          Cerrar la aplicación\n\n"
    "Doble clic en el icono de la bandeja también cambia de animación."
)


class RGBHotkeyApp:
    def __init__(self, fps: float = 30.0, verbose: bool = False):
        self.fps = fps
        self.verbose = verbose
        self.layout = load_layout()
        self.engine = AnimationEngine(self.layout)
        self.kbd = RazerBlackWidowV3TKL()
        self.notifications_enabled: bool = True
        self._stop_event = threading.Event()
        self._render_thread: threading.Thread | None = None
        self._tray: Win32KeyboardAndTray | None = None
        self._load_config()

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(msg, flush=True)

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            self._save_config()
            return
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if "animation" in cfg:
                self.engine.set_animation_by_id(cfg["animation"], show_hud=False)
            if "palette" in cfg:
                self.engine.set_palette_by_id(cfg["palette"])
            if "brightness" in cfg:
                self.engine.brightness = max(0.10, min(1.0, float(cfg["brightness"])))
            if "speed" in cfg:
                self.engine.speed = max(0.25, min(3.0, float(cfg["speed"])))
            if "lights_off" in cfg:
                self.engine.lights_off = bool(cfg["lights_off"])
            if "notifications" in cfg:
                self.notifications_enabled = bool(cfg["notifications"])
        except Exception as e:
            self._log(f"[!] Config load warning: {e}")

    def _save_config(self) -> None:
        cfg = {
            "animation": self.engine.current_animation.id,
            "palette": self.engine.current_palette.id,
            "brightness": self.engine.brightness,
            "speed": self.engine.speed,
            "lights_off": self.engine.lights_off,
            "notifications": self.notifications_enabled,
        }
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _tooltip_text(self) -> str:
        if self.engine.lights_off:
            return "Razer RGB — Luces Apagadas (Ctrl+Alt+0 para encender)"
        a = self.engine.current_animation
        p = self.engine.current_palette
        b = int(round(self.engine.brightness * 100))
        return f"Razer RGB: {a.name} | {p.name} ({b}%)"

    def _notify(self, title: str, text: str) -> None:
        self._log(f"[RGB] {title}: {text}")
        if self._tray:
            if self.notifications_enabled:
                self._tray.update_tray(self._tooltip_text(), title, text)
            else:
                self._tray.update_tray(self._tooltip_text())

    def _on_key(self, vk: int, scan: int, is_ext: bool, pressed: bool) -> None:
        key = self.layout.key_from_event(vk, scan, is_ext)
        self.engine.on_key_event(key, pressed)

    def _on_hotkey(self, action: str) -> None:
        if action == "next_anim":
            a = self.engine.next_animation()
            self._notify(f"Animación {self.engine.anim_index + 1}/{len(ANIMATIONS)}", a.name)
        elif action == "prev_anim":
            a = self.engine.prev_animation()
            self._notify(f"Animación {self.engine.anim_index + 1}/{len(ANIMATIONS)}", a.name)
        elif action == "bright_up":
            b = self.engine.adjust_brightness(0.15)
            self._notify("Brillo", f"{int(round(b * 100))}%")
        elif action == "bright_down":
            b = self.engine.adjust_brightness(-0.15)
            self._notify("Brillo", f"{int(round(b * 100))}%")
        elif action == "speed_up":
            s = self.engine.adjust_speed(0.25)
            self._notify("Velocidad", f"{s:.2f}x")
        elif action == "speed_down":
            s = self.engine.adjust_speed(-0.25)
            self._notify("Velocidad", f"{s:.2f}x")
        elif action == "next_palette":
            p = self.engine.next_palette()
            self._notify("Paleta de Colores", p.name)
        elif action == "goto_reactive":
            self.engine.set_animation_by_id("reactive", show_hud=True)
            self._notify("Reactivo Puro", "Luces apagadas — solo se enciende la tecla pulsada")
        elif action == "goto_wave":
            self.engine.set_animation_by_id("wave", show_hud=True)
            self._notify("Ola Arcoíris", "Animación en ola activada")
        elif action == "toggle_off":
            is_off = self.engine.toggle_off()
            if is_off:
                self._notify("Luces Apagadas", "Pulsa Ctrl+Alt+0 para volver a encender")
            else:
                self._notify("Luces Encendidas", self.engine.current_animation.name)
        elif action.startswith("slot_"):
            idx = int(action.split("_")[1])
            if 0 <= idx < len(ANIMATIONS):
                a = self.engine.set_animation_index(idx, show_hud=True)
                self._notify(f"Animación {idx + 1}/{len(ANIMATIONS)}", a.name)
        elif action == "quit":
            self._log("[RGB] Closing via Ctrl+Alt+F12")
            self.shutdown()
            return
        self._save_config()

    def _build_menu_items(self) -> List[Tuple[str, int, bool]]:
        items: List[Tuple[str, int, bool]] = [
            (f"Razer BlackWidow V3 TKL ({'Apagado' if self.engine.lights_off else self.engine.current_animation.name})", -1, False),
            (f"Paleta: {self.engine.current_palette.name} | Brillo: {int(round(self.engine.brightness*100))}%", -1, False),
            ("---", 0, False),
        ]
        for i, anim in enumerate(ANIMATIONS):
            prefix = f"{i+1}. " if i < 9 else f"   "
            checked = (not self.engine.lights_off) and (self.engine.anim_index == i)
            items.append((f"{prefix}{anim.name}", CMD_ANIM_BASE + i, checked))
        items.extend([
            ("---", 0, False),
            ("Cambiar paleta de colores (Ctrl+Alt+C)", CMD_PALETTE_NEXT, False),
            ("Apagar luces (Ctrl+Alt+0)", CMD_TOGGLE_OFF, self.engine.lights_off),
            ("Notificaciones al cambiar atajo", CMD_TOGGLE_NOTIFY, self.notifications_enabled),
            ("Iniciar automáticamente con Windows", CMD_TOGGLE_AUTOSTART, is_autostart_enabled()),
            ("Ver atajos de teclado...", CMD_SHOW_SHORTCUTS, False),
            ("---", 0, False),
            ("Salir (Ctrl+Alt+F12)", CMD_QUIT, False),
        ])
        return items

    def _on_menu_cmd(self, cmd_id: int) -> None:
        if CMD_ANIM_BASE <= cmd_id < CMD_ANIM_BASE + len(ANIMATIONS):
            idx = cmd_id - CMD_ANIM_BASE
            a = self.engine.set_animation_index(idx, show_hud=True)
            self._notify(f"Animación {idx + 1}/{len(ANIMATIONS)}", a.name)
            self._save_config()
        elif cmd_id == CMD_PALETTE_NEXT:
            self._on_hotkey("next_palette")
        elif cmd_id == CMD_TOGGLE_OFF:
            self._on_hotkey("toggle_off")
        elif cmd_id == CMD_TOGGLE_NOTIFY:
            self.notifications_enabled = not self.notifications_enabled
            self._save_config()
        elif cmd_id == CMD_TOGGLE_AUTOSTART:
            enabled = toggle_autostart(LAUNCHER_VBS)
            self._notify("Inicio con Windows", "Activado" if enabled else "Desactivado")
        elif cmd_id == CMD_SHOW_SHORTCUTS:
            if self._tray:
                self._tray.show_info_dialog("Razer RGB — Atajos de Teclado", SHORTCUTS_HELP)
        elif cmd_id == CMD_QUIT:
            self.shutdown()

    def _render_loop(self) -> None:
        frame_period = 1.0 / self.fps
        if not self.kbd.connect():
            self._log("[!] Keyboard not connected yet; will auto-retry...")
        while not self._stop_event.is_set():
            t0 = time.perf_counter()
            frame = self.engine.render()
            ok = self.kbd.send_frame(frame)
            if not ok:
                # Keyboard disconnected/asleep: wait briefly before retrying
                self._stop_event.wait(0.75)
                continue
            elapsed = time.perf_counter() - t0
            sleep_for = frame_period - elapsed
            if sleep_for > 0:
                self._stop_event.wait(sleep_for)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._tray:
            self._tray.stop()

    def run(self) -> None:
        mutex = acquire_single_instance_mutex()
        if not mutex:
            self._log("[!] Already running! Exiting duplicate instance.")
            return

        self._render_thread = threading.Thread(target=self._render_loop, name="RGBRender", daemon=True)
        self._render_thread.start()

        self._tray = Win32KeyboardAndTray(
            on_key=self._on_key,
            on_hotkey=self._on_hotkey,
            on_menu_cmd=self._on_menu_cmd,
            build_menu_items=self._build_menu_items,
            icon_path=ICON_PATH,
        )

        # Allow Ctrl+C in console mode
        def _sigint(_signum, _frame):
            self.shutdown()

        try:
            signal.signal(signal.SIGINT, _sigint)
        except Exception:
            pass

        self._log("[+] Razer BlackWidow V3 TKL RGB Hotkeys daemon active!")
        self._log(f"    Active animation: {self.engine.current_animation.name} | Palette: {self.engine.current_palette.name}")
        self._log("    Shortcuts: Ctrl+Alt+Left/Right (change), Ctrl+Alt+R (reactive), Ctrl+Alt+W (wave), Ctrl+Alt+C (palette), Ctrl+Alt+Up/Down (brightness), Ctrl+Alt+0 (off), Ctrl+Alt+F12 (exit)")

        try:
            self._tray.run_loop(self._tooltip_text())
        finally:
            self._stop_event.set()
            if self._render_thread:
                self._render_thread.join(timeout=1.5)
            self.kbd.close()


def run_smoke_test() -> None:
    """Verify all 12 animations render cleanly and stream to the real hardware."""
    layout = load_layout()
    engine = AnimationEngine(layout)
    kbd = RazerBlackWidowV3TKL()
    if not kbd.connect():
        raise RuntimeError("Could not connect to Razer BlackWidow V3 TKL!")
    print(f"[+] Connected to Razer BlackWidow V3 TKL ({len(layout.keys)} Spanish ISO keys mapped)")

    # Simulate a keypress on 'A', 'Ñ', 'Space', 'Enter'
    sample_keys = [
        layout.key_from_event(0x41, 0x1E, False),  # A
        layout.key_from_event(0xC0, 0x27, False),  # Ñ
        layout.key_from_event(0x20, 0x39, False),  # Space
        layout.key_from_event(0x0D, 0x1C, False),  # Enter
        layout.key_from_event(0xE2, 0x56, False),  # < (ISO)
    ]
    assert all(k is not None for k in sample_keys), f"Unmapped Spanish ISO key in {sample_keys}"
    print("[+] Verified Spanish ISO ScanCode mapping: " + ", ".join(f"{k.label}@({k.row},{k.col})" for k in sample_keys if k))

    for i, anim in enumerate(ANIMATIONS):
        engine.set_animation_index(i, show_hud=False)
        if anim.id in ("reactive", "ripple", "crosshair", "wpm_heat", "radar"):
            for k in sample_keys:
                engine.on_key_event(k, True)
            for _ in range(3):
                frame = engine.render()
                assert kbd.send_frame(frame), f"Failed sending frame for {anim.id}"
            for k in sample_keys:
                engine.on_key_event(k, False)
            frame = engine.render()
            assert kbd.send_frame(frame)
        else:
            for _ in range(3):
                frame = engine.render()
                assert kbd.send_frame(frame), f"Failed sending frame for {anim.id}"
        print(f"    [OK] {i+1:2d}. {anim.name} ({anim.id})")

    # Leave keyboard on smooth Rainbow Wave at end of smoke test
    engine.set_animation_by_id("wave", show_hud=False)
    kbd.send_frame(engine.render(), force_all=True)
    kbd.close()
    print("[+] Smoke test passed 100%!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Razer BlackWidow V3 TKL Hotkey RGB Daemon")
    parser.add_argument("--verbose", "-v", action="store_true", help="Log hotkey/animation events to stdout")
    parser.add_argument("--anim", type=str, default=None, help="Start with a specific animation id")
    parser.add_argument("--fps", type=float, default=30.0, help="Target refresh rate (default 30 FPS)")
    parser.add_argument("--smoke-test", action="store_true", help="Run hardware & animation verification test and exit")
    args = parser.parse_args()

    if args.smoke_test:
        run_smoke_test()
        return

    app = RGBHotkeyApp(fps=args.fps, verbose=args.verbose)
    if args.anim:
        app.engine.set_animation_by_id(args.anim, show_hud=False)
        app._save_config()
    app.run()


if __name__ == "__main__":
    main()
