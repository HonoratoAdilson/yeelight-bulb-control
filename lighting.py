"""Light settings shared by the device, the preview and saved presets."""

import colorsys
import json
from dataclasses import dataclass
from pathlib import Path

from yeelight import YEELIGHT_PORT, Yeelight, find_bulb


MIN_CT = 1700
MAX_CT = 6500
DEFAULT_CT = 3500
PRESETS = (
    ("Noite", MIN_CT, 10),
    ("Relaxar", 2700, 35),
    ("Leitura", DEFAULT_CT, 65),
    ("Foco", 5000, 90),
    ("Fria", MAX_CT, 100),
)
COLORS = (0xFF302C, 0xFF8500, 0xFFEE00, 0x00DA65, 0x00DEEF, 0x2267FF, 0xA53AFF)


@dataclass(frozen=True)
class Light:
    power: bool
    bright: int
    ct: int = DEFAULT_CT
    # None means white light. In color mode ct is the previous white setting.
    rgb: int | None = None

    def __post_init__(self):
        if type(self.bright) is not int or not 1 <= self.bright <= 100:
            raise ValueError("Brilho inválido")
        if type(self.ct) is not int or not MIN_CT <= self.ct <= MAX_CT:
            raise ValueError("Temperatura inválida")
        if self.rgb is not None and (type(self.rgb) is not int or not 0 <= self.rgb <= 0xFFFFFF):
            raise ValueError("Cor inválida")

    @property
    def label(self):
        tone = f"{self.ct} K" if self.rgb is None else f"#{self.rgb:06X}"
        return f"{tone}  ·  {self.bright}%"

    def preset(self):
        tone = {"ct": self.ct} if self.rgb is None else {"rgb": self.rgb}
        return {"bright": self.bright, **tone}

    @classmethod
    def read(cls, bulb):
        reply = bulb.get_prop("power", "bright", "color_mode", "ct", "rgb", "hue", "sat")
        power, bright, mode, ct, rgb, hue, sat = reply["result"]
        if power not in ("on", "off"):
            raise ValueError("Estado de energia inválido")
        color = None
        if str(mode) == "1":
            color = int(rgb)
        elif str(mode) == "3":
            # Yeelight keeps the previous RGB value when HSV is active.
            channels = colorsys.hsv_to_rgb(int(hue) / 360, int(sat) / 100, 1)
            color = int.from_bytes(bytes(round(c * 255) for c in channels), "big")
        # Some firmware leaves the inactive property blank or zero.
        if color is not None and ct in (None, "", 0, "0"):
            ct = DEFAULT_CT
        return cls(power == "on", int(bright), int(ct), color)

    def apply(self, bulb, previous):
        """Use a single command, even if several controls changed together."""
        if not self.power:
            bulb.set_power(False)
            return
        tone_changed = self.rgb != previous.rgb or (
            self.rgb is None and self.ct != previous.ct
        )
        brightness_changed = self.bright != previous.bright
        if not previous.power and not (tone_changed or brightness_changed):
            bulb.set_power(True)
        elif not previous.power or (tone_changed and brightness_changed):
            if self.rgb is None:
                bulb.set_scene("ct", self.ct, self.bright)
            else:
                bulb.set_scene("color", self.rgb, self.bright)
        elif tone_changed:
            if self.rgb is None:
                bulb.set_ct_abx(self.ct)
            else:
                bulb.set_rgb(self.rgb)
        elif brightness_changed:
            bulb.set_bright(self.bright)


def connect(cached_ip=None, scan=True):
    def read(address):
        bulb = Yeelight(*address)
        return bulb, Light.read(bulb)

    cached = (cached_ip, YEELIGHT_PORT) if cached_ip else None
    return find_bulb(cached=cached, scan=scan, probe=read)


class Settings:
    """Keep the existing IP cache and named presets in one local JSON file."""

    def __init__(self, path: Path):
        self.path = path
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.data = data if isinstance(data, dict) else {}
        ip = self.data.get("ip")
        self.ip = ip if isinstance(ip, str) else None
        self.presets = {}
        saved = self.data.get("presets")
        if isinstance(saved, dict):
            for name, values in saved.items():
                if not name.strip() or not isinstance(values, dict):
                    continue
                if set(values) not in ({"bright", "ct"}, {"bright", "rgb"}) or None in values.values():
                    continue
                try:
                    self.presets[name] = Light(power=True, **values)
                except (TypeError, ValueError):
                    continue

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        presets = {name: light.preset() for name, light in self.presets.items()}
        data = dict(self.data, ip=self.ip, presets=presets)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)
