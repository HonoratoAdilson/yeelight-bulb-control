"""CustomTkinter controls for the Yeelight window."""

import sys
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from artwork import glyph, white_color
from lighting import MIN_CT, MAX_CT


BG = "#141519"
PANEL = "#1e2025"
HOVER = "#2b3038"
BORDER = "#484c55"
TEXT = "#f6f7fb"
MUTED = "#c0c5d0"
DIM = "#848994"
BLUE = "#55baff"
ACCENT = "#078bf9"
GREEN = "#73dc58"
# Fixed content width. Stretching the window would redraw every widget at each step.
CONTENT = 552
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


def font(size, bold=False):
    return FONT, size, "bold" if bold else "normal"


def icon(name, size, color=TEXT):
    return ctk.CTkImage(glyph(name, color), size=(size, size))


class Button(ctk.CTkButton):
    """CTkButton that also works with Tab, Enter and Space, with a focus ring."""

    def __init__(self, parent, focus_color=TEXT, **options):
        self.focused = False
        self.focus_color = focus_color
        super().__init__(parent, **options)
        self.border = {key: self.cget(key) for key in ("border_color", "border_width")}
        tk.Frame.configure(self, takefocus=int(self.cget("state") == "normal"))
        # A click focuses an inner widget, which also notifies this frame.
        tk.Frame.bind(self, "<FocusIn>", lambda _: self._focus(self.focus_get() is self))
        tk.Frame.bind(self, "<FocusOut>", lambda _: self._focus(False))
        for key in ("<Return>", "<space>"):
            tk.Frame.bind(self, key, self._press)

    # CTkButton would focus its inner label, which an icon button does not have.
    def focus_set(self):
        tk.Frame.focus_set(self)

    def focus_force(self):
        tk.Frame.focus_force(self)

    focus = focus_set

    def _press(self, _):
        self.invoke()
        return "break"  # Enter must not also reach the dialog's own binding.

    def _focus(self, focused):
        self.focused = focused
        ring = {"border_color": self.focus_color, "border_width": max(2, self.border["border_width"])}
        super().configure(**(ring if focused else self.border))

    def configure(self, require_redraw=False, **options):
        if "state" in options:
            tk.Frame.configure(self, takefocus=int(options["state"] == "normal"))
        for key in ("border_color", "border_width"):
            if key in options:
                self.border[key] = options[key]
                if self.focused:
                    del options[key]
        super().configure(require_redraw=require_redraw, **options)


