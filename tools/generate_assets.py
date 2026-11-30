#!/usr/bin/env python3
"""
Procedural Pixel-Art Sprite Sheet, UI Icon, and WAV Audio Asset Generator
for Kingdom Wars. Uses only the Python standard library (zlib, struct, wave, math)
to produce crisp medieval fantasy assets on disk in assets/.
"""

import json
import math
import os
import random
import struct
import wave
import zlib

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPRITES_DIR = os.path.join(BASE_DIR, "assets", "sprites")
UI_DIR = os.path.join(BASE_DIR, "assets", "ui")
AUDIO_DIR = os.path.join(BASE_DIR, "assets", "audio")
SAVES_DIR = os.path.join(BASE_DIR, "saves")

DIRECTIONS = ["S", "SW", "W", "NW", "N", "NE", "E", "SE"]
ANIMATIONS = {
    "idle": 4,
    "walk": 6,
    "gather": 4,
    "build": 4,
    "attack": 5,
    "damage": 3,
    "death": 5,
    "sleep": 4,
}


class PixelCanvas:
    """Fast RGBA pixel buffer with crisp pixel-art primitives and PNG export."""

    def __init__(self, width: int, height: int):
        self.w = width
        self.h = height
        self.buf = bytearray(width * height * 4)

    def set_px(self, x: int, y: int, color: tuple[int, int, int, int]) -> None:
        ix = int(round(x))
        iy = int(round(y))
        if 0 <= ix < self.w and 0 <= iy < self.h:
            a = color[3]
            if a == 0:
                return
            idx = (iy * self.w + ix) * 4
            if a == 255:
                self.buf[idx] = color[0]
                self.buf[idx + 1] = color[1]
                self.buf[idx + 2] = color[2]
                self.buf[idx + 3] = 255
            else:
                inv = 255 - a
                da = self.buf[idx + 3]
                if da == 0:
                    self.buf[idx] = color[0]
                    self.buf[idx + 1] = color[1]
                    self.buf[idx + 2] = color[2]
                    self.buf[idx + 3] = a
                else:
                    self.buf[idx] = (color[0] * a + self.buf[idx] * inv) // 255
                    self.buf[idx + 1] = (color[1] * a + self.buf[idx + 1] * inv) // 255
                    self.buf[idx + 2] = (color[2] * a + self.buf[idx + 2] * inv) // 255
                    self.buf[idx + 3] = min(255, da + a)

    def get_px(self, x: int, y: int) -> tuple[int, int, int, int]:
        if 0 <= x < self.w and 0 <= y < self.h:
            idx = (y * self.w + x) * 4
            return (self.buf[idx], self.buf[idx + 1], self.buf[idx + 2], self.buf[idx + 3])
        return (0, 0, 0, 0)

    def rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int, int]) -> None:
        for py in range(int(y), int(y + h)):
            for px in range(int(x), int(x + w)):
                self.set_px(px, py, color)

    def circle(self, cx: float, cy: float, r: float, color: tuple[int, int, int, int]) -> None:
        ir = int(math.ceil(r))
        r2 = r * r
        for dy in range(-ir, ir + 1):
            for dx in range(-ir, ir + 1):
                if dx * dx + dy * dy <= r2:
                    self.set_px(int(round(cx + dx)), int(round(cy + dy)), color)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: tuple[int, int, int, int]) -> None:
        irx = int(math.ceil(rx))
        iry = int(math.ceil(ry))
        for dy in range(-iry, iry + 1):
            for dx in range(-irx, irx + 1):
                if (dx * dx) / max(0.1, rx * rx) + (dy * dy) / max(0.1, ry * ry) <= 1.0:
                    self.set_px(int(round(cx + dx)), int(round(cy + dy)), color)

    def line(self, x0: float, y0: float, x1: float, y1: float, color: tuple[int, int, int, int], thickness: int = 1) -> None:
        dx = x1 - x0
        dy = y1 - y0
        steps = max(1, int(max(abs(dx), abs(dy)) * 1.5))
        for i in range(steps + 1):
            t = i / steps
            px = x0 + dx * t
            py = y0 + dy * t
            if thickness <= 1:
                self.set_px(int(round(px)), int(round(py)), color)
            else:
                self.circle(px, py, thickness * 0.5, color)

    def polygon(self, pts: list[tuple[float, float]], color: tuple[int, int, int, int]) -> None:
        if not pts:
            return
        min_y = max(0, int(math.floor(min(p[1] for p in pts))))
        max_y = min(self.h - 1, int(math.ceil(max(p[1] for p in pts))))
        n = len(pts)
        for y in range(min_y, max_y + 1):
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    x_int = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    xs.append(x_int)
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                x_start = max(0, int(math.floor(xs[i])))
                x_end = min(self.w - 1, int(math.ceil(xs[i + 1])))
                for x in range(x_start, x_end + 1):
                    self.set_px(x, y, color)

    def add_outline(self, outline_color: tuple[int, int, int, int] = (22, 18, 24, 255)) -> None:
        coords = []
        for y in range(self.h):
            for x in range(self.w):
                if self.get_px(x, y)[3] == 0:
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                        if self.get_px(nx, ny)[3] > 80:
                            coords.append((x, y))
                            break
        for x, y in coords:
            self.set_px(x, y, outline_color)

    def blit(self, src: "PixelCanvas", dx: int, dy: int) -> None:
        for y in range(src.h):
            ty = dy + y
            if ty < 0 or ty >= self.h:
                continue
            for x in range(src.w):
                tx = dx + x
                if tx < 0 or tx >= self.w:
                    continue
                c = src.get_px(x, y)
                if c[3] > 0:
                    self.set_px(tx, ty, c)

    def save_png(self, path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        raw = bytearray()
        stride = self.w * 4
        for y in range(self.h):
            raw.append(0)
            start = y * stride
            raw.extend(self.buf[start : start + stride])

        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack("!IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0)
        idat = zlib.compress(bytes(raw), level=6)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
        with open(path, "wb") as f:
            f.write(png)


def shade(c: tuple[int, int, int], factor: float, alpha: int = 255) -> tuple[int, int, int, int]:
    return (
        max(0, min(255, int(c[0] * factor))),
        max(0, min(255, int(c[1] * factor))),
        max(0, min(255, int(c[2] * factor))),
        alpha,
    )


def dir_vec(direction_idx: int) -> tuple[float, float]:
    # 0=S, 1=SW, 2=W, 3=NW, 4=N, 5=NE, 6=E, 7=SE
    angle = math.pi * 0.5 + direction_idx * (math.pi / 4.0)
    return (math.cos(angle), math.sin(angle))


def draw_character_frame(
    unit_class: str,
    faction: str,
    tier: int,
    direction_idx: int,
    anim: str,
    frame_idx: int,
    total_frames: int,
    gender: str = "male",
) -> PixelCanvas:
    is_knight = unit_class == "knight"
    size = 64 if is_knight else 48
    c = PixelCanvas(size, size)

    phase = frame_idx / max(1, total_frames)
    vx, vy = dir_vec(direction_idx)
    facing_back = direction_idx in (3, 4, 5)
    facing_left = direction_idx in (1, 2, 3)
    side_sign = -1.0 if facing_left else (1.0 if direction_idx in (5, 6, 7) else 0.0)

    # Palette setup
    skin = (232, 188, 152)
    skin_dark = (192, 146, 114)
    if faction == "player":
        primary = (52, 102, 178) if tier == 1 else ((42, 118, 205) if tier == 2 else (62, 132, 225))
        trim = (212, 172, 68) if tier >= 2 else (175, 142, 88)
        cloak = (36, 72, 132)
    else:
        primary = (168, 46, 48) if tier == 1 else ((192, 42, 46) if tier == 2 else (210, 52, 40))
        trim = (215, 155, 58) if tier >= 2 else (130, 115, 105)
        cloak = (105, 28, 32)

    if unit_class == "villager":
        if gender == "female":
            primary = (142, 98, 66) if tier == 1 else ((72, 128, 114) if tier == 2 else (64, 118, 182))
            hair = (128, 76, 44)
        else:
            primary = (128, 102, 72) if tier == 1 else ((78, 112, 146) if tier == 2 else (56, 104, 172))
            hair = (82, 54, 34)
        trim = (214, 175, 76) if tier == 3 else (156, 120, 74)
    else:
        hair = (72, 48, 32)

    steel = (176, 186, 198) if tier == 1 else ((202, 212, 224) if tier == 2 else (228, 236, 246))
    steel_dark = (114, 124, 136)
    leather = (116, 74, 44)
    wood = (132, 86, 46)
    gold = (232, 188, 66)

    cx = size // 2
    cy = int(size * 0.72)

    # Animation motion offsets
    bob = 0.0
    stride = 0.0
    swing = 0.0
    tilt = 0.0
    collapse = 0.0
    if anim == "idle":
        bob = math.sin(phase * math.tau) * 0.8
    elif anim == "walk":
        bob = abs(math.sin(phase * math.tau)) * -1.8
        stride = math.sin(phase * math.tau) * 3.8
    elif anim in ("gather", "build"):
        swing = math.sin(phase * math.tau) * 1.15
        bob = -abs(swing) * 1.1
    elif anim == "attack":
        # windup -> strike -> recover
        if phase < 0.35:
            swing = -phase / 0.35 * 0.9
        elif phase < 0.65:
            swing = -0.9 + ((phase - 0.35) / 0.30) * 2.2
        else:
            swing = 1.3 * (1.0 - (phase - 0.65) / 0.35)
        bob = -1.2 if 0.35 <= phase <= 0.65 else 0.0
    elif anim == "damage":
        tilt = -3.0 * math.sin(phase * math.pi)
    elif anim == "death":
        collapse = min(1.0, phase * 1.3)
    elif anim == "sleep":
        # Curled sleeping figure on ground
        c.ellipse(cx, cy - 3, 9, 4, shade(cloak, 0.85))
        c.ellipse(cx + 1, cy - 4, 7, 3.5, shade(primary, 0.95))
        c.circle(cx - 6, cy - 5, 3.3, shade(skin, 0.95))
        c.circle(cx - 6.5, cy - 6.2, 2.8, shade(hair, 0.9))
        # Floating Z indicator
        zy = int(cy - 13 - phase * 5)
        zx = int(cx + 5 + math.sin(phase * math.tau) * 2)
        zcol = (220, 235, 255, 220)
        c.line(zx, zy, zx + 3, zy, zcol)
        c.line(zx + 3, zy, zx, zy + 3, zcol)
        c.line(zx, zy + 3, zx + 3, zy + 3, zcol)
        c.add_outline()
        return c

    if anim == "death":
        # Falling over animation
        ang = collapse * (math.pi * 0.48)
        lx = math.sin(ang) * 9
        ly = (1.0 - math.cos(ang)) * 10
        c.ellipse(cx + lx * 0.6, cy - 2, 7 + collapse * 3, 3.5, shade(primary, 0.7))
        c.circle(cx + lx, cy - 11 + ly, 3.5, shade(skin, 0.75))
        if unit_class != "villager":
            c.line(cx + lx - 4, cy - 2, cx + lx + 5, cy - 1, shade(steel, 0.8), 1)
        c.add_outline()
        return c

    # Mounted Knight Horse Body
    if is_knight:
        hx = cx + int(tilt)
        hy = cy - 4 + int(bob)
        horse_body = (98, 62, 40) if tier == 1 else ((64, 58, 62) if tier == 2 else (216, 214, 210))
        horse_dark = shade(horse_body, 0.72)
        # Horse legs
        leg_s = int(stride * 1.1)
        c.line(hx - 8, hy + 2, hx - 8 + leg_s, hy + 10, horse_dark[:3] + (255,), 2)
        c.line(hx - 4, hy + 2, hx - 4 - leg_s, hy + 10, horse_body + (255,), 2)
        c.line(hx + 5, hy + 2, hx + 5 - leg_s, hy + 10, horse_dark[:3] + (255,), 2)
        c.line(hx + 8, hy + 2, hx + 8 + leg_s, hy + 10, horse_body + (255,), 2)
        # Horse torso + caparison cloth
        c.ellipse(hx, hy, 11, 5.5, horse_body + (255,))
        c.ellipse(hx, hy + 1, 9, 4.5, shade(primary, 0.95))
        c.line(hx - 7, hy + 4, hx + 7, hy + 4, shade(trim, 1.0), 1)
        # Horse neck & head
        head_dir = side_sign if side_sign != 0 else 0.4
        hnx = hx + int(head_dir * 9)
        hny = hy - 7
        c.line(hx + int(head_dir * 6), hy - 2, hnx, hny, horse_body + (255,), 4)
        c.circle(hnx + int(head_dir * 2), hny, 3.2, horse_body + (255,))
        if tier >= 2:
            # Horse chamfron armor
            c.circle(hnx + int(head_dir * 2.5), hny - 0.5, 2.2, shade(steel, 1.0))
        # Rider offset higher on saddle
        cy_rider = hy - 5
    else:
        cy_rider = cy

    rx = cx + int(tilt)
    ry = int(cy_rider + bob)

    # Legs (if not mounted)
    if not is_knight:
        leg_col = shade(leather, 0.8) if unit_class == "villager" else shade(steel_dark, 0.9)
        c.line(rx - 2, ry - 6, rx - 2 + int(stride * 0.5), ry, leg_col, 2)
        c.line(rx + 2, ry - 6, rx + 2 - int(stride * 0.5), ry, leg_col, 2)
        # Boots
        c.rect(rx - 3 + int(stride * 0.5), ry - 1, 3, 2, (54, 38, 28, 255))
        c.rect(rx + 1 - int(stride * 0.5), ry - 1, 3, 2, (54, 38, 28, 255))

    # Cloak (drawn behind torso when facing front, over when facing back)
    if not facing_back and unit_class in ("swordsman", "archer", "knight"):
        c.polygon([(rx - 5, ry - 14), (rx + 5, ry - 14), (rx + 6, ry - 4), (rx - 6, ry - 4)], shade(cloak, 0.9))

    # Torso / Tunic / Armor
    torso_w = 5.2 if (unit_class == "villager" and gender == "female") else 5.0
    torso_col = shade(steel, 0.95) if (unit_class in ("swordsman", "knight") and tier >= 2) else shade(primary, 1.0)
    c.ellipse(rx, ry - 10, torso_w, 5.8, torso_col)
    if unit_class == "villager" and gender == "female":
        # Skirt hem
        c.polygon([(rx - 5, ry - 8), (rx + 5, ry - 8), (rx + 6, ry - 3), (rx - 6, ry - 3)], shade(primary, 0.88))
    # Belt & trim
    c.line(rx - 4, ry - 8, rx + 4, ry - 8, shade(leather, 0.85), 1)
    if tier >= 2:
        # Shoulder pauldrons or apron trim
        if unit_class == "villager":
            c.rect(rx - 3, ry - 11, 6, 5, shade(trim, 0.95))
        else:
            c.circle(rx - 5, ry - 13, 2.3, shade(steel, 1.05))
            c.circle(rx + 5, ry - 13, 2.3, shade(steel, 1.05))
    if tier >= 3:
        # Gilded chest emblem
        c.set_px(rx, ry - 11, gold + (255,))
        c.set_px(rx, ry - 10, gold + (255,))

    if facing_back and unit_class != "villager":
        c.polygon([(rx - 5, ry - 14), (rx + 5, ry - 14), (rx + 6, ry - 4), (rx - 6, ry - 4)], shade(cloak, 0.95))

    # Head & Helmet / Hair
    hy_head = ry - 18
    c.circle(rx, hy_head, 4.0, skin + (255,))
    if unit_class == "villager":
        # Hair / cap
        c.ellipse(rx, hy_head - 2.2, 4.1, 2.5, hair + (255,))
        if gender == "female":
            c.rect(rx - 4, hy_head - 1, 2, 5, hair + (255,))
            c.rect(rx + 2, hy_head - 1, 2, 5, hair + (255,))
        if tier == 3:
            # Gilded headband / merchant cap
            c.line(rx - 3, hy_head - 2, rx + 3, hy_head - 2, gold + (255,), 1)
    elif unit_class == "archer":
        # Ranger hood / feathered cap
        hood_col = (46, 98, 56) if faction == "player" else (128, 38, 42)
        c.ellipse(rx, hy_head - 2, 4.4, 3.0, hood_col + (255,))
        c.line(rx + 2, hy_head - 4, rx + 5, hy_head - 7, gold + (255,), 1)
    elif unit_class == "spearman":
        # Kettle helm
        c.ellipse(rx, hy_head - 2.2, 5.0, 2.4, shade(steel, 1.05))
        c.line(rx - 5, hy_head - 1, rx + 5, hy_head - 1, shade(steel_dark, 1.0), 1)
    elif unit_class == "swordsman":
        # Nasal / Sallet helm
        c.circle(rx, hy_head - 1.5, 4.2, shade(steel, 1.02))
        if not facing_back:
            c.rect(rx - 2, hy_head - 1, 4, 2, skin_dark + (255,))
        if tier >= 3:
            c.line(rx, hy_head - 6, rx - 2, hy_head - 8, gold + (255,), 2)
    elif unit_class == "knight":
        # Great helm + Crest plume
        c.circle(rx, hy_head - 1.5, 4.3, shade(steel, 1.1))
        plume_col = gold if faction == "player" else (230, 70, 60)
        c.line(rx, hy_head - 5, rx - 3, hy_head - 9, plume_col + (255,), 2)
        if not facing_back:
            c.line(rx - 2, hy_head - 1, rx + 2, hy_head - 1, (30, 30, 36, 255), 1)

    # Eyes when facing front
    if not facing_back and unit_class in ("villager", "archer", "spearman"):
        ex_off = int(side_sign * 1.2)
        c.set_px(rx - 1 + ex_off, hy_head, (30, 24, 24, 255))
        c.set_px(rx + 1 + ex_off, hy_head, (30, 24, 24, 255))

    # Weapons & Shields
    arm_x = rx + int(side_sign * 4 if side_sign != 0 else 5)
    arm_y = ry - 11
    off_x = rx - int(side_sign * 4 if side_sign != 0 else 5)

    if unit_class == "villager":
        if anim == "gather":
            # Pickaxe / Axe swing
            ang = -0.6 + swing * 1.1
            tx = arm_x + math.cos(ang) * 9
            ty = arm_y + math.sin(ang) * 9
            c.line(arm_x, arm_y, tx, ty, wood + (255,), 1)
            c.line(tx - 2, ty - 2, tx + 2, ty + 2, steel + (255,), 2)
        elif anim == "build":
            # Hammer strike
            ang = -0.7 + swing * 1.2
            tx = arm_x + math.cos(ang) * 8
            ty = arm_y + math.sin(ang) * 8
            c.line(arm_x, arm_y, tx, ty, wood + (255,), 1)
            c.rect(tx - 2, ty - 2, 4, 3, steel + (255,))
        else:
            # Small belt pouch / satchel
            c.rect(off_x - 1, ry - 9, 3, 3, leather + (255,))
    elif unit_class == "swordsman":
        # Shield on offhand
        c.ellipse(off_x, ry - 10, 3.2, 4.6, shade(primary, 0.9))
        c.line(off_x, ry - 14, off_x, ry - 6, shade(trim, 1.05), 1)
        # Broadsword
        ang = -0.9 + swing * 1.35 + (0.4 if side_sign >= 0 else 2.6)
        sx = arm_x + math.cos(ang) * 10
        sy = arm_y + math.sin(ang) * 10
        c.line(arm_x, arm_y, sx, sy, steel + (255,), 2)
        c.set_px(arm_x, arm_y, gold + (255,))
    elif unit_class == "archer":
        # Quiver on back
        c.line(rx - 3, ry - 14, rx - 5, ry - 8, leather + (255,), 2)
        # Recurve Bow
        bx = arm_x + int(side_sign * 2)
        by = ry - 11
        c.line(bx, by - 6, bx + int(side_sign * 2 or 2), by, wood + (255,), 1)
        c.line(bx + int(side_sign * 2 or 2), by, bx, by + 6, wood + (255,), 1)
        pull = -2 if (anim == "attack" and phase < 0.55) else 0
        c.line(bx, by - 6, bx + pull, by, (220, 215, 200, 255), 1)
        c.line(bx + pull, by, bx, by + 6, (220, 215, 200, 255), 1)
        if anim == "attack":
            c.line(bx + pull, by, bx + 6, by, steel + (255,), 1)
    elif unit_class == "spearman":
        # Buckler
        c.circle(off_x, ry - 10, 3.0, shade(wood, 1.0))
        c.set_px(off_x, ry - 10, steel + (255,))
        # Long Spear / Halberd
        thrust = swing * 4.5 if anim == "attack" else 0
        ang = -0.8 + (0.5 if side_sign >= 0 else 2.6)
        px0 = arm_x - math.cos(ang) * 4 + thrust * (side_sign or 1)
        py0 = arm_y - math.sin(ang) * 4
        px1 = arm_x + math.cos(ang) * 14 + thrust * (side_sign or 1)
        py1 = arm_y + math.sin(ang) * 14
        c.line(px0, py0, px1, py1, wood + (255,), 1)
        c.circle(px1, py1, 1.6, steel + (255,))
    elif unit_class == "knight":
        # Heater shield
        c.polygon([(off_x - 3, ry - 13), (off_x + 3, ry - 13), (off_x, ry - 6)], shade(primary, 1.0))
        c.line(off_x - 2, ry - 12, off_x + 2, ry - 12, gold + (255,), 1)
        # Lance
        thrust = swing * 5.0 if anim == "attack" else 0
        ldir = side_sign if side_sign != 0 else 1.0
        c.line(arm_x - ldir * 4, arm_y + 1, arm_x + ldir * 16 + thrust * ldir, arm_y - 6, wood + (255,), 2)
        c.circle(arm_x + ldir * 16 + thrust * ldir, arm_y - 6, 1.8, steel + (255,))

    if anim == "damage":
        # Bright flash highlight
        c.circle(rx, ry - 11, 3.5, (255, 220, 210, 140))

    c.add_outline()
    return c


def generate_unit_sheets() -> dict:
    manifest = {"units": {}, "buildings": {}, "tiles": {}, "ui": {}}

    unit_specs = []
    for tier in (1, 2, 3):
        unit_specs.append(("villager", "player", tier, "male", f"villager_male_t{tier}"))
        unit_specs.append(("villager", "player", tier, "female", f"villager_female_t{tier}"))
        for cls in ("swordsman", "archer", "spearman", "knight"):
            unit_specs.append((cls, "player", tier, "male", f"{cls}_player_t{tier}"))
            unit_specs.append((cls, "enemy", tier, "male", f"{cls}_enemy_t{tier}"))

    for cls, faction, tier, gender, key in unit_specs:
        frame_size = 64 if cls == "knight" else 48
        total_cols = sum(ANIMATIONS.values())
        sheet = PixelCanvas(total_cols * frame_size, len(DIRECTIONS) * frame_size)
        anim_offsets = {}
        col_cursor = 0
        for anim_name, count in ANIMATIONS.items():
            anim_offsets[anim_name] = {"col": col_cursor, "frames": count}
            for d_idx in range(len(DIRECTIONS)):
                for f_idx in range(count):
                    fr = draw_character_frame(cls, faction, tier, d_idx, anim_name, f_idx, count, gender)
                    sheet.blit(fr, (col_cursor + f_idx) * frame_size, d_idx * frame_size)
            col_cursor += count
        fname = f"{key}.png"
        sheet.save_png(os.path.join(SPRITES_DIR, fname))
        manifest["units"][key] = {
            "file": fname,
            "frame_w": frame_size,
            "frame_h": frame_size,
            "directions": DIRECTIONS,
            "animations": anim_offsets,
        }
    return manifest


def draw_iso_building(btype: str, tier: int, faction: str = "player") -> PixelCanvas:
    w, h = 144, 144
    c = PixelCanvas(w, h)
    cx, cy = w // 2, 98

    stone = (138, 136, 132) if tier == 1 else ((158, 160, 166) if tier == 2 else (182, 184, 192))
    stone_dark = shade(stone, 0.72)
    timber = (118, 78, 44)
    timber_dark = (84, 54, 30)
    thatch = (182, 152, 82)
    slate = (78, 92, 114)
    gold = (224, 180, 64)
    banner_col = (46, 108, 198) if faction == "player" else (182, 46, 48)
    roof = thatch if tier == 1 else (slate if tier == 2 else (142, 48, 44) if faction == "enemy" else (48, 86, 148))
    roof_rgba = roof + (255,)
    roof_light = shade(roof, 1.18)
    roof_dark = shade(roof, 0.78)

    # Isometric ground foundation diamond
    fw = 52 if btype == "town_hall" else (24 if btype == "watch_tower" else 40)
    fh = fw // 2
    base_pts = [(cx, cy - fh), (cx + fw, cy), (cx, cy + fh), (cx - fw, cy)]
    c.polygon(base_pts, (92, 88, 78, 255))

    def iso_box(bx: int, by: int, bw: int, bd: int, bh: int, left_c, right_c, top_c):
        # Left wall
        c.polygon([(bx - bw, by), (bx, by + bd), (bx, by + bd - bh), (bx - bw, by - bh)], left_c)
        # Right wall
        c.polygon([(bx, by + bd), (bx + bw, by), (bx + bw, by - bh), (bx, by + bd - bh)], right_c)
        # Top face
        c.polygon([(bx, by - bd - bh), (bx + bw, by - bh), (bx, by + bd - bh), (bx - bw, by - bh)], top_c)

    def iso_gable_roof(bx: int, by: int, bw: int, bd: int, peak: int):
        c.polygon([(bx - bw - 3, by + 1), (bx, by + bd + 2), (bx, by - peak)], roof_light)
        c.polygon([(bx, by + bd + 2), (bx + bw + 3, by + 1), (bx, by - peak)], roof_dark)
        c.polygon([(bx - bw - 3, by + 1), (bx, by - bd - 2), (bx, by - peak)], shade(roof, 0.95))
        c.polygon([(bx, by - bd - 2), (bx + bw + 3, by + 1), (bx, by - peak)], shade(roof, 0.85))
        if tier >= 3:
            c.circle(bx, by - peak, 3, gold + (255,))

    if btype == "town_hall":
        iso_box(cx, cy - 2, 42, 21, 26 + tier * 3, stone_dark, stone + (255,), stone + (255,))
        iso_gable_roof(cx, cy - 28 - tier * 3, 42, 21, 22 + tier * 2)
        # Keep tower
        iso_box(cx, cy - 34, 16, 8, 22, stone_dark, stone + (255,), roof_light)
        iso_gable_roof(cx, cy - 56, 16, 8, 14)
        # Banner pole
        c.line(cx, cy - 70, cx, cy - 86, timber + (255,), 2)
        c.polygon([(cx + 1, cy - 85), (cx + 14, cy - 81), (cx + 1, cy - 77)], banner_col + (255,))
        # Doorway
        c.rect(cx - 5, cy + 5, 9, 13, timber_dark + (255,))
    elif btype == "house":
        iso_box(cx, cy, 26, 13, 18 + tier * 2, (206, 194, 174, 255), (176, 164, 144, 255), timber + (255,))
        iso_gable_roof(cx, cy - 18 - tier * 2, 26, 13, 16)
        c.rect(cx + 10, cy - 38, 6, 12, stone_dark)
        c.rect(cx - 4, cy + 2, 7, 10, timber_dark + (255,))
    elif btype == "farm":
        # Golden wheat rows + small barn
        for row in range(-3, 4):
            yoff = row * 4
            c.line(cx - 28 + abs(row) * 3, cy + yoff, cx + 28 - abs(row) * 3, cy + yoff, (198, 162, 56, 255), 2)
        iso_box(cx - 12, cy - 10, 14, 7, 14, timber_dark + (255,), timber + (255,), roof_rgba)
        iso_gable_roof(cx - 12, cy - 24, 14, 7, 10)
    elif btype == "lumber_camp":
        iso_box(cx, cy - 2, 24, 12, 15, timber_dark + (255,), timber + (255,), roof_rgba)
        iso_gable_roof(cx, cy - 17, 24, 12, 12)
        # Stacked timber logs
        for i in range(3):
            c.ellipse(cx + 18, cy + 6 - i * 3, 7, 2.5, (148, 98, 52, 255))
    elif btype == "stone_quarry":
        iso_box(cx, cy, 28, 14, 14, stone_dark, stone + (255,), (110, 108, 104, 255))
        # Crane & cut blocks
        c.line(cx - 10, cy - 12, cx - 10, cy - 38, timber + (255,), 2)
        c.line(cx - 10, cy - 38, cx + 10, cy - 32, timber + (255,), 2)
        c.rect(cx + 8, cy - 20, 8, 8, stone + (255,))
    elif btype == "iron_mine":
        # Rock mound + mine portal + rail cart
        c.polygon([(cx - 32, cy + 2), (cx - 16, cy - 28), (cx + 16, cy - 30), (cx + 32, cy + 2)], stone_dark)
        c.polygon([(cx - 24, cy + 2), (cx - 10, cy - 22), (cx + 12, cy - 20), (cx + 22, cy + 2)], stone + (255,))
        c.ellipse(cx, cy - 2, 9, 10, (24, 20, 26, 255))
        c.line(cx - 10, cy - 11, cx + 10, cy - 11, timber + (255,), 2)
        c.rect(cx + 14, cy + 2, 8, 5, (124, 134, 148, 255))
    elif btype == "barracks":
        iso_box(cx, cy, 34, 17, 22 + tier * 2, stone_dark, stone + (255,), roof_rgba)
        iso_gable_roof(cx, cy - 22 - tier * 2, 34, 17, 16)
        c.line(cx - 18, cy - 24, cx - 18, cy - 46, timber + (255,), 2)
        c.polygon([(cx - 17, cy - 45), (cx - 5, cy - 41), (cx - 17, cy - 37)], banner_col + (255,))
        # Shield crest
        c.circle(cx + 8, cy - 8, 5, banner_col + (255,))
    elif btype == "watch_tower":
        iso_box(cx, cy, 16, 8, 42 + tier * 5, stone_dark, stone + (255,), stone + (255,))
        # Battlements
        iso_box(cx, cy - 42 - tier * 5, 19, 10, 6, stone_dark, stone + (255,), timber + (255,))
        iso_gable_roof(cx, cy - 48 - tier * 5, 18, 9, 14)
        c.line(cx, cy - 64 - tier * 5, cx, cy - 76 - tier * 5, timber + (255,), 1)
        c.polygon([(cx + 1, cy - 75 - tier * 5), (cx + 10, cy - 72 - tier * 5), (cx + 1, cy - 69 - tier * 5)], banner_col + (255,))
    elif btype == "storage_warehouse":
        iso_box(cx, cy, 32, 16, 20 + tier * 2, timber_dark + (255,), timber + (255,), roof_rgba)
        iso_gable_roof(cx, cy - 20 - tier * 2, 32, 16, 15)
        # Crates & barrels
        c.rect(cx - 22, cy + 2, 8, 8, (162, 114, 62, 255))
        c.rect(cx + 14, cy + 3, 7, 7, (142, 96, 52, 255))
    elif btype == "blacksmith":
        iso_box(cx, cy, 28, 14, 18, stone_dark, timber + (255,), roof_rgba)
        iso_gable_roof(cx, cy - 18, 28, 14, 14)
        # Glowing forge & chimney
        c.rect(cx - 18, cy - 44, 8, 26, stone_dark)
        c.circle(cx - 14, cy - 46, 3, (255, 140, 42, 220))
        c.circle(cx + 12, cy + 2, 4, (245, 118, 36, 255))
    elif btype == "market":
        iso_box(cx, cy - 2, 30, 15, 14, timber + (255,), (204, 186, 152, 255), roof_rgba)
        # Striped market awning
        c.polygon([(cx - 32, cy - 14), (cx, cy - 2), (cx, cy - 22), (cx - 26, cy - 28)], (202, 58, 52, 255))
        c.polygon([(cx, cy - 2), (cx + 32, cy - 14), (cx + 26, cy - 28), (cx, cy - 22)], (232, 212, 156, 255))
    elif btype == "stable":
        iso_box(cx, cy, 34, 17, 17, timber_dark + (255,), timber + (255,), thatch + (255,))
        iso_gable_roof(cx, cy - 17, 34, 17, 15)
        # Paddock fence
        c.line(cx - 30, cy + 8, cx + 2, cy + 20, timber + (255,), 2)
        c.line(cx + 2, cy + 20, cx + 30, cy + 8, timber + (255,), 2)

    c.add_outline()
    return c


def draw_scaffolding() -> PixelCanvas:
    c = PixelCanvas(144, 144)
    cx, cy = 72, 98
    wood = (146, 98, 54, 255)
    wood_d = (98, 64, 34, 255)
    c.polygon([(cx, cy - 18), (cx + 36, cy), (cx, cy + 18), (cx - 36, cy)], (112, 96, 74, 220))
    for px, py in ((cx - 28, cy), (cx + 28, cy), (cx, cy - 14), (cx, cy + 14)):
        c.line(px, py, px, py - 34, wood, 2)
    c.line(cx - 28, cy - 20, cx, cy - 6, wood_d, 2)
    c.line(cx, cy - 6, cx + 28, cy - 20, wood_d, 2)
    c.line(cx - 28, cy - 32, cx + 28, cy - 32, wood, 1)
    c.add_outline()
    return c


def draw_iso_tile(ttype: str) -> PixelCanvas:
    w, h = 64, 48
    c = PixelCanvas(w, h)
    cx, cy = 32, 16
    palettes = {
        "grass": ((82, 134, 66), (72, 122, 58)),
        "forest": ((58, 108, 48), (48, 92, 42)),
        "fertile": ((104, 154, 68), (94, 142, 58)),
        "stone_deposit": ((124, 124, 118), (108, 108, 104)),
        "iron_deposit": ((98, 104, 114), (82, 88, 98)),
        "gold_vein": ((142, 128, 72), (124, 110, 62)),
        "water": ((46, 104, 152), (38, 92, 138)),
        "dirt_road": ((146, 118, 82), (132, 104, 72)),
        "sand": ((196, 174, 122), (180, 158, 108)),
        "shrine": ((96, 138, 94), (82, 122, 80)),
        "ruin": ((112, 116, 102), (96, 100, 88)),
        "caravan_post": ((142, 124, 88), (128, 110, 78)),
    }
    top_a, top_b = palettes.get(ttype, palettes["grass"])
    pts = [(cx, 0), (w - 1, cy), (cx, 32), (0, cy)]
    c.polygon(pts, top_a + (255,))
    # Subtle isometric texture dithering
    rng = random.Random(hash(ttype) & 0xFFFF)
    for y in range(2, 30):
        for x in range(4, 60):
            if abs(x - cx) / 32.0 + abs(y - cy) / 16.0 < 0.92 and rng.random() < 0.24:
                c.set_px(x, y, top_b + (255,))
    # Cliff skirt
    c.polygon([(0, cy), (cx, 32), (cx, 44), (0, cy + 12)], (86, 68, 50, 255))
    c.polygon([(cx, 32), (w - 1, cy), (w - 1, cy + 12), (cx, 44)], (68, 54, 40, 255))
    return c


def generate_buildings_and_tiles(manifest: dict) -> None:
    btypes = [
        "town_hall", "house", "farm", "lumber_camp", "stone_quarry", "iron_mine",
        "barracks", "watch_tower", "storage_warehouse", "blacksmith", "market", "stable",
    ]
    for btype in btypes:
        for tier in (1, 2, 3):
            for faction in ("player", "enemy"):
                key = f"{btype}_{faction}_t{tier}"
                spr = draw_iso_building(btype, tier, faction)
                fname = f"{key}.png"
                spr.save_png(os.path.join(SPRITES_DIR, fname))
                manifest["buildings"][key] = fname
    scaff = draw_scaffolding()
    scaff.save_png(os.path.join(SPRITES_DIR, "scaffolding.png"))
    manifest["buildings"]["scaffolding"] = "scaffolding.png"

    for ttype in ("grass", "forest", "fertile", "stone_deposit", "iron_deposit", "gold_vein",
                  "water", "dirt_road", "sand", "shrine", "ruin", "caravan_post"):
        t = draw_iso_tile(ttype)
        fname = f"tile_{ttype}.png"
        t.save_png(os.path.join(SPRITES_DIR, fname))
        manifest["tiles"][ttype] = fname


def generate_ui_icons(manifest: dict) -> None:
    icons = {
        "icon_wood": (146, 94, 48),
        "icon_stone": (154, 158, 166),
        "icon_food": (222, 182, 56),
        "icon_gold": (244, 198, 54),
        "icon_iron": (142, 168, 198),
        "icon_pop": (116, 178, 232),
        "icon_happy": (122, 212, 114),
        "icon_sun": (250, 212, 74),
        "icon_moon": (166, 192, 245),
        "icon_rain": (110, 164, 224),
        "icon_storm": (152, 134, 216),
    }
    for name, col in icons.items():
        c = PixelCanvas(32, 32)
        if name == "icon_wood":
            c.rect(6, 12, 20, 8, col + (255,))
            c.circle(26, 16, 4, (206, 162, 108, 255))
        elif name == "icon_stone":
            c.polygon([(8, 24), (6, 14), (14, 7), (24, 10), (26, 22)], col + (255,))
        elif name == "icon_food":
            c.ellipse(16, 16, 6, 10, col + (255,))
            c.line(16, 26, 16, 6, (168, 126, 36, 255), 1)
        elif name == "icon_gold":
            c.circle(16, 16, 9, col + (255,))
            c.circle(16, 16, 6, (255, 232, 120, 255))
        elif name == "icon_iron":
            c.polygon([(6, 22), (11, 10), (25, 10), (21, 22)], col + (255,))
        elif name == "icon_pop":
            c.circle(16, 10, 5, col + (255,))
            c.ellipse(16, 23, 8, 6, col + (255,))
        elif name == "icon_happy":
            c.circle(16, 16, 10, col + (255,))
            c.set_px(12, 13, (28, 42, 28, 255))
            c.set_px(20, 13, (28, 42, 28, 255))
            c.line(12, 20, 16, 22, (28, 42, 28, 255), 1)
            c.line(16, 22, 20, 20, (28, 42, 28, 255), 1)
        elif name == "icon_sun":
            c.circle(16, 16, 7, col + (255,))
            for a in range(8):
                ang = a * math.pi / 4.0
                c.line(16 + math.cos(ang) * 9, 16 + math.sin(ang) * 9, 16 + math.cos(ang) * 13, 16 + math.sin(ang) * 13, col + (255,), 2)
        elif name == "icon_moon":
            c.circle(16, 16, 9, col + (255,))
            c.circle(20, 13, 7, (0, 0, 0, 0))
            for y in range(6, 22):
                for x in range(13, 27):
                    if (x - 20) ** 2 + (y - 13) ** 2 <= 49:
                        idx = (y * 32 + x) * 4
                        c.buf[idx + 3] = 0
        elif name == "icon_rain":
            c.ellipse(16, 12, 9, 5, (186, 198, 214, 255))
            for rx in (10, 16, 22):
                c.line(rx, 19, rx - 2, 26, col + (255,), 2)
        elif name == "icon_storm":
            c.ellipse(16, 11, 10, 5, (124, 132, 152, 255))
            c.line(17, 16, 13, 22, (250, 224, 92, 255), 2)
            c.line(13, 22, 18, 27, (250, 224, 92, 255), 2)
        c.add_outline()
        fname = f"{name}.png"
        c.save_png(os.path.join(UI_DIR, fname))
        manifest["ui"][name] = fname

    # Kingdom crest emblem (64x64)
    crest = PixelCanvas(64, 64)
    crest.polygon([(12, 10), (52, 10), (50, 38), (32, 56), (14, 38)], (42, 86, 164, 255))
    crest.polygon([(16, 14), (48, 14), (46, 36), (32, 50), (18, 36)], (58, 112, 202, 255))
    # Crossed gold swords & crown
    crest.line(20, 40, 44, 18, (238, 196, 74, 255), 3)
    crest.line(44, 40, 20, 18, (238, 196, 74, 255), 3)
    crest.polygon([(22, 24), (26, 16), (32, 21), (38, 16), (42, 24)], (248, 214, 92, 255))
    crest.add_outline((24, 18, 14, 255))
    crest.save_png(os.path.join(UI_DIR, "crest.png"))
    manifest["ui"]["crest"] = "crest.png"


def write_wav(path: str, samples: list[float], sample_rate: int = 22050) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for s in samples:
            val = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(val * 32767)))
        wf.writeframes(bytes(frames))


