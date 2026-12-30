import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from lighting import MAX_CT, MIN_CT, PRESETS, Light, Settings
from yeelight import Yeelight


class LightTests(unittest.TestCase):
    def setUp(self):
        self.bulb = Mock(spec=Yeelight)
        self.white = Light(True, 65, 3500)
        self.red = Light(True, 65, 3500, 0xFF0000)

    def test_read_uses_active_mode_only(self):
        for mode, rgb in [("1", 0xFF0000), ("2", None), ("3", 0x00FF00)]:
            with self.subTest(mode=mode):
                self.bulb.get_prop.return_value = {
                    "result": ["off", "55", mode, "3000", "16711680", "120", "100"]
                }
                self.assertEqual(Light.read(self.bulb), Light(False, 55, 3000, rgb))
        self.bulb.get_prop.assert_called_with(
            "power", "bright", "color_mode", "ct", "rgb", "hue", "sat"
        )

    def test_switch_modes_even_when_last_temperature_matches(self):
        self.white.apply(self.bulb, self.red)
        self.bulb.set_ct_abx.assert_called_once_with(3500)
        self.red.apply(self.bulb, self.white)
        self.bulb.set_rgb.assert_called_once_with(0xFF0000)

    def test_brightness_does_not_switch_modes(self):
        replace(self.red, bright=1).apply(self.bulb, self.red)
        self.bulb.set_bright.assert_called_once_with(1)
        self.assertEqual(len(self.bulb.method_calls), 1)

    def test_power_does_not_reset_tone(self):
        off = replace(self.red, power=False)
        off.apply(self.bulb, self.red)
        self.bulb.set_power.assert_called_once_with(False)
        self.red.apply(self.bulb, off)
        self.bulb.set_power.assert_called_with(True)
        self.assertEqual(len(self.bulb.method_calls), 2)

    def test_apply_multiple_settings_in_one_request(self):
        replace(self.white, bright=10, ct=MIN_CT).apply(self.bulb, self.red)
        self.bulb.set_scene.assert_called_once_with("ct", MIN_CT, 10)
        self.red.apply(self.bulb, replace(self.white, power=False))
        self.bulb.set_scene.assert_called_with("color", 0xFF0000, 65)
        self.assertEqual(len(self.bulb.method_calls), 2)

    def test_valid_range_and_presets(self):
        self.assertEqual([ct for _, ct, _ in PRESETS], [MIN_CT, 2700, 3500, 5000, MAX_CT])
        for _, ct, bright in PRESETS:
            self.assertEqual(Light(True, bright, ct).preset(), {"ct": ct, "bright": bright})
        for args in [dict(ct=1699), dict(ct=6501), dict(rgb=-1), dict(rgb=0x1000000),
                     dict(bright=0), dict(bright=101), dict(bright=True)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                replace(self.white, **args)

class SettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "config.json"

    def test_existing_ip_and_presets_survive_changes(self):
        self.path.write_text('{"ip":"127.0.0.1","other":true}', encoding="utf-8")
        config = Settings(self.path)
        config.presets["Manhã"] = Light(True, 72, 4500)
        config.presets["Azul"] = Light(True, 25, rgb=0x3366FF)
        config.save()
        restored = Settings(self.path)
        self.assertEqual(restored.ip, "127.0.0.1")
        self.assertEqual(restored.presets, config.presets)
        restored.ip = "127.0.0.2"
        del restored.presets["Manhã"]
        restored.save()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["ip"], "127.0.0.2")
        self.assertTrue(data["other"])
        self.assertEqual(data["presets"], {"Azul": {"bright": 25, "rgb": 0x3366FF}})

    def test_invalid_settings_do_not_break_startup(self):
        self.path.write_text("{")
        self.assertEqual(Settings(self.path).presets, {})
        self.path.write_text(json.dumps({"presets": {
            "Bad": {"bright": 1, "rgb": -1},
            "Missing": {"bright": 1},
            "Both": {"bright": 1, "ct": 2000, "rgb": 255},
            "Good": {"bright": 1, "ct": 1700},
        }}))
        self.assertEqual(Settings(self.path).presets, {"Good": Light(True, 1, 1700)})


if __name__ == "__main__":
    unittest.main()
