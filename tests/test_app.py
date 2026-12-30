"""UI smoke tests use a stub lamp, never LAN discovery or a real device."""

import gc
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lighting import Light, Settings
from yeelight import Yeelight, YeelightError


@unittest.skipUnless(sys.platform in ("win32", "darwin") or os.getenv("DISPLAY"),
                     "A janela precisa de uma tela ou Xvfb")
class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app

        cls.module = app
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.config = Path(cls.directory.name) / "config.json"
        cls.bulb = Mock(spec=Yeelight, ip="127.0.0.1")
        cls.reading = Light(True, 65, 3500)
        discovery = patch("app.connect", return_value=(cls.bulb, cls.reading))
        cls.connect = discovery.start()
        cls.addClassCleanup(discovery.stop)
        # Tk objects collected later, by another test's thread, would block it.
        cls.addClassCleanup(gc.collect)
        cls.window = app.App(cls.config)
        cls.callback_errors = []
        cls.window.report_callback_exception = lambda _, error, tb: cls.callback_errors.append(error)
        cls.addClassCleanup(cls.window.destroy)

    def tearDown(self):
        if self.callback_errors:
            raise self.callback_errors.pop()

    def wait_idle(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.window.update()
            if not self.window.busy and self.window.send_timer is None:
                return
            time.sleep(0.01)
        self.fail("A janela não concluiu a operação")

    def poll(self):
        """Run the next reading now, in place of its timer."""
        self.window._cancel_poll()
        self.window._poll()

    def setUp(self):
        self.wait_idle()
        self.bulb.reset_mock(side_effect=True, return_value=True)
        self.bulb.get_prop.return_value = {"result": ["on", "65", "2", "3500", "", "", ""]}
        self.window._connected((self.bulb, self.reading))
        self.window.update()

    def test_slide_then_step(self):
        window = self.window
        track = window.temp_slider.track
        track.event_generate("<Button-1>", x=0)
        track.event_generate("<B1-Motion>", x=track.winfo_width() - 1)
        self.assertEqual(window.light.ct, 6500)
        self.bulb.set_ct_abx.assert_not_called()
        track.event_generate("<ButtonRelease-1>")
        self.wait_idle()
        self.bulb.set_ct_abx.assert_called_once_with(6500)
        window.minus.invoke()
        window.minus.invoke()
        self.wait_idle()
        self.bulb.set_ct_abx.assert_called_with(6300)
        self.assertEqual(self.bulb.set_ct_abx.call_count, 2)

    def test_colors_power_and_presets(self):
        window = self.window
        window.colors[0x2267FF].invoke()
        self.wait_idle()
        self.bulb.set_rgb.assert_called_once_with(0x2267FF)
        self.assertIn("#2267FF", window.summary.cget("text"))
        self.assertEqual(window.power.cget("text"), "Desligar")
        window.power.invoke()
        self.wait_idle()
        self.bulb.set_power.assert_called_once_with(False)
        self.assertFalse(window.temp_slider.enabled)
        self.assertEqual(window.power.cget("text"), "Ligar")
        self.assertIn("Apagada", window.summary.cget("text"))
        night = Light(True, 10, 1700)
        card = window.cards[night]
        target = window.winfo_containing(card.winfo_rootx() + card.winfo_width() // 2,
                                         card.winfo_rooty() + card.winfo_height() // 2)
        target.event_generate("<Button-1>")
        self.wait_idle()
        self.bulb.set_scene.assert_called_once_with("ct", 1700, 10)
        self.assertTrue(window.cards[night].selected)

    def test_save_apply_and_remove(self):
        window = self.window
        window.save_button.invoke()
        window.update()
        dialog = next(w for w in window.winfo_children()
                      if isinstance(w, self.module.ctk.CTkToplevel))
        entry = next(w for w in dialog.winfo_children() if isinstance(w, self.module.ctk.CTkEntry))
        entry.insert(0, "Escritório")
        buttons = [button for row in dialog.winfo_children() for button in row.winfo_children()
                   if isinstance(button, self.module.ctk.CTkButton)]
        next(w for w in buttons if w.cget("text") == "Salvar").invoke()
        self.assertEqual(Settings(self.config).presets["Escritório"], self.reading)
        window._refreshed(Light(True, 75, 6500))
        window.saved_buttons[0].invoke()
        self.wait_idle()
        self.assertEqual(window.light, self.reading)
        with patch("app.messagebox.askyesno", return_value=True):
            window.delete_preset("Escritório")
        self.assertFalse(Settings(self.config).presets)

    def test_custom_color_and_brightness(self):
        window = self.window
        with patch("app.colorchooser.askcolor", return_value=(None, "#ed54ad")):
            window.picker.invoke()
        track = window.bright_slider.track
        track.event_generate("<Button-1>", x=0)
        track.event_generate("<ButtonRelease-1>")
        self.wait_idle()
        self.assertEqual(window.light.label, "#ED54AD  ·  1%")
        self.bulb.set_scene.assert_called_once_with("color", 0xED54AD, 1)
        self.assertTrue(window._update_presets({"Rosa": window.light}))
        self.assertEqual(Settings(self.config).presets["Rosa"].rgb, 0xED54AD)
        self.assertTrue(window._update_presets({}))

    def test_refresh_respects_an_edit_in_progress(self):
        window = self.window
        window.set_temperature(3000)
        window._refreshed(Light(True, 99, 4100))
        self.wait_idle()
        self.assertEqual(window.light, Light(True, 65, 3000))
        self.bulb.get_prop.return_value = {"result": ["off", "15", "1", "", "255", "", ""]}
        self.poll()
        self.wait_idle()
        self.assertEqual(window.light, Light(False, 15, rgb=255))
        self.assertIn("Apagada", window.summary.cget("text"))

    def test_reject_and_reconnect(self):
        window = self.window
        self.bulb.set_ct_abx.side_effect = YeelightError("unsupported")
        with self.assertLogs(level="ERROR"):
            window.plus.invoke()
            self.wait_idle()
        self.assertEqual(window.light, self.reading)
        self.assertIn("recusado", window.status.cget("text"))
        self.bulb.get_prop.side_effect = TimeoutError()
        with self.assertNoLogs(level="ERROR"):
            self.poll()
            self.wait_idle()
        self.assertEqual(window.light, self.reading)
        with self.assertLogs(level="ERROR"):
            self.poll()
            self.wait_idle()
        self.assertIsNone(window.light)
        self.assertFalse(window.bright_slider.enabled)
        self.assertEqual(window.save_button.cget("state"), "disabled")
        window.rescan.invoke()
        self.wait_idle()
        self.assertEqual(window.light, self.reading)

    def test_refresh_reads_the_same_lamp_without_clearing_the_window(self):
        window = self.window
        self.connect.reset_mock()
        self.bulb.get_prop.return_value = {"result": ["on", "40", "2", "4000", "", "", ""]}
        window.refresh.invoke()
        self.assertEqual(window.light, self.reading)
        self.assertTrue(window.power.winfo_ismapped())
        self.wait_idle()
        self.assertEqual(window.light, Light(True, 40, 4000))
        self.connect.assert_not_called()

    def test_refresh_searches_again_when_the_lamp_does_not_answer(self):
        self.connect.reset_mock()
        self.bulb.get_prop.side_effect = TimeoutError()
        self.window.refresh.invoke()
        self.wait_idle()
        self.connect.assert_called_once_with("127.0.0.1", scan=True)
        self.assertEqual(self.window.light, self.reading)

    def test_failed_command_searches_right_away(self):
        self.connect.reset_mock()
        self.bulb.set_power.side_effect = TimeoutError()
        self.window.power.invoke()
        self.wait_idle()
        self.connect.assert_called_once_with("127.0.0.1", scan=True)
        self.assertEqual(self.window.light, self.reading)

    def test_refresh_during_another_operation_waits_its_turn(self):
        window = self.window
        release = threading.Event()
        self.addCleanup(release.set)
        window._run(release.wait, lambda _: None, self.fail)
        self.bulb.get_prop.return_value = {"result": ["on", "40", "2", "4000", "", "", ""]}
        window.refresh.invoke()
        self.assertTrue(window.refresh_pending)
        self.bulb.get_prop.assert_not_called()
        release.set()
        self.wait_idle()
        self.assertFalse(window.refresh_pending)
        self.assertEqual(window.light, Light(True, 40, 4000))

    def test_refresh_during_an_edit_sends_the_edit_first(self):
        window = self.window
        window.set_temperature(3000)
        window.refresh.invoke()
        self.bulb.get_prop.return_value = {"result": ["on", "65", "2", "3000", "", "", ""]}
        self.wait_idle()
        self.assertEqual([call[0] for call in self.bulb.method_calls], ["set_ct_abx", "get_prop"])
        # An edit undone before it is sent must not leave the refresh waiting.
        window.set_temperature(3100)
        window.refresh.invoke()
        window.set_temperature(3000)
        self.wait_idle()
        self.assertFalse(window.refresh_pending)

    def test_offline_retries_by_itself_and_logs_once(self):
        window = self.window
        self.connect.reset_mock()
        self.connect.side_effect = RuntimeError("not found")
        self.addCleanup(setattr, self.connect, "side_effect", None)
        self.bulb.get_prop.side_effect = TimeoutError()
        with self.assertLogs(level="INFO") as logs:
            window.refresh.invoke()
            self.wait_idle()
            self.assertIsNone(window.light)
            self.assertIsNotNone(window.poll_timer)
            for _ in range(3):
                self.poll()
                self.wait_idle()
            self.connect.assert_called_with("127.0.0.1", scan=False)
            self.assertEqual(len(logs.records), 1)
            self.connect.side_effect = None
            self.poll()
            self.wait_idle()
        self.assertEqual(window.light, self.reading)
        self.assertEqual([record.levelname for record in logs.records], ["ERROR", "INFO"])

    def test_manual_search_is_not_lost_during_an_automatic_one(self):
        window = self.window
        release = threading.Event()
        self.addCleanup(release.set)
        self.connect.reset_mock()

        def search(ip, scan):
            if not scan:
                release.wait(5)
                raise RuntimeError("not found")
            return self.bulb, self.reading

        self.connect.side_effect = search
        self.addCleanup(setattr, self.connect, "side_effect", None)
        with self.assertLogs(level="ERROR"):
            window._lost(TimeoutError())
            self.poll()
            window.rescan.invoke()
            self.assertIn("Procurando", window.status.cget("text"))
            release.set()
            self.wait_idle()
        self.assertEqual(window.light, self.reading)
        self.connect.assert_called_with("127.0.0.1", scan=True)

    def test_keyboard_reaches_the_buttons(self):
        window = self.window
        window.focus_force()
        self.assertEqual(str(window.tk.call("tk_focusNext", window.refresh._w)), window.power._w)
        for key, expected in (("<space>", False), ("<Return>", True)):
            window.power.focus_force()
            window.update()
            self.assertEqual(window.power.cget("border_width"), 2)
            window.power.event_generate(key)
            self.wait_idle()
            self.assertEqual(window.light.power, expected)
        window.refresh._canvas.focus_force()  # What a mouse click does.
        window.update()
        self.assertFalse(window.refresh.focused)
        # Closing a dialog gives the focus back this way, also to icon buttons.
        window.refresh.focus()
        window.update()
        self.assertIs(window.focus_get(), window.refresh)
        window.geometry("600x390")
        window.update()
        window.viewport.yview_moveto(0)
        window.picker.focus_force()
        window.update()
        bottom = window.picker.winfo_rooty() + window.picker.winfo_height()
        self.assertLessEqual(bottom, window.viewport.winfo_rooty() + window.viewport.winfo_height())

    def test_width_does_not_redraw_the_controls(self):
        window = self.window
        window.update()
        width = window.temp_slider.winfo_width()
        resized = []
        window.temp_slider.track.bind("<Configure>", resized.append, add="+")
        window.geometry("1000x640")
        for _ in range(5):
            window.update()
            time.sleep(0.02)
        self.assertEqual(window.winfo_width(), 1000)
        self.assertEqual(window.temp_slider.winfo_width(), width)
        self.assertEqual(resized, [])


if __name__ == "__main__":
    unittest.main()
