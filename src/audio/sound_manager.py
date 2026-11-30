"""Audio Manager for Kingdom Wars supporting music, battle crossfading, SFX, and weather ambience."""

import os
from typing import Optional

import pygame

from src.core.data_loader import get_asset_path


class SoundManager:
    def __init__(self) -> None:
        self.enabled: bool = False
        self.muted: bool = False
        self.music_volume: float = 0.55
        self.sfx_volume: float = 0.70
        self.ambient_volume: float = 0.45
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self._last_played: dict[str, float] = {}
        self._current_track: Optional[str] = None
        self._rain_channel: Optional[pygame.mixer.Channel] = None

    def init(self) -> None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            pygame.mixer.set_num_channels(16)
            self.enabled = True
        except Exception:
            self.enabled = False
            return

        sfx_names = (
            "ui_click",
            "ui_error",
            "build",
            "chop",
            "mine",
            "sword",
            "bow",
            "horn",
            "upgrade",
            "rain",
        )
        for name in sfx_names:
            path = get_asset_path("audio", f"sfx_{name}.wav")
            if os.path.exists(path):
                try:
                    self.sounds[name] = pygame.mixer.Sound(path)
                except Exception:
                    pass

        self.play_music("peace")

    def play_music(self, track: str) -> None:
        if not self.enabled or self._current_track == track:
            return
        path = get_asset_path("audio", f"music_{track}.wav")
        if os.path.exists(path):
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.set_volume(0.0 if self.muted else self.music_volume)
                pygame.mixer.music.play(-1)
                self._current_track = track
            except Exception:
                pass

    def play_sfx(self, name: str, now: float = 0.0, cooldown: float = 0.08) -> None:
        if not self.enabled or self.muted:
            return
        snd = self.sounds.get(name)
        if snd is None:
            return
        if now > 0.0 and now - self._last_played.get(name, -1.0) < cooldown:
            return
        self._last_played[name] = now
        snd.set_volume(self.sfx_volume)
        snd.play()

    def set_rain_ambience(self, active: bool) -> None:
        if not self.enabled:
            return
        rain_snd = self.sounds.get("rain")
        if rain_snd is None:
            return
        if active and not self.muted:
            if self._rain_channel is None or not self._rain_channel.get_busy():
                rain_snd.set_volume(self.ambient_volume)
                self._rain_channel = rain_snd.play(-1)
            else:
                self._rain_channel.set_volume(self.ambient_volume)
        elif self._rain_channel is not None:
            self._rain_channel.stop()
            self._rain_channel = None

    def set_volumes(self, music: Optional[float] = None, sfx: Optional[float] = None, ambient: Optional[float] = None) -> None:
        if music is not None:
            self.music_volume = max(0.0, min(1.0, music))
        if sfx is not None:
            self.sfx_volume = max(0.0, min(1.0, sfx))
        if ambient is not None:
            self.ambient_volume = max(0.0, min(1.0, ambient))
        if self.enabled:
            try:
                pygame.mixer.music.set_volume(0.0 if self.muted else self.music_volume)
            except Exception:
                pass
            if self._rain_channel is not None:
                self._rain_channel.set_volume(0.0 if self.muted else self.ambient_volume)

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        self.set_volumes()
        if self.muted and self._rain_channel is not None:
            self._rain_channel.stop()
        return self.muted
