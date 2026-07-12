"""Yeelight Control -- janela simples para ligar/desligar e ajustar
o brilho da lâmpada, sem precisar de terminal.

Rodar:
    python app.py

Empacotar em .exe: ver build.ps1.
"""

import json
import os
import threading
import traceback

import customtkinter as ctk

from yeelight import Yeelight, find_bulb

CONFIG_DIR = os.path.join(os.environ.get("APPDATA", "."), "YeelightControl")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
ERROR_LOG_PATH = os.path.join(CONFIG_DIR, "error.log")


def log_exception(context):
    """A --windowed build has no console, so uncaught exceptions in
    background threads would otherwise vanish silently. Persist them."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ERROR_LOG_PATH, "a") as f:
        f.write(f"--- {context} ---\n")
        f.write(traceback.format_exc())
        f.write("\n")


def load_cached_ip():
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f).get("ip")
    except (OSError, json.JSONDecodeError):
        return None


def save_cached_ip(ip):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump({"ip": ip}, f)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Yeelight Control")
        self.geometry("360x320")
        self.resizable(False, False)

        self.bulb = None
        self.power_on = False

        self.status_label = ctk.CTkLabel(self, text="Conectando...")
        self.status_label.pack(pady=(20, 10))

        self.toggle_button = ctk.CTkButton(
            self, text="...", height=48, state="disabled", command=self.on_toggle
        )
        self.toggle_button.pack(pady=10, padx=30, fill="x")

        self.bright_value_label = ctk.CTkLabel(self, text="Brilho: --%")
        self.bright_value_label.pack(pady=(20, 0))

        self.bright_slider = ctk.CTkSlider(
            self, from_=1, to=100, number_of_steps=99, state="disabled",
            command=self.on_slider_move,
        )
        self.bright_slider.pack(pady=10, padx=30, fill="x")

        self.apply_button = ctk.CTkButton(
            self, text="Aplicar brilho", state="disabled", command=self.on_apply_bright
        )
        self.apply_button.pack(pady=10, padx=30, fill="x")

        self.rescan_button = ctk.CTkButton(
            self, text="Procurar lâmpada", fg_color="transparent", border_width=1,
            command=self.start_discovery,
        )
        self.rescan_button.pack(pady=(20, 10), padx=30, fill="x")

        self.start_discovery(use_cache=True)

    # -- discovery --------------------------------------------------

    def start_discovery(self, use_cache=False):
        self._set_controls_enabled(False)
        self.status_label.configure(text="Procurando lâmpada...")
        threading.Thread(target=self._discover_worker, args=(use_cache,), daemon=True).start()

    def _discover_worker(self, use_cache):
        ip = load_cached_ip() if use_cache else None

        if ip and self._probe(ip):
            self.after(0, self._on_connected, ip)
            return

        try:
            found_ip, _ = find_bulb()
        except Exception:
            log_exception("find_bulb")
            self.after(0, self._on_not_found)
            return

        self.after(0, self._on_connected, found_ip)

    def _probe(self, ip):
        try:
            Yeelight(ip).get_prop("power")
            return True
        except Exception:
            return False

    def _on_connected(self, ip):
        save_cached_ip(ip)
        self.bulb = Yeelight(ip)
        self.status_label.configure(text=f"Conectado: {ip}")
        threading.Thread(target=self._refresh_state_worker, daemon=True).start()

    def _on_not_found(self):
        self.status_label.configure(text="Lâmpada não encontrada")
        self._set_controls_enabled(False)

    # -- state sync ---------------------------------------------------

    def _refresh_state_worker(self):
        try:
            props = self.bulb.get_prop("power", "bright")["result"]
        except Exception:
            log_exception("refresh_state")
            self.after(0, self._on_not_found)
            return
        power, bright = props[0], int(props[1])
        self.after(0, self._apply_state, power == "on", bright)

    def _apply_state(self, power_on, bright):
        self.power_on = power_on
        self._update_toggle_label()
        self.bright_slider.set(bright)
        self.bright_value_label.configure(text=f"Brilho: {bright}%")
        self._set_controls_enabled(True)

    def _update_toggle_label(self):
        self.toggle_button.configure(text="Desligar" if self.power_on else "Ligar")

    def _set_controls_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.toggle_button.configure(state=state)
        self.bright_slider.configure(state=state)
        self.apply_button.configure(state=state)

    # -- actions ------------------------------------------------------

    def on_toggle(self):
        self._set_controls_enabled(False)
        threading.Thread(target=self._toggle_worker, daemon=True).start()

    def _toggle_worker(self):
        try:
            self.bulb.set_power(not self.power_on)
        except Exception:
            log_exception("toggle")
            self.after(0, self._on_not_found)
            return
        self.after(0, self._toggle_done)

    def _toggle_done(self):
        self.power_on = not self.power_on
        self._update_toggle_label()
        self._set_controls_enabled(True)

    def on_slider_move(self, value):
        self.bright_value_label.configure(text=f"Brilho: {int(value)}%")

    def on_apply_bright(self):
        value = int(self.bright_slider.get())
        self._set_controls_enabled(False)
        threading.Thread(target=self._apply_bright_worker, args=(value,), daemon=True).start()

    def _apply_bright_worker(self, value):
        try:
            self.bulb.set_bright(value)
        except Exception:
            log_exception("apply_bright")
            self.after(0, self._on_not_found)
            return
        self.after(0, self._set_controls_enabled, True)


if __name__ == "__main__":
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    App().mainloop()
