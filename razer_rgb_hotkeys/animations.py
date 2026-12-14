"""
Original Per-Key RGB Animation Engine for Razer BlackWidow V3 TKL.

Uses exact physical millimeter coordinates (from HID LampArray dump) and
real-time per-key press/release events to render 12 original animations
plus 9 color palettes and subtle on-keyboard HUD feedback when changing
settings via hotkeys.
"""

from __future__ import annotations

import colorsys
import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Set, Tuple

from .keymap import COLS, ROWS, KeyboardLayout, KeyInfo

RGB = Tuple[int, int, int]


def clamp01(v: float) -> float:
    if v <= 0.0:
        return 0.0
    if v >= 1.0:
        return 1.0
    return v


def hsv_rgb(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, clamp01(s), clamp01(v))
    return (int(r * 255), int(g * 255), int(b * 255))


def lerp_rgb(c1: RGB, c2: RGB, t: float) -> RGB:
    t = clamp01(t)
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def add_rgb(c1: RGB, c2: RGB) -> RGB:
    return (
        min(255, c1[0] + c2[0]),
        min(255, c1[1] + c2[1]),
        min(255, c1[2] + c2[2]),
    )


def scale_rgb(c: RGB, factor: float) -> RGB:
    f = clamp01(factor)
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


@dataclass(frozen=True)
class Palette:
    id: str
    name: str
    colors: Tuple[RGB, ...]

    def sample(self, t: float) -> RGB:
        if len(self.colors) == 1:
            return self.colors[0]
        x = (t % 1.0) * len(self.colors)
        i = int(x) % len(self.colors)
        j = (i + 1) % len(self.colors)
        frac = x - int(x)
        return lerp_rgb(self.colors[i], self.colors[j], frac)

    def gradient(self, t: float) -> RGB:
        t = clamp01(t)
        if len(self.colors) == 1:
            return self.colors[0]
        x = t * (len(self.colors) - 1)
        i = min(len(self.colors) - 2, int(x))
        return lerp_rgb(self.colors[i], self.colors[i + 1], x - i)


PALETTES: List[Palette] = [
    Palette("cyberpunk", "Neón Cyberpunk", ((0, 245, 255), (255, 0, 170), (140, 0, 255))),
    Palette("rainbow", "Arcoíris Vivo", ((255, 0, 40), (255, 160, 0), (40, 255, 60), (0, 210, 255), (140, 40, 255))),
    Palette("matrix", "Matrix Esmeralda", ((0, 255, 90), (0, 190, 60), (180, 255, 210))),
    Palette("fire", "Fuego Volcánico", ((255, 30, 0), (255, 120, 0), (255, 230, 80))),
    Palette("ocean", "Océano Abisal", ((0, 80, 255), (0, 220, 255), (120, 255, 230))),
    Palette("synthwave", "Synthwave 84", ((255, 30, 130), (255, 120, 30), (90, 20, 255), (0, 230, 255))),
    Palette("aurora", "Aurora Nórdica", ((0, 255, 160), (0, 190, 255), (160, 50, 255))),
    Palette("gold", "Oro Solar", ((255, 190, 20), (255, 100, 0), (255, 245, 180))),
    Palette("ice", "Hielo Puro", ((220, 245, 255), (80, 190, 255), (255, 255, 255))),
]


@dataclass
class RippleWave:
    x_mm: float
    y_mm: float
    born: float
    color: RGB


@dataclass
class CrosshairPulse:
    row: int
    col: int
    born: float
    color: RGB


@dataclass
class MatrixDrop:
    col: int
    y: float
    speed: float
    length: float
    hue_shift: float


@dataclass
class Meteor:
    x: float
    y: float
    vx: float
    vy: float
    color: RGB
    born: float
    life: float


@dataclass
class RadarBlip:
    row: int
    col: int
    x_mm: float
    y_mm: float
    born: float
    ping: float


@dataclass(frozen=True)
class AnimationMeta:
    id: str
    name: str
    description: str


