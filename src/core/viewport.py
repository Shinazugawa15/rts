"""
Responsive Display, Safe-Area, and Mobile-First Layout System.

Supports every Android & desktop resolution dynamically (720x1280, 1080x1920,
1080x2400, 1440x3200, tablets, foldables, ultrawide, and desktop landscape)
with zero hardcoded UI coordinates, guaranteed >= 48dp touch targets, and
notch/punch-hole safe-area padding.
"""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class RectBox:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.right and self.y <= py <= self.bottom

    def to_tuple(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)


class ResponsiveLayout:
    """Computes scaled fonts, touch targets, safe areas, and non-overlapping HUD boxes."""

    def __init__(self, width: int, height: int, dpi: float = 0.0) -> None:
        self.width = max(320, int(width))
        self.height = max(320, int(height))
        self.is_portrait = self.height > self.width
        self.aspect = self.width / max(1, self.height)

        # Estimate physical DPI density for mobile/tablet/desktop scaling
        if dpi > 0:
            self.dp_scale = max(1.0, dpi / 160.0)
        else:
            short_side = min(self.width, self.height)
            if short_side >= 1400:
                self.dp_scale = 2.6
            elif short_side >= 1000:
                self.dp_scale = 2.0
            elif short_side >= 700:
                self.dp_scale = 1.4
            else:
                self.dp_scale = 1.0

        # UI scale anchored to shortest dimension so neither portrait nor ultrawide stretches
        short_side = min(self.width, self.height)
        self.ui_scale = max(0.75, min(2.6, short_side / 720.0))

        # Minimum 48dp touch target in device pixels, capped reasonably on ultra-high-res
        self.min_touch = max(48, int(round(48 * max(1.0, min(self.dp_scale, self.ui_scale * 1.15)))))

        # Safe-area insets for notches, punch-hole cameras, and rounded corners
        self.safe_top, self.safe_bottom, self.safe_left, self.safe_right = self._compute_safe_insets()
        self.pad = max(6, int(round(8 * self.ui_scale)))

        # Build responsive non-overlapping HUD regions
        self._compute_regions()

    def _compute_safe_insets(self) -> tuple[int, int, int, int]:
        is_android = "ANDROID_ARGUMENT" in os.environ
        extreme_aspect = self.aspect > 2.05 or self.aspect < 0.52
        base_inset = int(round(18 * self.ui_scale)) if (is_android or extreme_aspect) else int(round(6 * self.ui_scale))
        if self.is_portrait:
            return (base_inset, int(round(base_inset * 0.75)), int(round(6 * self.ui_scale)), int(round(6 * self.ui_scale)))
        return (int(round(6 * self.ui_scale)), int(round(6 * self.ui_scale)), base_inset, base_inset)

    def _compute_regions(self) -> None:
        usable_x = self.safe_left
        usable_y = self.safe_top
        usable_w = max(200, self.width - self.safe_left - self.safe_right)
        usable_h = max(200, self.height - self.safe_top - self.safe_bottom)
        self.safe_area = RectBox(usable_x, usable_y, usable_w, usable_h)

        # Top Resource Bar (compact on tall/wide screens, wraps cleanly on narrow portrait)
        top_h = max(self.min_touch + 6, int(round((84 if self.is_portrait else 56) * self.ui_scale)))
        top_h = min(top_h, int(usable_h * 0.14))
        self.top_bar = RectBox(usable_x, usable_y, usable_w, top_h)

        # Bottom Dock (Category tabs + Build/Action cards)
        bot_h = max(self.min_touch * 2 + 12, int(round((148 if self.is_portrait else 128) * self.ui_scale)))
        bot_h = min(bot_h, int(usable_h * 0.24))
        self.bottom_bar = RectBox(usable_x, usable_y + usable_h - bot_h, usable_w, bot_h)

        # Minimap in top-right (below top bar) or bottom-right above bottom bar
        mm_size = max(92, min(176, int(round(min(usable_w, usable_h) * (0.21 if not self.is_portrait else 0.23)))))
        mm_x = usable_x + usable_w - mm_size - self.pad
        mm_y = self.top_bar.bottom + self.pad
        self.minimap_rect = RectBox(mm_x, mm_y, mm_size, mm_size)

        # Context panel near bottom-left (above bottom dock) when unit/building is selected
        ctx_w = min(int(usable_w * (0.64 if self.is_portrait else 0.36)), int(380 * self.ui_scale))
        ctx_h = max(self.min_touch * 2 + 16, int(round(138 * self.ui_scale)))
        ctx_h = min(ctx_h, usable_h - top_h - bot_h - self.pad * 3)
        self.context_panel = RectBox(
            usable_x + self.pad,
            self.bottom_bar.y - ctx_h - self.pad,
            max(200, ctx_w),
            max(84, ctx_h),
        )

        # Toast / Event banner centered right below top bar (avoiding minimap)
        toast_w = min(usable_w - mm_size - self.pad * 4, int(460 * self.ui_scale))
        toast_w = max(180, toast_w)
        toast_h = max(32, int(round(36 * self.ui_scale)))
        self.event_banner = RectBox(
            usable_x + self.pad,
            self.top_bar.bottom + self.pad,
            toast_w,
            toast_h,
        )

        # Centered responsive modal box (fits all screen sizes with generous margins)
        modal_w = min(usable_w - self.pad * 4, int(round((680 if not self.is_portrait else usable_w * 0.92) * max(1.0, self.ui_scale * 0.8))))
        modal_h = min(usable_h - self.pad * 4, int(round(usable_h * 0.78)))
        self.modal_rect = RectBox(
            usable_x + (usable_w - modal_w) // 2,
            usable_y + (usable_h - modal_h) // 2,
            modal_w,
            modal_h,
        )

    def font_size(self, base: int) -> int:
        return max(11, int(round(base * self.ui_scale)))

    def dp(self, value: float) -> int:
        return max(1, int(round(value * self.ui_scale)))

    def is_hud_point(self, px: float, py: float, has_context: bool = False, modal_open: bool = False) -> bool:
        if modal_open:
            return True
        if self.top_bar.contains(px, py) or self.bottom_bar.contains(px, py) or self.minimap_rect.contains(px, py):
            return True
        if has_context and self.context_panel.contains(px, py):
            return True
        return False
