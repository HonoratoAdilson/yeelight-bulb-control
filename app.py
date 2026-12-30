"""Yeelight Control — run with python app.py or package with build.ps1."""

import logging
import logging.handlers
import os
import queue
import sys
import threading
from dataclasses import replace
from pathlib import Path
from tkinter import colorchooser, messagebox

import customtkinter as ctk
from PIL import ImageTk

from artwork import BULB, ICON, preview, swatch
from controls import (
    ACCENT, BG, BLUE, BORDER, CONTENT, DIM, GREEN, HOVER, MUTED, PANEL, TEXT,
    Button, PresetCard, Slider, font, icon,
)
from lighting import COLORS, MAX_CT, MIN_CT, PRESETS, Light, Settings, connect
from yeelight import YeelightError


CONFIG_DIR = Path(os.environ.get("APPDATA", ".")) / "YeelightControl"
CONFIG_PATH = CONFIG_DIR / "config.json"


def label(parent, text, size=15, bold=False, color=TEXT, **options):
    return ctk.CTkLabel(parent, text=text, font=font(size, bold), text_color=color, **options)


def row(parent):
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    frame.pack(fill="x")
    return frame


def divider(parent, **options):
    ctk.CTkFrame(parent, width=CONTENT, height=2, corner_radius=0, fg_color="#31343b").pack(**options)


def set_enabled(button, enabled):
    state = "normal" if enabled else "disabled"
    if button.cget("state") != state:
        button.configure(state=state)