ANIMATIONS: List[AnimationMeta] = [
    AnimationMeta("wave", "Ola Arcoíris", "Ola diagonal fluida de colores sobre la geometría real del teclado"),
    AnimationMeta("reactive", "Reactivo Puro (Solo Tecla)", "Todas las luces apagadas; solo se enciende la tecla exacta que pulsas"),
    AnimationMeta("ripple", "Onda Expansiva Reactiva", "Apagado en reposo; cada pulsación lanza una onda circular real en milímetros"),
    AnimationMeta("crosshair", "Láser en Cruz Reactivo", "Apagado en reposo; dispara un haz láser por toda la fila y columna de tu tecla"),
    AnimationMeta("matrix", "Lluvia Matrix", "Cascada digital vertical con cabezas brillantes y gotas extra al teclear"),
    AnimationMeta("fire", "Fuego Vivo", "Llamas orgánicas subiendo desde la barra espaciadora con chispas al teclear"),
    AnimationMeta("aurora", "Aurora Boreal", "Cortinas luminosas suaves de esmeralda, cian y violeta flotando en 2D"),
    AnimationMeta("vortex", "Vórtice Cósmico", "Espiral galáctica girando desde el centro del teclado"),
    AnimationMeta("meteors", "Lluvia de Meteoros", "Cielo nocturno con estrellas titilantes y meteoros cruzando en diagonal"),
    AnimationMeta("wpm_heat", "Velocímetro WPM", "Cambia de azul tranquilo a magma incandescente según tu velocidad escribiendo"),
    AnimationMeta("radar", "Radar / Sonar", "Haz giratorio de sonar que ilumina objetivos dejados por tus teclas"),
    AnimationMeta("breathing", "Respiración Galáctica", "Respiración orgánica multicolor con pulsos armónicos suaves"),
]


