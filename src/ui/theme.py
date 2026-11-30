"""Medieval stone-and-gold UI theme, scaled typography, and beveled panel helpers."""

import pygame


class UITheme:
    BG_DARK = (18, 22, 30, 232)
    BG_PANEL = (28, 33, 44, 240)
    BG_CARD = (38, 45, 58, 245)
    BG_CARD_ACTIVE = (62, 86, 124, 250)
    BG_CARD_DISABLED = (32, 34, 40, 195)
    BORDER_GOLD = (204, 166, 78)
    BORDER_STONE = (94, 102, 118)
    TEXT_PRIMARY = (242, 236, 222)
    TEXT_MUTED = (176, 182, 196)
    TEXT_GOLD = (246, 206, 94)
    TEXT_GREEN = (116, 224, 134)
    TEXT_RED = (238, 96, 92)
    ACCENT_BLUE = (74, 146, 224)

    def __init__(self) -> None:
        self._font_cache: dict[tuple[int, bool], pygame.font.Font] = {}

    def font(self, size: int, bold: bool = False) -> pygame.font.Font:
        key = (max(10, int(size)), bold)
        f = self._font_cache.get(key)
        if f is None:
            f = pygame.font.SysFont("dejavusans,arial,sans", key[0], bold=bold)
            self._font_cache[key] = f
        return f

    @staticmethod
    def draw_panel(screen: pygame.Surface, rect: pygame.Rect, fill=BG_PANEL, border=BORDER_GOLD, radius: int = 8) -> None:
        surf = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        pygame.draw.rect(surf, fill, (0, 0, rect.w, rect.h), border_radius=radius)
        pygame.draw.rect(surf, border, (0, 0, rect.w, rect.h), width=2, border_radius=radius)
        screen.blit(surf, rect.topleft)

    def draw_text(
        self,
        screen: pygame.Surface,
        text: str,
        x: int,
        y: int,
        size: int,
        color=TEXT_PRIMARY,
        bold: bool = False,
        center: bool = False,
        shadow: bool = True,
    ) -> pygame.Rect:
        f = self.font(size, bold)
        if shadow:
            sh = f.render(text, True, (10, 10, 14))
            sh_rect = sh.get_rect(center=(x + 1, y + 1)) if center else sh.get_rect(topleft=(x + 1, y + 1))
            screen.blit(sh, sh_rect)
        img = f.render(text, True, color)
        rect = img.get_rect(center=(x, y)) if center else img.get_rect(topleft=(x, y))
        screen.blit(img, rect)
        return rect