def generate_audio() -> None:
    sr = 22050
    rng = random.Random(42)

    def env(t: float, dur: float, a: float = 0.01) -> float:
        if t < a:
            return t / max(1e-5, a)
        return max(0.0, 1.0 - (t - a) / max(1e-5, dur - a))

    # SFX: UI Click
    n = int(sr * 0.07)
    write_wav(os.path.join(AUDIO_DIR, "sfx_ui_click.wav"), [
        math.sin(2 * math.pi * (680 - 220 * (i / n)) * (i / sr)) * env(i / sr, 0.07, 0.005) * 0.45
        for i in range(n)
    ])

    # SFX: Error
    n = int(sr * 0.16)
    write_wav(os.path.join(AUDIO_DIR, "sfx_ui_error.wav"), [
        math.sin(2 * math.pi * 170 * (i / sr)) * env(i / sr, 0.16, 0.01) * 0.4
        for i in range(n)
    ])

    # SFX: Build hammer
    n = int(sr * 0.18)
    write_wav(os.path.join(AUDIO_DIR, "sfx_build.wav"), [
        (math.sin(2 * math.pi * 140 * (i / sr)) * 0.5 + (rng.random() * 2 - 1) * 0.35) * env(i / sr, 0.18, 0.004) * 0.55
        for i in range(n)
    ])

    # SFX: Chop wood
    n = int(sr * 0.12)
    write_wav(os.path.join(AUDIO_DIR, "sfx_chop.wav"), [
        (math.sin(2 * math.pi * 210 * (i / sr)) * 0.45 + (rng.random() * 2 - 1) * 0.4) * env(i / sr, 0.12, 0.003) * 0.45
        for i in range(n)
    ])

    # SFX: Mine stone/iron
    n = int(sr * 0.15)
    write_wav(os.path.join(AUDIO_DIR, "sfx_mine.wav"), [
        (math.sin(2 * math.pi * 1180 * (i / sr)) * 0.5 + math.sin(2 * math.pi * 1760 * (i / sr)) * 0.25) * env(i / sr, 0.15, 0.003) * 0.4
        for i in range(n)
    ])

    # SFX: Sword clash
    n = int(sr * 0.22)
    write_wav(os.path.join(AUDIO_DIR, "sfx_sword.wav"), [
        (math.sin(2 * math.pi * 920 * (i / sr)) * 0.4 + math.sin(2 * math.pi * 1480 * (i / sr)) * 0.3 + (rng.random() * 2 - 1) * 0.25)
        * env(i / sr, 0.22, 0.004) * 0.5
        for i in range(n)
    ])

    # SFX: Bow release
    n = int(sr * 0.16)
    write_wav(os.path.join(AUDIO_DIR, "sfx_bow.wav"), [
        (math.sin(2 * math.pi * (420 - 180 * (i / n)) * (i / sr)) * 0.4 + (rng.random() * 2 - 1) * 0.3)
        * env(i / sr, 0.16, 0.005) * 0.45
        for i in range(n)
    ])

    # SFX: War horn (raid alert / victory)
    n = int(sr * 0.75)
    write_wav(os.path.join(AUDIO_DIR, "sfx_horn.wav"), [
        (math.sin(2 * math.pi * 196 * (i / sr)) * 0.55 + math.sin(2 * math.pi * 294 * (i / sr)) * 0.3)
        * env(i / sr, 0.75, 0.08) * 0.5
        for i in range(n)
    ])

    # SFX: Upgrade chime
    n = int(sr * 0.45)
    notes = [523.25, 659.25, 783.99]
    up_samples = []
    for i in range(n):
        t = i / sr
        idx = min(2, int(t / 0.15))
        up_samples.append(math.sin(2 * math.pi * notes[idx] * t) * env(t % 0.15, 0.16, 0.01) * 0.45)
    write_wav(os.path.join(AUDIO_DIR, "sfx_upgrade.wav"), up_samples)

    # Ambient Rain loop (2.0s)
    n = int(sr * 2.0)
    prev = 0.0
    rain = []
    for i in range(n):
        w = rng.random() * 2 - 1
        prev = prev * 0.78 + w * 0.22
        rain.append(prev * 0.28)
    write_wav(os.path.join(AUDIO_DIR, "sfx_rain.wav"), rain)

    # Peace Music Loop (8s medieval Dorian lute arpeggio)
    dur = 8.0
    n = int(sr * dur)
    melody = [293.66, 349.23, 440.0, 392.0, 329.63, 392.0, 440.0, 523.25,
              440.0, 392.0, 349.23, 329.63, 293.66, 329.63, 349.23, 293.66]
    music = []
    step_dur = dur / len(melody)
    for i in range(n):
        t = i / sr
        step = min(len(melody) - 1, int(t / step_dur))
        local_t = t - step * step_dur
        freq = melody[step]
        lute = (math.sin(2 * math.pi * freq * t) * 0.55 + math.sin(2 * math.pi * freq * 2 * t) * 0.2) * math.exp(-local_t * 3.8)
        drone = math.sin(2 * math.pi * 146.83 * t) * 0.16
        music.append((lute + drone) * 0.42)
    write_wav(os.path.join(AUDIO_DIR, "music_peace.wav"), music)

    # Battle Music Loop (6s urgent war drums + brass fifths)
    dur_b = 6.0
    nb = int(sr * dur_b)
    bmel = [220.0, 261.63, 293.66, 261.63, 220.0, 196.0, 220.0, 329.63,
            293.66, 261.63, 246.94, 220.0]
    bstep = dur_b / len(bmel)
    battle = []
    for i in range(nb):
        t = i / sr
        st = min(len(bmel) - 1, int(t / bstep))
        lt = t - st * bstep
        freq = bmel[st]
        brass = (math.sin(2 * math.pi * freq * t) + 0.5 * math.sin(2 * math.pi * freq * 1.5 * t)) * env(lt, bstep, 0.02)
        drum = math.sin(2 * math.pi * 78 * (t % 0.5)) * math.exp(-(t % 0.5) * 14.0) * 0.65
        battle.append((brass * 0.35 + drum * 0.45) * 0.55)
    write_wav(os.path.join(AUDIO_DIR, "music_battle.wav"), battle)


def main() -> None:
    os.makedirs(SPRITES_DIR, exist_ok=True)
    os.makedirs(UI_DIR, exist_ok=True)
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(SAVES_DIR, exist_ok=True)

    manifest = generate_unit_sheets()
    generate_buildings_and_tiles(manifest)
    generate_ui_icons(manifest)
    generate_audio()

    with open(os.path.join(SPRITES_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"Generated {len(manifest['units'])} unit sprite sheets, {len(manifest['buildings'])} building sprites, {len(manifest['tiles'])} tiles, {len(manifest['ui'])} UI icons, and WAV audio files.")


if __name__ == "__main__":
    main()