class AnimationEngine:
    def __init__(self, layout: KeyboardLayout):
        self.layout = layout
        self._lock = threading.Lock()

        # Configurable state
        self.anim_index: int = 0
        self.palette_index: int = 0
        self.brightness: float = 0.85
        self.speed: float = 1.0
        self.lights_off: bool = False

        # Reactive tracking
        self._held_keys: Set[Tuple[int, int]] = set()
        self._key_press_time: Dict[Tuple[int, int], float] = {}
        self._key_press_color: Dict[Tuple[int, int], RGB] = {}
        self._ripples: Deque[RippleWave] = deque(maxlen=14)
        self._crosshairs: Deque[CrosshairPulse] = deque(maxlen=10)
        self._radar_blips: Deque[RadarBlip] = deque(maxlen=16)
        self._keystroke_times: Deque[float] = deque(maxlen=120)
        self._wpm_smooth: float = 0.0

        # Procedural animation states
        self._matrix_drops: List[MatrixDrop] = [
            MatrixDrop(
                col=c,
                y=random.uniform(-8.0, 5.0),
                speed=random.uniform(4.5, 9.5),
                length=random.uniform(2.6, 5.2),
                hue_shift=random.uniform(0.0, 0.25),
            )
            for c in range(COLS)
        ]
        self._meteors: List[Meteor] = []
        self._star_phases: Dict[Tuple[int, int], Tuple[float, float]] = {
            (k.row, k.col): (random.uniform(0, math.tau), random.uniform(0.6, 2.2))
            for k in layout.keys
        }
        self._fire_heat: List[List[float]] = [[0.0] * COLS for _ in range(ROWS)]
        self._last_tick: float = time.monotonic()
        self._anim_time: float = 0.0
        self._press_counter: int = 0

        # On-keyboard HUD overlay (brief feedback when pressing hotkeys)
        self._hud_mode: Optional[str] = None  # "slot", "brightness", "speed", "palette", "off"
        self._hud_value: float = 0.0
        self._hud_until: float = 0.0

    @property
    def current_animation(self) -> AnimationMeta:
        return ANIMATIONS[self.anim_index]

    @property
    def current_palette(self) -> Palette:
        return PALETTES[self.palette_index]

    def set_animation_by_id(self, anim_id: str, show_hud: bool = False) -> bool:
        for i, a in enumerate(ANIMATIONS):
            if a.id == anim_id:
                with self._lock:
                    self.anim_index = i
                    self.lights_off = False
                    if show_hud:
                        self._trigger_hud_locked("slot", i, 0.45)
                return True
        return False

    def set_animation_index(self, idx: int, show_hud: bool = True) -> AnimationMeta:
        with self._lock:
            self.anim_index = idx % len(ANIMATIONS)
            self.lights_off = False
            if show_hud:
                self._trigger_hud_locked("slot", self.anim_index, 0.45)
            return ANIMATIONS[self.anim_index]

    def next_animation(self) -> AnimationMeta:
        return self.set_animation_index(self.anim_index + 1, show_hud=True)

    def prev_animation(self) -> AnimationMeta:
        return self.set_animation_index(self.anim_index - 1, show_hud=True)

    def next_palette(self) -> Palette:
        with self._lock:
            self.palette_index = (self.palette_index + 1) % len(PALETTES)
            self.lights_off = False
            self._trigger_hud_locked("palette", self.palette_index, 0.50)
            return PALETTES[self.palette_index]

    def set_palette_by_id(self, pal_id: str) -> None:
        for i, p in enumerate(PALETTES):
            if p.id == pal_id:
                with self._lock:
                    self.palette_index = i
                return

    def adjust_brightness(self, delta: float) -> float:
        with self._lock:
            self.brightness = round(max(0.10, min(1.0, self.brightness + delta)), 2)
            self.lights_off = False
            self._trigger_hud_locked("brightness", self.brightness, 0.50)
            return self.brightness

    def adjust_speed(self, delta: float) -> float:
        with self._lock:
            self.speed = round(max(0.25, min(3.0, self.speed + delta)), 2)
            self.lights_off = False
            self._trigger_hud_locked("speed", (self.speed - 0.25) / 2.75, 0.50)
            return self.speed

    def toggle_off(self) -> bool:
        with self._lock:
            self.lights_off = not self.lights_off
            if not self.lights_off:
                self._trigger_hud_locked("slot", self.anim_index, 0.35)
            return self.lights_off

    def _trigger_hud_locked(self, mode: str, value: float, duration: float) -> None:
        self._hud_mode = mode
        self._hud_value = value
        self._hud_until = time.monotonic() + duration

    def on_key_event(self, key: Optional[KeyInfo], pressed: bool) -> None:
        if key is None:
            return
        now = time.monotonic()
        rc = (key.row, key.col)
        with self._lock:
            if pressed:
                is_new = rc not in self._held_keys
                self._held_keys.add(rc)
                self._key_press_time[rc] = now
                if is_new:
                    self._press_counter += 1
                    pal = PALETTES[self.palette_index]
                    col_rgb = pal.sample((self._press_counter * 0.17) % 1.0)
                    self._key_press_color[rc] = col_rgb
                    self._keystroke_times.append(now)

                    # Spawn reactive phenomena
                    self._ripples.append(RippleWave(key.x_mm, key.y_mm, now, col_rgb))
                    self._crosshairs.append(CrosshairPulse(key.row, key.col, now, col_rgb))
                    self._radar_blips.append(RadarBlip(key.row, key.col, key.x_mm, key.y_mm, now, 1.0))

                    # Fan fire & trigger matrix drop in this column
                    self._fire_heat[key.row][key.col] = min(1.8, self._fire_heat[key.row][key.col] + 1.1)
                    if 0 <= key.col < len(self._matrix_drops):
                        drop = self._matrix_drops[key.col]
                        if drop.y > 2.5 or drop.y < -0.5:
                            drop.y = float(key.row)
            else:
                self._held_keys.discard(rc)
                # Refresh timestamp on release so fade starts cleanly from full brightness
                if rc in self._key_press_time:
                    self._key_press_time[rc] = now

    def render(self) -> List[List[RGB]]:
        now = time.monotonic()
        with self._lock:
            dt = min(0.1, max(0.001, now - self._last_tick))
            self._last_tick = now
            self._anim_time += dt * self.speed

            if self.lights_off:
                return [[(0, 0, 0)] * COLS for _ in range(ROWS)]

            anim_id = ANIMATIONS[self.anim_index].id
            pal = PALETTES[self.palette_index]
            t = self._anim_time
            bright = self.brightness

            matrix: List[List[RGB]] = [[(0, 0, 0)] * COLS for _ in range(ROWS)]

            if anim_id == "wave":
                self._render_wave(matrix, t, pal)
            elif anim_id == "reactive":
                self._render_reactive(matrix, now, pal)
            elif anim_id == "ripple":
                self._render_ripple(matrix, now, pal)
            elif anim_id == "crosshair":
                self._render_crosshair(matrix, now, pal)
            elif anim_id == "matrix":
                self._render_matrix_rain(matrix, dt * self.speed, now, pal)
            elif anim_id == "fire":
                self._render_fire(matrix, dt * self.speed, pal)
            elif anim_id == "aurora":
                self._render_aurora(matrix, t, pal)
            elif anim_id == "vortex":
                self._render_vortex(matrix, t, pal)
            elif anim_id == "meteors":
                self._render_meteors(matrix, dt * self.speed, now, pal)
            elif anim_id == "wpm_heat":
                self._render_wpm_heat(matrix, dt, now)
            elif anim_id == "radar":
                self._render_radar(matrix, t, now, pal)
            elif anim_id == "breathing":
                self._render_breathing(matrix, t, pal)

            # Apply global brightness
            if bright < 0.999:
                for r in range(ROWS):
                    row = matrix[r]
                    for c in range(COLS):
                        if row[c] != (0, 0, 0):
                            row[c] = scale_rgb(row[c], bright)

            # Apply subtle on-keyboard HUD feedback overlay if active
            if self._hud_mode and now < self._hud_until:
                self._apply_hud_overlay(matrix, now)
            elif self._hud_mode:
                self._hud_mode = None

            return matrix

    # --- Animations ---------------------------------------------------------

    def _render_wave(self, m: List[List[RGB]], t: float, pal: Palette) -> None:
        use_hsv = pal.id == "rainbow"
        for k in self.layout.keys:
            phase = k.nx * 0.85 + k.ny * 0.25 - t * 0.42
            m[k.row][k.col] = hsv_rgb(phase, 1.0, 1.0) if use_hsv else pal.sample(phase)

    def _render_reactive(self, m: List[List[RGB]], now: float, pal: Palette) -> None:
        fade_sec = max(0.25, 0.95 / max(0.3, self.speed))
        expired = []
        for rc, ts in self._key_press_time.items():
            if rc in self._held_keys:
                intensity = 1.0
            else:
                age = now - ts
                if age >= fade_sec:
                    expired.append(rc)
                    continue
                # Smooth exponential-like decay with hot core
                intensity = (1.0 - age / fade_sec) ** 1.85
            base = self._key_press_color.get(rc, pal.colors[0])
            # White-hot flash on fresh press, cooling into palette color
            hot = lerp_rgb(base, (255, 255, 255), max(0.0, (intensity - 0.72) / 0.28) * 0.65)
            m[rc[0]][rc[1]] = scale_rgb(hot, intensity)
        for rc in expired:
            self._key_press_time.pop(rc, None)
            self._key_press_color.pop(rc, None)

    def _render_ripple(self, m: List[List[RGB]], now: float, pal: Palette) -> None:
        wave_speed = 320.0 * self.speed  # mm per second
        ring_width = 34.0  # mm
        max_life = 1.4 / max(0.35, self.speed)

        while self._ripples and (now - self._ripples[0].born) > max_life:
            self._ripples.popleft()

        for k in self.layout.keys:
            acc: RGB = (0, 0, 0)
            for rip in self._ripples:
                age = now - rip.born
                radius = age * wave_speed
                dist = math.hypot(k.x_mm - rip.x_mm, k.y_mm - rip.y_mm)
                delta = abs(dist - radius)
                if delta < ring_width:
                    envelope = (1.0 - delta / ring_width) ** 1.6
                    fade = max(0.0, 1.0 - age / max_life)
                    acc = add_rgb(acc, scale_rgb(rip.color, envelope * fade))
            if (k.row, k.col) in self._held_keys:
                acc = add_rgb(acc, (220, 220, 255))
            m[k.row][k.col] = acc

    def _render_crosshair(self, m: List[List[RGB]], now: float, pal: Palette) -> None:
        beam_speed = 34.0 * self.speed  # grid cells per second
        max_life = 0.75 / max(0.35, self.speed)
        while self._crosshairs and (now - self._crosshairs[0].born) > max_life:
            self._crosshairs.popleft()

        for k in self.layout.keys:
            acc: RGB = (0, 0, 0)
            for ch in self._crosshairs:
                age = now - ch.born
                fade = max(0.0, 1.0 - age / max_life) ** 1.4
                reach = age * beam_speed
                if k.row == ch.row:
                    d = abs(k.col - ch.col)
                    if d <= reach + 1.5:
                        tail = max(0.0, 1.0 - abs(reach - d) / 4.5)
                        core = 1.0 if d == 0 else max(tail, fade * 0.45)
                        acc = add_rgb(acc, scale_rgb(ch.color, core * fade))
                elif k.col == ch.col:
                    d = abs(k.row - ch.row)
                    if d <= reach + 1.2:
                        tail = max(0.0, 1.0 - abs(reach - d) / 3.5)
                        acc = add_rgb(acc, scale_rgb(ch.color, max(tail, fade * 0.5) * fade))
            if (k.row, k.col) in self._held_keys:
                acc = (255, 255, 255)
            m[k.row][k.col] = acc

    def _render_matrix_rain(self, m: List[List[RGB]], dt: float, now: float, pal: Palette) -> None:
        use_green = pal.id in ("matrix", "rainbow")
        for drop in self._matrix_drops:
            drop.y += drop.speed * dt
            if drop.y - drop.length > ROWS + 1:
                drop.y = random.uniform(-6.0, -0.5)
                drop.speed = random.uniform(4.2, 9.5)
                drop.length = random.uniform(2.5, 5.2)

        for k in self.layout.keys:
            drop = self._matrix_drops[k.col]
            dist = drop.y - k.row
            if 0.0 <= dist <= drop.length:
                if dist < 0.75:
                    # Bright glowing head
                    base = (210, 255, 225) if use_green else (255, 255, 255)
                    m[k.row][k.col] = base
                else:
                    fade = (1.0 - dist / drop.length) ** 1.5
                    trail_col = (0, 255, 75) if use_green else pal.sample(k.nx + drop.hue_shift)
                    m[k.row][k.col] = scale_rgb(trail_col, fade)
            elif (k.row, k.col) in self._held_keys:
                m[k.row][k.col] = (230, 255, 235)

    def _render_fire(self, m: List[List[RGB]], dt: float, pal: Palette) -> None:
        # Bottom row (row 5) acts as glowing coals
        cool_rate = min(0.95, dt * 4.2)
        for c in range(COLS):
            self._fire_heat[ROWS - 1][c] = max(
                self._fire_heat[ROWS - 1][c] * (1.0 - dt * 2.0),
                random.uniform(0.75, 1.25),
            )
        # Propagate heat upward with turbulence
        for r in range(0, ROWS - 1):
            for c in range(COLS):
                below = self._fire_heat[r + 1][c]
                left = self._fire_heat[r + 1][max(0, c - 1)]
                right = self._fire_heat[r + 1][min(COLS - 1, c + 1)]
                target = (below * 0.56 + left * 0.22 + right * 0.22) - random.uniform(0.06, 0.26)
                self._fire_heat[r][c] = max(0.0, self._fire_heat[r][c] * (1.0 - cool_rate) + max(0.0, target) * cool_rate)

        use_classic_fire = pal.id in ("fire", "rainbow", "gold")
        for k in self.layout.keys:
            h = clamp01(self._fire_heat[k.row][k.col])
            if use_classic_fire:
                if h < 0.35:
                    col = lerp_rgb((0, 0, 0), (190, 18, 0), h / 0.35)
                elif h < 0.72:
                    col = lerp_rgb((190, 18, 0), (255, 125, 0), (h - 0.35) / 0.37)
                else:
                    col = lerp_rgb((255, 125, 0), (255, 245, 160), (h - 0.72) / 0.28)
            else:
                col = scale_rgb(pal.gradient(h), h)
            m[k.row][k.col] = col

    def _render_aurora(self, m: List[List[RGB]], t: float, pal: Palette) -> None:
        use_nordic = pal.id in ("aurora", "rainbow")
        for k in self.layout.keys:
            w1 = math.sin(k.nx * 4.5 + t * 0.9 + math.sin(k.ny * 3.0 - t * 0.5))
            w2 = math.cos(k.nx * 2.8 - t * 0.65 + k.ny * 2.4)
            v = 0.5 + 0.5 * math.sin((w1 + w2) * 1.45)
            curtain = 0.22 + 0.78 * (v ** 1.35)
            if use_nordic:
                # Emerald -> Cyan -> Deep Violet
                if v < 0.5:
                    col = lerp_rgb((15, 35, 120), (0, 240, 165), v * 2.0)
                else:
                    col = lerp_rgb((0, 240, 165), (175, 45, 255), (v - 0.5) * 2.0)
            else:
                col = pal.sample(v * 0.8 + t * 0.08)
            m[k.row][k.col] = scale_rgb(col, curtain)

    def _render_vortex(self, m: List[List[RGB]], t: float, pal: Palette) -> None:
        cx, cy = self.layout.center_x, self.layout.center_y
        max_r = math.hypot(self.layout.width_mm * 0.5, self.layout.height_mm * 0.5)
        use_hsv = pal.id == "rainbow"
        for k in self.layout.keys:
            dx = k.x_mm - cx
            dy = (k.y_mm - cy) * 1.55  # stretch Y slightly so vortex feels circular on TKL
            dist = math.hypot(dx, dy) / max(1.0, max_r)
            angle = math.atan2(dy, dx) / math.tau  # -0.5..0.5
            spiral = (angle + dist * 1.15 - t * 0.45) % 1.0
            pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(spiral * math.tau * 2.0))
            col = hsv_rgb(spiral, 1.0, pulse) if use_hsv else scale_rgb(pal.sample(spiral), pulse)
            m[k.row][k.col] = col

    def _render_meteors(self, m: List[List[RGB]], dt: float, now: float, pal: Palette) -> None:
        # Spawn occasional shooting stars
        if len(self._meteors) < 4 and random.random() < dt * 2.1:
            start_x = random.uniform(-0.1, 1.1)
            color = pal.sample(random.random())
            self._meteors.append(
                Meteor(
                    x=start_x,
                    y=-0.15,
                    vx=random.uniform(-0.45, 0.45),
                    vy=random.uniform(0.75, 1.25),
                    color=color,
                    born=now,
                    life=random.uniform(1.1, 1.8),
                )
            )

        alive: List[Meteor] = []
        for met in self._meteors:
            met.x += met.vx * dt
            met.y += met.vy * dt
            if now - met.born < met.life and -0.4 <= met.x <= 1.4 and met.y <= 1.5:
                alive.append(met)
        self._meteors = alive

        for k in self.layout.keys:
            phase, freq = self._star_phases[(k.row, k.col)]
            twinkle = max(0.0, math.sin(self._anim_time * freq + phase)) ** 6
            # Subtle velvet midnight starlight
            acc = scale_rgb((130, 175, 255), twinkle * 0.45)

            for met in self._meteors:
                # Distance to meteor head and short trailing vector
                dx = k.nx - met.x
                dy = k.ny - met.y
                # Project behind velocity vector for comet tail
                vlen = math.hypot(met.vx, met.vy) or 1.0
                ux, uy = met.vx / vlen, met.vy / vlen
                along = -(dx * ux + dy * uy)  # positive behind head
                perp = abs(-dx * uy + dy * ux)
                if -0.06 <= along <= 0.34 and perp < 0.13:
                    tail_f = (1.0 - max(0.0, along) / 0.34) ** 1.5
                    perp_f = 1.0 - perp / 0.13
                    c = lerp_rgb(met.color, (255, 255, 255), 0.7 if along < 0.05 else 0.0)
                    acc = add_rgb(acc, scale_rgb(c, tail_f * perp_f))

            if (k.row, k.col) in self._held_keys:
                acc = add_rgb(acc, (255, 255, 255))
            m[k.row][k.col] = acc

    def _render_wpm_heat(self, m: List[List[RGB]], dt: float, now: float) -> None:
        # Compute live WPM over rolling 4-second window (5 chars = 1 word)
        window = 4.0
        while self._keystroke_times and (now - self._keystroke_times[0]) > window:
            self._keystroke_times.popleft()
        instant_wpm = (len(self._keystroke_times) / 5.0) * (60.0 / window)
        self._wpm_smooth += (instant_wpm - self._wpm_smooth) * min(1.0, dt * 3.5)
        heat = clamp01(self._wpm_smooth / 100.0)  # 0..100+ WPM

        # Color ramp: deep indigo -> electric cyan -> emerald -> gold -> blazing crimson/magenta
        stops: Tuple[RGB, ...] = (
            (18, 25, 90),
            (0, 175, 255),
            (0, 240, 120),
            (255, 190, 0),
            (255, 30, 60),
        )
        idx_f = heat * (len(stops) - 1)
        i = min(len(stops) - 2, int(idx_f))
        ambient = lerp_rgb(stops[i], stops[i + 1], idx_f - i)

        for k in self.layout.keys:
            rc = (k.row, k.col)
            # Subtle breathing wave + heat level
            wave = 0.78 + 0.22 * math.sin(self._anim_time * (1.2 + heat * 4.0) + k.nx * 5.0)
            col = scale_rgb(ambient, wave * (0.35 + 0.65 * heat))

            # Recently pressed keys glow incandescent white-gold
            ts = self._key_press_time.get(rc)
            if rc in self._held_keys:
                col = (255, 255, 255)
            elif ts is not None:
                age = now - ts
                if age < 0.65:
                    f = (1.0 - age / 0.65) ** 1.6
                    col = lerp_rgb(col, (255, 245, 200), f)
            m[k.row][k.col] = col

    def _render_radar(self, m: List[List[RGB]], t: float, now: float, pal: Palette) -> None:
        cx, cy = self.layout.center_x, self.layout.center_y
        sweep_angle = (t * 1.9) % math.tau  # radians
        beam_col = (0, 255, 110) if pal.id in ("matrix", "rainbow") else pal.colors[0]
        blip_col = (255, 60, 80) if pal.id in ("matrix", "rainbow") else pal.colors[-1]

        while self._radar_blips and (now - self._radar_blips[0].born) > 6.0:
            self._radar_blips.popleft()

        blip_map: Dict[Tuple[int, int], float] = {}
        for b in self._radar_blips:
            ang = math.atan2((b.y_mm - cy) * 1.4, b.x_mm - cx) % math.tau
            diff = (sweep_angle - ang) % math.tau
            if diff < 0.35:
                b.ping = 1.0
            else:
                b.ping = max(0.0, b.ping - 0.035)
            age_f = max(0.0, 1.0 - (now - b.born) / 6.0)
            val = max(blip_map.get((b.row, b.col), 0.0), (0.25 + 0.75 * b.ping) * age_f)
            blip_map[(b.row, b.col)] = val

        for k in self.layout.keys:
            ang = math.atan2((k.y_mm - cy) * 1.4, k.x_mm - cx) % math.tau
            trail = (sweep_angle - ang) % math.tau
            if trail < 1.35:
                intensity = (1.0 - trail / 1.35) ** 2.2
                col = scale_rgb(beam_col, intensity)
            else:
                col = (0, 10, 5)
            bv = blip_map.get((k.row, k.col), 0.0)
            if bv > 0.01:
                col = add_rgb(col, scale_rgb(blip_col, bv))
            m[k.row][k.col] = col

    def _render_breathing(self, m: List[List[RGB]], t: float, pal: Palette) -> None:
        cycle = 0.5 - 0.5 * math.cos(t * 1.35)
        hue_pos = (t * 0.08) % 1.0
        for k in self.layout.keys:
            local = 0.5 - 0.5 * math.cos(t * 1.35 + k.nx * 0.9)
            v = 0.08 + 0.92 * (0.65 * cycle + 0.35 * local) ** 1.4
            col = pal.sample(hue_pos + k.nx * 0.15)
            m[k.row][k.col] = scale_rgb(col, v)

    # --- Subtle On-Keyboard HUD Feedback ------------------------------------

    def _apply_hud_overlay(self, m: List[List[RGB]], now: float) -> None:
        # Row 1 cols 2..13 are keys: 1, 2, 3, 4, 5, 6, 7, 8, 9, 0, ', ¡ (12 slots!)
        # Row 0 cols 3..14 are F1..F12
        if self._hud_mode == "slot":
            idx = int(self._hud_value) % 12
            target_col = 2 + idx
            # Dim row 1 slightly so the selected animation slot pops cleanly
            for c in range(2, 14):
                m[1][c] = scale_rgb(m[1][c], 0.25)
            m[1][target_col] = (255, 255, 255)
        elif self._hud_mode == "brightness":
            lit = max(1, int(round(self._hud_value * 10)))
            for i in range(10):
                m[1][2 + i] = (255, 255, 255) if i < lit else (20, 20, 20)
        elif self._hud_mode == "speed":
            lit = max(1, int(round(clamp01(self._hud_value) * 10)))
            for i in range(10):
                m[0][3 + i] = (0, 240, 255) if i < lit else (15, 20, 25)
        elif self._hud_mode == "palette":
            pal = PALETTES[int(self._hud_value) % len(PALETTES)]
            for i in range(12):
                m[0][3 + i] = pal.sample(i / 12.0)
