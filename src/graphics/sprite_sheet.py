"""
Sprite Sheet Loader & Zoom-Bucket Surface Cache.

Loads pre-generated pixel-art sprite sheets and manifest descriptors from
assets/sprites/ and assets/ui/, slicing 8-direction x 8-animation frames
and caching scaled surfaces by zoom bucket for 60 FPS mobile rendering.
"""

import json
import os
from typing import Any, Optional

import pygame

from src.core.constants import AnimState, Direction8
from src.core.data_loader import get_asset_path


class SpriteRepository:
    def __init__(self) -> None:
        self.manifest: dict[str, Any] = {}
        self.unit_frames: dict[str, dict[str, list[list[pygame.Surface]]]] = {}
        self.building_sprites: dict[str, pygame.Surface] = {}
        self.tile_sprites: dict[str, pygame.Surface] = {}
        self.ui_icons: dict[str, pygame.Surface] = {}
        self._scale_cache: dict[tuple[int, int], pygame.Surface] = {}
        self.loaded: bool = False

    def load_all(self) -> None:
        manifest_path = get_asset_path("sprites", "manifest.json")
        if not os.path.exists(manifest_path):
            self.loaded = False
            return

        with open(manifest_path, "r", encoding="utf-8") as f:
            self.manifest = json.load(f)

        # Slice unit sprite sheets into [anim_name][dir_idx][frame_idx]
        for key, meta in self.manifest.get("units", {}).items():
            img_path = get_asset_path("sprites", meta["file"])
            if not os.path.exists(img_path):
                continue
            sheet = pygame.image.load(img_path).convert_alpha()
            fw = meta["frame_w"]
            fh = meta["frame_h"]
            num_dirs = len(meta["directions"])
            anims: dict[str, list[list[pygame.Surface]]] = {}
            for anim_name, ainfo in meta["animations"].items():
                col0 = ainfo["col"]
                count = ainfo["frames"]
                dir_lists: list[list[pygame.Surface]] = []
                for d in range(num_dirs):
                    frames: list[pygame.Surface] = []
                    for f_idx in range(count):
                        rect = pygame.Rect((col0 + f_idx) * fw, d * fh, fw, fh)
                        surf = sheet.subsurface(rect).copy()
                        frames.append(surf)
                    dir_lists.append(frames)
                anims[anim_name] = dir_lists
            self.unit_frames[key] = anims

        for key, fname in self.manifest.get("buildings", {}).items():
            p = get_asset_path("sprites", fname)
            if os.path.exists(p):
                self.building_sprites[key] = pygame.image.load(p).convert_alpha()

        for key, fname in self.manifest.get("tiles", {}).items():
            p = get_asset_path("sprites", fname)
            if os.path.exists(p):
                self.tile_sprites[key] = pygame.image.load(p).convert_alpha()

        for key, fname in self.manifest.get("ui", {}).items():
            p = get_asset_path("ui", fname)
            if os.path.exists(p):
                self.ui_icons[key] = pygame.image.load(p).convert_alpha()

        self.loaded = True

    def get_scaled(self, surf: pygame.Surface, zoom: float) -> pygame.Surface:
        # Quantize zoom into 0.05 buckets to keep cache compact and fast
        z_bucket = int(round(zoom * 20))
        if z_bucket == 20:
            return surf
        key = (id(surf), z_bucket)
        cached = self._scale_cache.get(key)
        if cached is not None:
            return cached
        if len(self._scale_cache) > 4500:
            self._scale_cache.clear()
        scale = z_bucket / 20.0
        w = max(2, int(round(surf.get_width() * scale)))
        h = max(2, int(round(surf.get_height() * scale)))
        scaled = pygame.transform.scale(surf, (w, h))
        self._scale_cache[key] = scaled
        return scaled

    def get_unit_frame(
        self,
        sheet_key: str,
        anim: AnimState,
        direction: Direction8,
        frame_idx: int,
    ) -> Optional[pygame.Surface]:
        anims = self.unit_frames.get(sheet_key)
        if not anims:
            return None
        dir_lists = anims.get(anim.value) or anims.get("idle")
        if not dir_lists:
            return None
        d_idx = int(direction) % len(dir_lists)
        frames = dir_lists[d_idx]
        if not frames:
            return None
        return frames[frame_idx % len(frames)]

    def get_building_sprite(self, btype: str, faction: str, tier: int, under_construction: bool) -> Optional[pygame.Surface]:
        if under_construction:
            return self.building_sprites.get("scaffolding")
        key = f"{btype}_{faction}_t{max(1, min(3, tier))}"
        return self.building_sprites.get(key) or self.building_sprites.get(f"{btype}_player_t1")