class App(ctk.CTk):
    def __init__(self, config_path=CONFIG_PATH):
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=BG)
        self.title("Yeelight Control")
        if sys.platform == "win32":
            self.iconbitmap(str(ICON))
        else:
            self.iconphoto(True, ImageTk.PhotoImage(BULB))
        self.minsize(600, 390)
        self.settings = Settings(config_path)
        self.bulb = None
        self.light = self.confirmed = None
        self.displayed = None
        self.connection_status = None
        self.busy = False
        self.refresh_pending = False
        self.read_failures = 0
        self.offline = False
        self.results = queue.SimpleQueue()
        self.poll_timer = self.send_timer = self.refresh_timer = None
        self._header()
        self._controls()
        self._saved_presets()
        scale = ctk.ScalingTracker.get_window_scaling(self)
        available = round(self.winfo_screenheight() / scale) - 90
        height = 590 + min(3, len(self.settings.presets)) * 50
        self.geometry(f"600x{max(390, min(height, available))}")
        self.bind("<FocusIn>", self._reveal, add="+")
        self._search()

    def _header(self):
        column = ctk.CTkFrame(self, fg_color="transparent")
        column.pack()
        head = row(column)
        self.bulb_icon = label(head, "", width=154, height=146)
        self.bulb_icon.pack(side="left")
        info = ctk.CTkFrame(head, fg_color="transparent")
        info.pack(side="left")
        label(info, "Yeelight Color", 24, True).pack(anchor="w")
        connection = row(info)
        self.status = label(connection, "", 16, compound="left")
        self.status.pack(side="left")
        self.refresh = Button(
            connection, text="", image=icon("refresh", 16, MUTED), width=28,
            fg_color="transparent", hover_color=HOVER, command=self.refresh_lamp,
        )
        self.refresh.pack(side="left", padx=4)
        summary = row(info)
        self.sample = ctk.CTkFrame(summary, width=18, height=18, corner_radius=5,
                                   border_width=1, border_color=BORDER)
        self.sample.pack(side="left", padx=(0, 9))
        self.summary = label(summary, "", 17)
        self.summary.pack(side="left")
        self.power = Button(
            head, text="", width=122, height=40, font=font(16, True), border_spacing=8,
            command=lambda: self.adjust(power=not self.light.power),
        )
        self.rescan = Button(head, text="Procurar lâmpada", width=150, height=34,
                             font=font(14), command=self.refresh_lamp)
        divider(column, padx=24)

    def _controls(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=BG, corner_radius=0,
                                        scrollbar_button_color=BG)
        scroll.pack(fill="both", expand=True)
        self.viewport = scroll.master
        scrollbar_visible = None

        def update_scrollbar():
            nonlocal scrollbar_visible
            needed = scroll.winfo_height() > self.viewport.winfo_height()
            if scrollbar_visible != needed:
                scrollbar_visible = needed
                scroll.configure(scrollbar_button_color=BORDER if needed else BG,
                                 scrollbar_button_hover_color=DIM if needed else BG)

        for widget in (scroll, self.viewport):
            widget.bind("<Configure>", lambda _: self.after_idle(update_scrollbar), add="+")
        self.body = body = ctk.CTkFrame(scroll, fg_color="transparent")
        body.pack(padx=(24, 7), pady=(16, 18))
        temperature = row(body)
        label(temperature, "  Temperatura", 19, True,
              image=icon("temperature", 23), compound="left").pack(side="left")

        def step_button(text, delta):
            button = Button(
                temperature, text=text, width=34, height=34, font=font(22), fg_color=PANEL,
                hover_color=HOVER, border_color=DIM, border_width=1, text_color=TEXT,
                command=lambda: self.set_temperature(self.light.ct + delta),
            )
            button.pack(side="right")
            return button

        self.plus = step_button("+", 100)
        self.temp_value = label(temperature, "", 23, True, width=126)
        self.temp_value.pack(side="right")
        self.minus = step_button("−", -100)
        self.temp_slider = Slider(body, self.set_temperature, temperature=True)
        self.temp_slider.pack(fill="x", pady=(9, 0))
        limits = row(body)
        label(limits, f"{MIN_CT} K · Quente", 13, color=MUTED, height=20).pack(side="left")
        label(limits, f"Fria · {MAX_CT} K", 13, color=MUTED, height=20).pack(side="right")
        brightness = row(body)
        label(brightness, "  Brilho", 18, True, image=icon("Foco", 22),
              compound="left").pack(side="left", pady=(16, 0))
        self.bright_value = label(brightness, "", 18, True)
        self.bright_value.pack(side="right", pady=(16, 0))
        self.bright_slider = Slider(body, lambda value: self.adjust(bright=value))
        self.bright_slider.pack(fill="x", pady=(4, 14))
        divider(body, pady=(0, 16))

        presets = row(body)
        label(presets, "Presets", 20, True).pack(side="left")
        self.save_button = Button(
            presets, text="Salvar preset", image=icon("plus", 18, BLUE), font=font(14, True), text_color=BLUE,
            height=34, width=155, fg_color=PANEL, border_width=1, border_color=BLUE,
            hover_color=HOVER, command=self.save_dialog,
        )
        self.save_button.pack(side="right")
        cards = row(body)
        self.cards = {}
        for column, (name, ct, bright) in enumerate(PRESETS):
            preset = Light(True, bright, ct)
            card = PresetCard(cards, name, ct, lambda value=preset: self.apply_preset(value))
            card.grid(row=0, column=column, sticky="ew", pady=(12, 18),
                      padx=(0 if column == 0 else 8, 0))
            cards.columnconfigure(column, weight=1, uniform="preset")
            self.cards[preset] = card

        colors = row(body)
        label(colors, "Cores", 17, True).pack(side="left", padx=(0, 12))
        self.colors = {}
        for rgb in COLORS:
            button = Button(
                colors, text="", width=36, height=36, corner_radius=18,
                border_width=3, border_color=BG, focus_color=BLUE, fg_color=f"#{rgb:06X}",
                hover_color=f"#{rgb | 0x444444:06X}",
                command=lambda value=rgb: self.adjust(power=True, rgb=value),
            )
            button.pack(side="left", padx=3)
            self.colors[rgb] = button
        self.picker = Button(
            colors, width=38, height=38, text="", image=icon("picker", 34),
            fg_color="transparent", hover_color=HOVER, command=self.choose_color,
        )
        self.picker.pack(side="left", padx=3)
        self.custom = ctk.CTkFrame(body, height=1, fg_color="transparent")
        self.custom.pack(fill="x")

    def _saved_presets(self):
        for child in self.custom.winfo_children():
            child.destroy()
        self.saved_buttons = []
        for name, preset in self.settings.presets.items():
            line = row(self.custom)
            remove = Button(
                line, text="Excluir", font=font(13), fg_color="transparent",
                text_color=MUTED, hover_color=HOVER, width=62, height=34,
                command=lambda key=name: self.delete_preset(key),
            )
            remove.pack(side="right", pady=(12, 0), padx=(8, 0))
            button = Button(
                line, text=f"{name}   ·   {preset.label}", font=font(14), anchor="w",
                image=icon("sample", 20, swatch(preset)), border_spacing=10,
                fg_color=PANEL, hover_color=HOVER, text_color=TEXT, height=38,
                state="normal" if self.light else "disabled",
                command=lambda value=preset: self.apply_preset(value),
            )
            button.pack(fill="x", pady=(12, 0))
            self.saved_buttons.append(button)

    def _show_connection(self, connected, on, message):
        color = GREEN if connected else MUTED
        if message:
            color = "#ffbd70"
        status = message or ("Conectada" if connected else "Sem conexão")
        self.status.configure(text="  " + status, text_color=color,
                              image=icon("wifi" if connected else "offline", 20, color))
        if connected:
            self.rescan.pack_forget()
            self.refresh.pack(side="left", padx=4)
            self.power.pack(side="right", padx=(12, 24))
            # The button names the action. The bulb and the summary show the state.
            look = (PANEL, HOVER, 1) if on else (ACCENT, "#0671c9", 0)
            self.power.configure(text="Desligar" if on else "Ligar", image=icon("power", 20),
                                 **dict(zip(("fg_color", "hover_color", "border_width"), look)))
        else:
            self.refresh.pack_forget()
            self.power.pack_forget()
            self.rescan.pack(side="right", padx=(8, 24))
            set_enabled(self.rescan, not self.busy)
        for button in (self.save_button, self.picker, *self.saved_buttons, *self.colors.values()):
            set_enabled(button, connected)

    def _render(self, message=None):
        light = self.light
        if self.displayed == (light, message):
            return
        connected = light is not None
        on = connected and light.power
        # A slider drag should not redraw the switch and connection controls.
        if self.connection_status != (connected, on, message):
            self._show_connection(connected, on, message)
            self.connection_status = (connected, on, message)
        self.displayed = (light, message)
        self.bulb_icon.configure(image=ctk.CTkImage(preview(light), size=(154, 146)))
        state = light.label if connected else "—"
        self.summary.configure(text=state if on or not connected else f"Apagada  ·  {state}",
                               text_color=TEXT if on else MUTED)
        self.sample.configure(fg_color=swatch(light) if connected else BORDER)
        white = connected and light.rgb is None
        self.temp_value.configure(text=f"{light.ct} K" if white else "— K",
                                  text_color=TEXT if white and on else DIM)
        set_enabled(self.plus, on and (not white or light.ct < MAX_CT))
        set_enabled(self.minus, on and (not white or light.ct > MIN_CT))
        self.temp_slider.show(light.ct if white else None, on)
        self.bright_value.configure(text=f"{light.bright}%" if connected else "—%",
                                    text_color=TEXT if on else DIM)
        self.bright_slider.show(light.bright if connected else None, on)
        for preset, card in self.cards.items():
            card.show(light == preset, connected)
        for rgb, button in self.colors.items():
            border = TEXT if connected and light.rgb == rgb else BG
            if button.cget("border_color") != border:
                button.configure(border_color=border)

    # At most one operation uses the lamp at a time. Only the main loop touches Tk.
    def _run(self, operation, done, failed):
        self.busy = True
        self._cancel_poll()

        def worker():
            try:
                self.results.put((operation(), None))
            except Exception as error:
                self.results.put((None, error))

        def finish():
            try:
                result, error = self.results.get_nowait()
            except queue.Empty:
                self.after(35, finish)
                return
            self.busy = False
            if error is None:
                done(result)
            else:
                failed(error)
            if not self.busy:
                self._next()

        threading.Thread(target=worker, daemon=True).start()
        self.after(35, finish)

    def _cancel_poll(self):
        if self.poll_timer is not None:
            self.after_cancel(self.poll_timer)
            self.poll_timer = None

    def _next(self):
        """Serve a refresh requested meanwhile, or wait for the next reading."""
        if self.refresh_pending and self.send_timer is None:
            self.refresh_lamp()
            return
        self._cancel_poll()
        delay = 8000 if self.light is None else 1000 if self.read_failures else 4000
        self.poll_timer = self.after(delay, self._poll)

    def refresh_lamp(self):
        """Read the current lamp again. Search only if it does not answer."""
        self.refresh_pending = self.busy or self.send_timer is not None
        if self.light is not None:
            self._mark_refresh()
        elif self.refresh_pending:
            self._render("Procurando…")
        if self.refresh_pending:
            return
        if self.light is None:
            self._search()
        else:
            self._run(lambda: Light.read(self.bulb), self._refreshed, lambda _: self._search())

    def _mark_refresh(self):
        # A reading takes milliseconds, so keep the icon lit long enough to be seen.
        if self.refresh_timer is not None:
            self.after_cancel(self.refresh_timer)
        else:
            self.refresh.configure(image=icon("refresh", 16, BLUE))

        def restore():
            self.refresh_timer = None
            self.refresh.configure(image=icon("refresh", 16, MUTED))

        self.refresh_timer = self.after(500, restore)

    def _search(self, automatic=False):
        """Automatic retries skip the port scan, to avoid probing the whole network."""
        ip = self.settings.ip
        self._disconnect()
        self._run(lambda: connect(ip, scan=not automatic), self._connected, self._lost)
        if not automatic:
            self._render("Procurando…")

    def _disconnect(self):
        if self.send_timer is not None:
            self.after_cancel(self.send_timer)
            self.send_timer = None
        self.light = self.confirmed = None
        self.read_failures = 0

    def _lost(self, error):
        # Only the change is logged: the lamp may stay without power for days.
        if not self.offline:
            self.offline = True
            logging.error("Lâmpada sem conexão", exc_info=error)
        self._disconnect()
        self._render()

    def _connected(self, result):
        self.bulb, self.light = result
        self.confirmed = self.light
        self.refresh_pending = False
        if self.offline:
            self.offline = False
            logging.info("Lâmpada conectada novamente")
        if self.settings.ip != self.bulb.ip:
            self.settings.ip = self.bulb.ip
            try:
                self.settings.save()
            except OSError:
                logging.exception("Não foi possível salvar o IP")
        self._render()

    def _poll(self):
        self.poll_timer = None
        if self.light is None:
            self._search(automatic=True)
        elif self.send_timer is None and not self.dragging:
            self._run(lambda: Light.read(self.bulb), self._refreshed, self._read_failed)
        else:
            self.poll_timer = self.after(1000, self._poll)

    def _refreshed(self, light):
        self.read_failures = 0
        if self.send_timer is None and not self.dragging:
            self.light = self.confirmed = light
            self._render()

    def _read_failed(self, error):
        # A single miss is common on Wi-Fi. Only a second one in a row disconnects.
        self.read_failures += 1
        if self.read_failures > 1:
            self._lost(error)

    @property
    def dragging(self):
        return self.temp_slider.dragging or self.bright_slider.dragging

    def adjust(self, **changes):
        if self.light is None:
            return
        target = replace(self.light, **changes)
        if target == self.light:
            return
        self.light = target
        self._render()
        if self.send_timer is not None:
            self.after_cancel(self.send_timer)
        self.send_timer = self.after(160, self._send)

    def _send(self):
        if self.busy or self.dragging:
            self.send_timer = self.after(70, self._send)
            return
        self.send_timer = None
        target, previous = self.light, self.confirmed
        if target == previous:
            self._next()
            return

        def sent(_):
            self.confirmed = target
            self.read_failures = 0

        def rejected(error):
            if not isinstance(error, YeelightError):
                self._search()
                return
            logging.error("Comando recusado", exc_info=error)
            if self.send_timer is not None:
                self.after_cancel(self.send_timer)
                self.send_timer = None
            self.light = self.confirmed
            self._render("Comando recusado")

        self._run(lambda: target.apply(self.bulb, previous), sent, rejected)

    def _reveal(self, event):
        """Scroll to a control focused with the keyboard outside the visible area."""
        body, target = self.body, event.widget
        if not str(target).startswith(f"{body}."):
            return
        top = target.winfo_rooty() - body.winfo_rooty()
        bottom = top + target.winfo_height()
        view = self.viewport.canvasy(0) - body.winfo_y()
        visible = self.viewport.winfo_height()
        if top < view or bottom > view + visible:
            offset = top - 12 if top < view else bottom - visible + 12
            total = body.master.winfo_height()
            self.viewport.yview_moveto(max(0, offset + body.winfo_y()) / total)

    def set_temperature(self, ct):
        self.adjust(ct=max(MIN_CT, min(MAX_CT, ct)), rgb=None)

    def choose_color(self):
        _, color = colorchooser.askcolor(parent=self, title="Escolher cor", color=swatch(self.light))
        if color:
            self.adjust(power=True, rgb=int(color[1:], 16))

    def apply_preset(self, preset):
        self.adjust(power=True, bright=preset.bright, rgb=preset.rgb,
                    ct=preset.ct if preset.rgb is None else self.light.ct)

    def save_dialog(self):
        preset = replace(self.light, power=True)
        dialog = ctk.CTkToplevel(self, fg_color=BG)
        dialog.title("Salvar preset")
        dialog.transient(self)
        if sys.platform == "win32":
            dialog.iconbitmap(str(ICON))
        dialog.resizable(False, False)
        summary = row(dialog)
        ctk.CTkFrame(summary, width=20, height=20, fg_color=swatch(preset),
                     corner_radius=6).pack(side="left", padx=(18, 10), pady=(20, 12))
        label(summary, preset.label, 18, True).pack(side="left", pady=(20, 12))
        label(dialog, "Nome do preset", 14, color=MUTED).pack(anchor="w", padx=18)
        name = ctk.CTkEntry(dialog, width=316, font=font(15), height=36)
        name.pack(padx=18)
        actions = row(dialog)

        def save(event=None):
            key = name.get().strip()
            if not 1 <= len(key) <= 24:
                messagebox.showwarning("Nome do preset", "Use de 1 a 24 caracteres.", parent=dialog)
                return
            if key in self.settings.presets and not messagebox.askyesno(
                "Substituir preset", f'Substituir “{key}”?', parent=dialog
            ):
                return
            if self._update_presets({**self.settings.presets, key: preset}):
                dialog.destroy()

        Button(actions, text="Cancelar", fg_color=PANEL, hover_color=HOVER,
               command=dialog.destroy).pack(side="left", padx=18, pady=16)
        Button(actions, text="Salvar", command=save).pack(side="right", padx=18)
        dialog.bind("<Return>", save)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"{x:+d}{y:+d}")
        dialog.grab_set()
        name.focus_set()

    def delete_preset(self, key):
        if messagebox.askyesno("Excluir preset", f'Excluir “{key}”?', parent=self):
            presets = self.settings.presets.copy()
            del presets[key]
            self._update_presets(presets)

    def _update_presets(self, presets):
        previous = self.settings.presets
        self.settings.presets = presets
        try:
            self.settings.save()
        except OSError:
            self.settings.presets = previous
            messagebox.showerror("Presets", "Não foi possível salvar os presets.", parent=self)
            return False
        self._saved_presets()
        if len(presets) > len(previous):
            self.update_idletasks()
            self.viewport.yview_moveto(1)
        return True


if __name__ == "__main__":
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, handlers=[logging.handlers.RotatingFileHandler(
            CONFIG_DIR / "error.log", maxBytes=256_000, backupCount=1, encoding="utf-8")])
    except OSError:
        logging.basicConfig()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("YeelightControl.Desktop")
    App().mainloop()