class Slider(ctk.CTkFrame):
    """DPI-aware track with click, drag, arrow-key and Home/End support."""

    def __init__(self, parent, command, *, temperature=False):
        super().__init__(parent, width=CONTENT, height=32 if temperature else 26, fg_color=BG)
        self.temperature = temperature
        self.low, self.high, self.step = (MIN_CT, MAX_CT, 100) if temperature else (1, 100, 1)
        self.command = command
        self.value = None
        self.enabled = None
        self.dragging = False
        self.track = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.track.place(relwidth=1, relheight=1)
        self.track.bind("<Configure>", self._paint)
        self.track.bind("<Button-1>", self._move)
        self.track.bind("<B1-Motion>", self._move)
        self.track.bind("<ButtonRelease-1>", self._release)
        self.track.bind("<FocusIn>", self._paint)
        self.track.bind("<FocusOut>", self._paint)
        self.track.bind("<Left>", lambda _: self._change((self.value or self.low) - self.step))
        self.track.bind("<Right>", lambda _: self._change((self.value or self.low) + self.step))
        self.track.bind("<Home>", lambda _: self._change(self.low))
        self.track.bind("<End>", lambda _: self._change(self.high))

    def show(self, value, enabled):
        if self.value == value and self.enabled == enabled:
            return
        self.value, self.enabled = value, enabled
        if not enabled:
            self.dragging = False
        self.track.configure(cursor="hand2" if enabled else "", takefocus=int(enabled))
        self._paint()

    def _change(self, value):
        if self.enabled:
            self.command(max(self.low, min(self.high, value)))

    def _move(self, event):
        if not self.enabled:
            return
        self.dragging = True
        self.track.focus_set()
        radius = self.track.winfo_height() * 0.43
        span = max(1, self.track.winfo_width() - 2 * radius)
        fraction = (event.x - radius) / span
        steps = round(fraction * (self.high - self.low) / self.step)
        self._change(self.low + steps * self.step)

    def _release(self, _):
        self.dragging = False

    def _paint(self, event=None):
        # Supersample the rounded ends and thumb. Geometry is in physical pixels.
        width, height = self.track.winfo_width(), self.track.winfo_height()
        if width < height or height < 3:
            return
        w, h = width * 2, height * 2
        radius = round(h * 0.43)
        half = round(h * (0.33 if self.temperature else 0.19))
        y = h // 2
        x = radius + round(((self.value or self.low) - self.low) / (self.high - self.low)
                           * (w - 2 * radius))
        bar = Image.new("RGB", (w, 2 * half), BORDER)
        if self.temperature:
            bar = WHITE_TRACK.resize(bar.size)
        elif self.value is not None:
            bar.paste(ACCENT, (0, 0, x, 2 * half))
        mask = Image.new("L", bar.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, 2*half-1), half, fill=255)
        image = Image.new("RGB", (w, h), BG)
        image.paste(bar, (0, y - half), mask)
        if self.value is not None:
            color = BLUE if self.track.focus_get() == self.track else BG
            ImageDraw.Draw(image).ellipse((x-radius, y-radius, x+radius, y+radius),
                                          fill=TEXT, outline=color, width=max(2, h // 16))
        if not self.enabled:
            image = Image.blend(image, Image.new("RGB", image.size, BG), 0.56)
        self.photo = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS))
        self.track.delete("all")
        self.track.create_image(0, 0, image=self.photo, anchor="nw")


WHITE_TRACK = Image.new("RGB", (481, 1))
WHITE_TRACK.putdata([white_color(ct) for ct in range(MIN_CT, MAX_CT + 1, 10)])


class PresetCard(ctk.CTkFrame):
    def __init__(self, parent, name, ct, command):
        super().__init__(parent, width=96, height=96, fg_color=PANEL,
                         border_width=1, border_color=BORDER, corner_radius=10)
        self.command = command
        self.enabled = None
        self.selected = False
        symbol = icon(name, 28, "#%02X%02X%02X" % white_color(ct))
        ctk.CTkLabel(self, text="", image=symbol).pack(pady=(11, 3))
        self.name = ctk.CTkLabel(self, text=name, font=font(15, True), height=21)
        self.name.pack()
        ctk.CTkLabel(self, text=f"{ct} K", font=font(13), height=19,
                     text_color=MUTED).pack(pady=(0, 10))
        self.check = ctk.CTkLabel(self, text="", image=icon("check", 14, BLUE), width=14, height=14)
        for widget in [self, *self.winfo_children()]:
            widget.bind("<Button-1>", self._invoke)
        tk.Frame.bind(self, "<Return>", self._invoke)
        tk.Frame.bind(self, "<space>", self._invoke)
        for event in ("<Enter>", "<FocusIn>"):
            tk.Frame.bind(self, event, lambda _: self._style(True))
        for event in ("<Leave>", "<FocusOut>"):
            tk.Frame.bind(self, event, lambda _: self._style(False))

    def _invoke(self, event):
        if self.enabled:
            self.command()

    def _style(self, hover):
        fill = "#142c41" if self.selected else PANEL
        self.configure(fg_color=HOVER if self.enabled and hover else fill,
                       border_color=BLUE if self.selected or (hover and self.enabled) else BORDER,
                       border_width=2 if self.selected else 1)

    def show(self, selected, enabled):
        if self.selected == selected and self.enabled == enabled:
            return
        self.selected, self.enabled = selected, enabled
        tk.Frame.configure(self, takefocus=int(enabled), cursor="hand2" if enabled else "")
        self._style(False)
        self.name.configure(text_color=TEXT if enabled else DIM)
        if selected:
            self.check.place(relx=1, x=-7, y=7, anchor="ne")
        else:
            self.check.place_forget()
