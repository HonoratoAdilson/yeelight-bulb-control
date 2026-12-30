"""Scalable artwork for the bulb, temperature track and small control icons."""

import colorsys
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from lighting import MIN_CT, MAX_CT


ICON = Path(__file__).resolve().parent / "assets" / "yeelight.ico"
with Image.open(ICON) as source:
    BULB = source.convert("RGBA")

# The white slider and preview use the same visual references at each stop.
WHITES = (
    (MIN_CT, (255, 156, 26)),
    (2700, (255, 210, 141)),
    (3500, (255, 233, 197)),
    (4200, (250, 247, 239)),
    (5000, (212, 235, 255)),
    (MAX_CT, (99, 179, 255)),
)


def white_color(ct):
    for (lo, left), (hi, right) in zip(WHITES, WHITES[1:]):
        if ct <= hi:
            return tuple(round(a + (b - a) * (ct - lo) / (hi - lo))
                         for a, b in zip(left, right))
    return WHITES[-1][1]


def swatch(light):
    if light.rgb is not None:
        return f"#{light.rgb:06X}"
    return "#%02X%02X%02X" % white_color(light.ct)


# Precompute a soft halo. Pillow's radial gradient reaches white at the
# corners, so stop the falloff at the radius of the inscribed circle.
HALO = Image.radial_gradient("L").point(
    lambda v: 255 * max(0, 1 - v / 180) ** 1.4
).resize((308, 284))


def preview(light):
    """Re-light the diffuser of the 256px icon, keeping the metal base intact."""
    result = Image.new("RGBA", (308, 292))
    bulb = BULB.copy()
    dome = bulb.crop((0, 0, 256, 102))
    if light and light.power:
        white = light.rgb is None
        color = white_color(light.ct) if white else light.rgb.to_bytes(3, "big")
        intensity = math.sqrt(light.bright / 100)
        level = 0.55 + 0.45 * intensity
        edge = tuple(min(255, round(c * level * f)) for c, f in
                     zip(color, (1.1, 0.94, 0.83) if white else (0.94,) * 3))
        highlight = 0.67 if white else 0.24
        center = tuple(round((c + (255 - c) * highlight) * (level + 0.06))
                       for c in color)
        center = tuple(min(255, c) for c in center)
        halo = Image.new("RGBA", HALO.size, edge)
        halo.putalpha(HALO.point(lambda v: v * intensity * 0.76))
        result.alpha_composite(halo, (0, -62))
    else:
        edge, center = (62, 67, 76), (145, 151, 160)
    glass = ImageOps.colorize(dome.convert("L"), edge, center, blackpoint=192, whitepoint=250)
    bulb.paste(glass, (0, 0))
    bulb.putalpha(BULB.getchannel("A") if light else BULB.getchannel("A").point(lambda a: a * 0.55))
    result.alpha_composite(bulb, (26, 18))
    return result


@lru_cache(maxsize=32)
def glyph(name, color):
    """Draw the small line icons at high resolution for scaling on Windows."""
    image = Image.new("RGBA", (96, 96))
    draw = ImageDraw.Draw(image)

    def line(*points):
        draw.line(points, fill=color, width=7, joint="curve")
        for x, y in (points[0], points[-1]):
            draw.ellipse((x-3, y-3, x+3, y+3), fill=color)

    if name == "temperature":
        draw.rounded_rectangle((34, 5, 62, 73), radius=14, outline=color, width=7)
        draw.ellipse((25, 45, 71, 91), fill=(0, 0, 0, 0), outline=color, width=7)
        draw.rectangle((41, 39, 55, 57), fill=(0, 0, 0, 0))
        line((48, 33), (48, 67))
        draw.ellipse((38, 58, 58, 78), fill=color)
    elif name in ("wifi", "offline"):
        for radius in (23, 43, 63):
            draw.arc((48-radius, 80-radius, 48+radius, 80+radius), 225, 315, fill=color, width=9)
        draw.ellipse((42, 74, 54, 86), fill=color)
        if name == "offline":
            line((13, 12), (83, 84))
    elif name == "power":
        draw.arc((14, 18, 82, 86), 306, 234, fill=color, width=9)
        line((48, 8), (48, 46))
    elif name == "refresh":
        draw.arc((13, 13, 83, 83), 5, 314, fill=color, width=8)
        line((50, 26), (76, 26), (76, 2))
    elif name == "Noite":
        draw.arc((9, 9, 87, 87), 11, 259, fill=color, width=7)
        draw.arc((35, -7, 103, 61), 64, 206, fill=color, width=7)
    elif name == "Relaxar":
        draw.rounded_rectangle((15, 19, 81, 65), radius=12, outline=color, width=7)
        draw.rounded_rectangle((4, 41, 92, 75), radius=10, fill=(0, 0, 0, 0), outline=color, width=7)
        draw.rectangle((21, 40, 75, 52), fill=(0, 0, 0, 0))
        line((21, 46), (21, 58), (75, 58), (75, 46))
        for x in (16, 80):
            line((x, 74), (x, 83))
    elif name == "Leitura":
        for side in (-1, 1):
            line((48, 24), (48+18*side, 16), (48+39*side, 16), (48+39*side, 72),
                 (48+18*side, 72), (48, 80), (48, 24))
    elif name in ("Foco", "Fria"):
        sun = name == "Foco"
        if sun:
            draw.ellipse((24, 24, 72, 72), outline=color, width=7)
        for n in range(8 if sun else 6):
            angle = n * math.pi / (4 if sun else 3)

            def point(radius, offset=0):
                return (48 + radius * math.sin(angle+offset), 48 + radius * math.cos(angle+offset))

            line(point(35 if sun else 0), point(44))
            if not sun:
                line(point(38, -0.3), point(25), point(38, 0.3))
    elif name == "picker":
        for angle in range(360):
            rgb = tuple(round(v * 255) for v in colorsys.hsv_to_rgb(angle / 360, 0.86, 1))
            draw.pieslice((1, 1, 94, 94), angle - 62, angle - 60, fill=rgb)
        line((23, 73), (28, 58), (60, 26), (70, 36), (38, 68), (23, 73))
        line((46, 31), (65, 50))
        draw.ellipse((56, 22, 74, 40), fill=color)
    elif name == "check":
        line((14, 51), (37, 73), (82, 25))
    elif name == "plus":
        line((10, 48), (86, 48))
        line((48, 10), (48, 86))
    elif name == "sample":
        draw.rounded_rectangle((4, 4, 92, 92), 22, fill=color, outline="#747984", width=3)
    return image
