from settings_dialog import (SettingsDialog, GITHUB_REPO_URL, fetch_remote_version,
                             is_newer_version, load_bundled_info, get_cat_settings)
from bongo_widget import BongoCat
from midi_import import MidiImportDialog, MIDI_EXTENSIONS, load_midi
from theme import *
from logger import log, setup_logging, log_system_info, describe_active_layout
from window_utils import get_foreground_info


import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk
import os
import pygame
import time
import sys
import ctypes
import queue
import unicodedata
import json
import threading
import pyautogui
import traceback
import webbrowser
import pygetwindow as gw
from bongo_widget import BongoCat

setup_logging()

try:
    pygame.mixer.init()
    pygame.mixer.set_num_channels(64)
    log.info("Audio initialised: %s", pygame.mixer.get_init())
except Exception:
    log.exception("Audio init failed")

pyautogui.PAUSE = 0
pyautogui.FAILSAFE = False

# ================= CONSTANTS =================
BUTTON_SIZE = 70
BUTTON_CORNER = 35
HOLDER_SIZE = 90

UNSTABLE_INSTRUMENTS = ["LingeringEuphonia", "Ukulele"]

# Safety limit: key events closer than this are merged into one chord, so a very fast
# song can never flood the system with key presses (15 ms is below what the ear can separate).
MIN_EVENT_GAP_MS = 15

VK_ESCAPE = 0x1B
VK_SHIFT = 0x10

SHEET_EXTENSIONS = (".json", ".txt", ".genshinsheet", ".skysheet")


NOTE_NAMES = {
    "q": "C", "w": "D", "e": "E", "r": "F", "t": "G", "y": "A", "u": "B",
    "a": "C", "s": "D", "d": "E", "f": "F", "g": "G", "h": "A", "j": "B",
    "z": "C", "x": "D", "c": "E", "v": "F", "b": "G", "n": "A", "m": "B",
}

KEY_LAYOUT = [
    ["q", "w", "e", "r", "t", "y", "u"],
    ["a", "s", "d", "f", "g", "h", "j"],
    ["z", "x", "c", "v", "b", "n", "m"],
]

KEY_INDEX = {
    "q": 0, "w": 1, "e": 2, "r": 3, "t": 4, "y": 5, "u": 6,
    "a": 7, "s": 8, "d": 9, "f": 10, "g": 11, "h": 12, "j": 13,
    "z": 14, "x": 15, "c": 16, "v": 17, "b": 18, "n": 19, "m": 20
}

KEY_ORDER = [k for row in KEY_LAYOUT for k in row]

SKY_KEY_MAP = {
    "0": "z", "1": "x", "2": "c", "3": "v", "4": "b",
    "5": "n", "6": "m", "7": "a", "8": "s", "9": "d",
    "10": "f", "11": "g", "12": "h", "13": "j", "14": "q",
}


TEMPO_DICT = {0: 1, 1: 2, 2: 4, 3: 8}

NUMBERS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12",
           "13", "14", "15", "16", "17", "18", "19", "20"][::-1]
KEYS = ["q", "w", "e", "r", "t", "y", "u", "a", "s", "d", "f", "g", "h", "j",
        "z", "x", "c", "v", "b", "n", "m"][::-1]

ANIMATION_DURATION = 12


def resource_path(relative_path):
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS # type: ignore
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def get_base_path():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(".")


def writable_path(filename):
    appdata = os.getenv("APPDATA") or os.path.expanduser("~")
    app_folder = os.path.join(appdata, "GenshinAutoPlayer")
    os.makedirs(app_folder, exist_ok=True)
    return os.path.join(app_folder, filename)


def display_name(file_name):
    """Library name without the sheet extension (.json, .txt, .genshinsheet, .skysheet)."""
    base, extension = os.path.splitext(file_name)
    return base if extension.lower() in SHEET_EXTENSIONS else file_name


# Combined English + Turkish alphabet. I / İ / ı / i share one slot (English "I..." songs and Turkish ones mix).
TURKISH_ORDER = "abcçdefgğhijklmnoöpqrsştuüvwxyz"
LETTER_RANK = {letter: rank for rank, letter in enumerate(TURKISH_ORDER)}


def _base_letter(char):
    """Lowercase letter of a character in the combined alphabet, or '' if it is not a letter."""
    if char in "Iıİi":
        return "i"
    low = char.lower()
    if low in LETTER_RANK:
        return low
    base = unicodedata.normalize("NFD", low)[:1]      # é -> e, ü stays ü (it is in the alphabet)
    return base if base in LETTER_RANK else ""


def sort_key(name):
    """Alphabetical sort key: symbols and digits first, then letters in Turkish order (C, Ç, D ...)."""
    text = display_name(name)
    key = []
    for char in text:
        letter = _base_letter(char)
        key.append((1, LETTER_RANK[letter]) if letter else (0, ord(char)))
    return key, text


def first_letter(name):
    """Index letter of a song: 'A'..'Z' (with Ç Ğ Ö Ş Ü), or '#' for digits, emoji and other scripts."""
    for char in display_name(name):
        if not char.isalnum():
            continue
        letter = _base_letter(char)
        return letter.upper() if letter else "#"
    return "#"


def merge_close_events(events):
    """events: {time_ms: [keys]} -> same shape, but events closer than MIN_EVENT_GAP_MS
    are merged into a single chord (no note is dropped)."""
    merged = {}
    group_start = None
    for time_ms in sorted(events):
        if group_start is None or time_ms - group_start >= MIN_EVENT_GAP_MS:
            group_start = time_ms
            merged[group_start] = list(events[time_ms])
        else:
            for key in events[time_ms]:
                if key not in merged[group_start]:
                    merged[group_start].append(key)
    return merged


# ================= STOP KEYS (global, Windows) =================

def get_stop_key_combos():
    """(virtual_key, needs_shift) pairs that stop playback: ESC, plus the key that types '"'
    on every installed keyboard layout (it sits in a different place on each layout)."""
    combos = {(VK_ESCAPE, False)}
    try:
        user32 = ctypes.windll.user32
        user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.c_void_p]
        user32.GetKeyboardLayoutList.restype = ctypes.c_int
        user32.VkKeyScanExW.argtypes = [ctypes.c_wchar, ctypes.c_void_p]
        user32.VkKeyScanExW.restype = ctypes.c_short
        count = user32.GetKeyboardLayoutList(0, None)
        layouts = (ctypes.c_void_p * count)()
        user32.GetKeyboardLayoutList(count, layouts)
        for layout in layouts:
            if not layout:
                continue
            result = user32.VkKeyScanExW('"', layout)
            if result == -1:
                continue
            virtual_key = result & 0xFF
            modifiers = (result >> 8) & 0xFF
            # skip: unavailable, needs Ctrl/Alt/AltGr, or collides with a note key (A-Z)
            if virtual_key == 0xFF or modifiers & ~1 or 0x41 <= virtual_key <= 0x5A:
                continue
            combos.add((virtual_key, bool(modifiers & 1)))
    except Exception:
        pass
    return combos


def stop_keys_pressed(user32, combos):
    """True while ESC (or the '"' key) is physically held down, whatever window has focus."""
    for virtual_key, needs_shift in combos:
        if user32.GetAsyncKeyState(virtual_key) & 0x8000:
            if not needs_shift or user32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
                return True
    return False


# ================= ADMIN =================

def check_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False




# ================= HELPERS =================

def hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def mix_color(base, target, amount):
    amount = max(0.0, min(1.0, amount))
    r = int(base[0] + (target[0] - base[0]) * amount)
    g = int(base[1] + (target[1] - base[1]) * amount)
    b = int(base[2] + (target[2] - base[2]) * amount)
    return f"#{r:02x}{g:02x}{b:02x}"


def rounded_square_points(cx, cy, half, radius):
    """Polygon points for a rounded square, to be drawn with smooth=True."""
    x1, y1, x2, y2 = cx - half, cy - half, cx + half, cy + half
    r = min(radius, half)
    return [
        x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r,
        x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r,
        x1, y1,
    ]


class KeyPad(tk.Canvas):
    CELL_X = HOLDER_SIZE + 12
    CELL_Y = 90
    SIDE = 12                # space between the canvas edge and the first key column
    BOX_PAD = 8
    CAT_AREA = 150           # top of the key box when the cat is shown
    NO_CAT_AREA = 0          # top of the key box when the cat is off

    DURATION = 0.28          # seconds
    FRAME_MS = 16
    CORNER = 26              # corner radius, bigger = rounder
    BORDER_WIDTH = 2
    BASE_RGB = hex_to_rgb(CARD)
    ACTIVE_RGB = hex_to_rgb(ACCENT_SOFT)
    BORDER_BASE_RGB = hex_to_rgb(BORDER)
    BORDER_ACTIVE_RGB = hex_to_rgb(ACCENT)
    BG_RGB = hex_to_rgb(BG)             # the pulse ring fades into the background

    def __init__(self, parent, on_press, cat=None):
        """cat: None (no cat) or {"position": "center" | "right", "arm": "thick" | "thin"}"""
        cols, rows = len(KEY_LAYOUT[0]), len(KEY_LAYOUT)
        width = cols * self.CELL_X + 2 * self.SIDE
        box_top = self.CAT_AREA if cat else self.NO_CAT_AREA
        keys_top = box_top + self.BOX_PAD
        box_bottom = keys_top + rows * self.CELL_Y + 4
        super().__init__(parent, width=width, height=box_bottom + 6,
                         bg=BG, highlightthickness=0, bd=0)
        self.on_press = on_press
        self.alive = True
        self.items = {}      # key -> (shape, ring, text, cx, cy)
        self.pulses = {}     # key -> start time
        self.loop_running = False
        self.rest_fill = mix_color(self.BASE_RGB, self.BASE_RGB, 0)
        self.rest_border = mix_color(self.BORDER_BASE_RGB, self.BORDER_BASE_RGB, 0)
        half = BUTTON_SIZE / 2

        centers = {}
        for r, row in enumerate(KEY_LAYOUT):
            for c, key in enumerate(row):
                centers[key] = (self.SIDE + c * self.CELL_X + self.CELL_X / 2,
                                keys_top + r * self.CELL_Y + self.CELL_Y / 2)

        self.cat = None
        if cat:
            cat_x = width / 2 if cat["position"] != "right" else width - 8 - BongoCat.WIDTH / 2
            self.cat = BongoCat(self, cat_x, box_top, centers, cat["arm"])
            self.cat.create_body()                 # first: the box below hides the lower body

        if cat:
            self.create_rectangle(0, box_top, width, box_bottom + 6, fill=BG, outline="")   # hides the lower body
            self.create_line(self.SIDE, box_top, width - self.SIDE, box_top, fill=BORDER, width=2)

        for key, (cx, cy) in centers.items():
            ring = self.create_polygon(rounded_square_points(cx, cy, half, self.CORNER),
                                       smooth=True, fill="", outline=BG, width=2,
                                       state="hidden")
            shape = self.create_polygon(rounded_square_points(cx, cy, half, self.CORNER),
                                        smooth=True, fill=self.rest_fill,
                                        outline=self.rest_border, width=self.BORDER_WIDTH)
            text = self.create_text(cx, cy, text=key.upper(), fill=TEXT,
                                    font=("Segoe UI", 18, "bold"))
            self.items[key] = (shape, ring, text, cx, cy)
            for item in (shape, text):
                self.tag_bind(item, "<Button-1>", lambda e, k=key: self.on_press(k))

        if self.cat:
            self.cat.create_arms()                 # last: arms and paws are on top of the keys

    def destroy(self):
        self.alive = False
        if self.cat:
            self.cat.alive = False
        super().destroy()

    def pulse(self, key):
        if key not in self.items:
            return
        if self.cat:
            self.cat.trigger(key)
        self.pulses[key] = time.perf_counter()
        if not self.loop_running:
            self.loop_running = True
            self._tick()

    def _tick(self):
        if not self.alive:
            return
        now = time.perf_counter()
        finished = []
        for key, start in self.pulses.items():
            t = (now - start) / self.DURATION
            shape, ring, _, cx, cy = self.items[key]
            if t >= 1:
                self._set_shape(shape, cx, cy, 1.0, self.rest_fill, self.rest_border)
                self.itemconfigure(ring, state="hidden")
                finished.append(key)
                continue
            # quick pop up, smooth settle back
            scale = 1 + 0.17 * (1 - abs(2 * (t ** 0.6) - 1) ** 2)
            glow = (1 - t) ** 1.5
            self._set_shape(shape, cx, cy, scale,
                            mix_color(self.BASE_RGB, self.ACTIVE_RGB, glow),
                            mix_color(self.BORDER_BASE_RGB, self.BORDER_ACTIVE_RGB, glow))

            # expanding ring that fades out
            ring_half = BUTTON_SIZE / 2 * (1 + 0.55 * t)
            self.coords(ring, *rounded_square_points(cx, cy, ring_half, self.CORNER * (1 + 0.55 * t)))
            self.itemconfigure(ring, state="normal",
                               outline=mix_color(self.BORDER_ACTIVE_RGB, self.BG_RGB, t))
        for key in finished:
            del self.pulses[key]
        if self.pulses:
            self.after(self.FRAME_MS, self._tick)
        else:
            self.loop_running = False

    def _set_shape(self, shape, cx, cy, scale, fill, outline):
        half = BUTTON_SIZE / 2 * scale
        self.coords(shape, *rounded_square_points(cx, cy, half, self.CORNER * scale))
        self.itemconfigure(shape, fill=fill, outline=outline)


def rounded_rect_points(x1, y1, x2, y2, radius):
    """Polygon points for a rounded rectangle, to be drawn with smooth=True."""
    r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    return [
        x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r,
        x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r,
        x1, y1,
    ]


class MusicList(tk.Frame):
    """Virtualized song list: draws only the visible rows on one canvas, so scrolling never tears
    or lags. The A-Z strip on the right replaces the scrollbar: it lists only the letters that
    really exist, highlights the current one and jumps when clicked or dragged."""
    ROW_HEIGHT = 40
    ROW_GAP = 3
    PADDING = 4
    SCROLL_STEP = 1.2        # rows per mouse wheel notch
    INDEX_WIDTH = 24
    INDEX_MIN_ITEMS = 10     # fewer songs than this: the strip is hidden (mouse wheel still works)
    INDEX_MAX_STEP = 26      # max height of one letter; use 999 to spread the letters over the full height

    def __init__(self, parent, on_select):
        super().__init__(parent, bg=SIDEBAR, highlightthickness=0, bd=0)
        self.on_select = on_select
        self.names = []
        self.empty_text = ""
        self.empty_color = MUTED
        self.selected = None
        self.hover = None
        self.offset = 0.0
        self.row_letters = []       # index letter of every row
        self.letters = []           # letters that exist, in list order
        self.letter_first = {}      # letter -> index of its first row
        self.bubble = None          # letter currently shown in the bubble (None = bubble hidden)
        self.index_visible = False
        self.index_items = {}       # letter -> canvas item id in the strip
        self.shown_active = None    # letter currently highlighted in the strip

        self.font = tkfont.Font(family="Segoe UI Semibold", size=11)
        self.font_selected = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.index_font = tkfont.Font(family="Segoe UI Semibold", size=9)
        self.index_font_small = tkfont.Font(family="Segoe UI Semibold", size=8)
        self.index_font_active = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.index_font_current = self.index_font
        self.bubble_font = tkfont.Font(family="Segoe UI", size=20, weight="bold")

        self.canvas = tk.Canvas(self, bg=SIDEBAR, highlightthickness=0, bd=0)
        self.index_canvas = tk.Canvas(self, bg=SIDEBAR, width=self.INDEX_WIDTH,
                                      highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)   # the strip is packed on demand

        # the bubble is created once and only moved / re-texted / shown / hidden afterwards
        self.bubble_shape = self.canvas.create_polygon(
            rounded_rect_points(0, 0, 56, 56, 14), smooth=True, fill=ACCENT, outline="", state="hidden")
        self.bubble_text = self.canvas.create_text(
            0, 0, text="", fill=ON_ACCENT, font=self.bubble_font, state="hidden")

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")   # add="+": never replace CustomTkinter's own wheel handlers
        self.canvas.bind("<Leave>", self._on_leave)

        self.index_canvas.bind("<Configure>", lambda e: self._layout_index())
        self.index_canvas.bind("<Button-1>", self._on_index_drag)
        self.index_canvas.bind("<B1-Motion>", self._on_index_drag)
        self.index_canvas.bind("<ButtonRelease-1>", self._on_index_release)



    # ---------- public ----------

    def set_items(self, names, empty_text="", empty_color=MUTED):
        self.names = list(names)
        self.empty_text = empty_text
        self.empty_color = empty_color
        self.selected = None
        self.hover = None
        self.offset = 0.0
        self._hide_bubble()
        self.row_letters = [first_letter(name) for name in self.names]
        self.letters = []
        self.letter_first = {}
        for index, letter in enumerate(self.row_letters):
            if letter not in self.letter_first:
                self.letter_first[letter] = index
                self.letters.append(letter)
        self._update_index_visibility()
        self._layout_index()
        self._redraw()

    def select(self, name):
        self.selected = name
        self._redraw()

    # ---------- geometry ----------

    def _content_height(self):
        return len(self.names) * self.ROW_HEIGHT + self.PADDING * 2

    def _max_offset(self):
        return max(0.0, self._content_height() - self.canvas.winfo_height())

    def _row_at(self, y):
        position = y + self.offset - self.PADDING
        if position < 0:
            return None
        index = int(position // self.ROW_HEIGHT)
        return index if 0 <= index < len(self.names) else None

    def _fit(self, text, max_width, font):
        if font.measure(text) <= max_width:
            return text
        while text and font.measure(text + "…") > max_width:
            text = text[:-1]
        return text + "…"

    # ---------- bubble (never recreated) ----------

    def _place_bubble(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        center_x, center_y = width - 56, height / 2
        self.canvas.coords(self.bubble_shape, *rounded_rect_points(
            center_x - 28, center_y - 28, center_x + 28, center_y + 28, 14))
        self.canvas.coords(self.bubble_text, center_x, center_y)

    def _show_bubble(self, letter):
        if self.bubble is None:
            self.canvas.itemconfigure(self.bubble_shape, state="normal")
            self.canvas.itemconfigure(self.bubble_text, state="normal")
        if letter != self.bubble:
            self.canvas.itemconfigure(self.bubble_text, text=letter)
        self.bubble = letter

    def _hide_bubble(self):
        if self.bubble is not None:
            self.canvas.itemconfigure(self.bubble_shape, state="hidden")
            self.canvas.itemconfigure(self.bubble_text, state="hidden")
            self.bubble = None

    # ---------- letter strip ----------

    def _update_index_visibility(self):
        show = len(self.names) >= self.INDEX_MIN_ITEMS and len(self.letters) > 1
        if show and not self.index_visible:
            self.index_canvas.pack(side="right", fill="y", padx=(0, 4), before=self.canvas)
        elif not show and self.index_visible:
            self.index_canvas.pack_forget()
        self.index_visible = show

    def _index_geometry(self):
        """(top, step): where the first letter starts and how tall one letter is."""
        height = self.index_canvas.winfo_height()
        step = min(self.INDEX_MAX_STEP, height / max(len(self.letters), 1))
        top = (height - step * len(self.letters)) / 2
        return top, step

    def _layout_index(self):
        """Builds the letters once (on new items or resize). Scrolling only recolors two letters."""
        canvas = self.index_canvas
        canvas.delete("all")
        self.index_items = {}
        self.shown_active = None
        if not self.index_visible or not self.letters:
            return
        top, step = self._index_geometry()
        self.index_font_current = self.index_font if step >= 13 else self.index_font_small
        center_x = self.INDEX_WIDTH / 2
        for position, letter in enumerate(self.letters):
            y = top + step * position + step / 2
            self.index_items[letter] = canvas.create_text(
                center_x, y, text=letter, fill=MUTED, font=self.index_font_current)
        self._update_active_letter()

    def _active_letter(self):
        if not self.row_letters:
            return None
        index = int(self.offset // self.ROW_HEIGHT)
        return self.row_letters[max(0, min(index, len(self.row_letters) - 1))]

    def _update_active_letter(self):
        active = self._active_letter()
        if active == self.shown_active:
            return
        old = self.index_items.get(self.shown_active)
        if old:
            self.index_canvas.itemconfigure(old, fill=MUTED, font=self.index_font_current)
        new = self.index_items.get(active)
        if new:
            self.index_canvas.itemconfigure(new, fill=ACCENT, font=self.index_font_active)
        self.shown_active = active

    def _on_index_drag(self, event):
        if not self.letters:
            return
        top, step = self._index_geometry()
        position = max(0, min(len(self.letters) - 1, int((event.y - top) // step)))
        letter = self.letters[position]
        if letter == self.bubble:                       # still on the same letter: nothing to do
            return
        self.offset = self.letter_first[letter] * self.ROW_HEIGHT
        self._show_bubble(letter)
        self._redraw()

    def _on_index_release(self, event):
        self._hide_bubble()

    # ---------- drawing ----------

    def _on_canvas_configure(self, event=None):
        self._place_bubble()
        self._redraw()

    def _redraw(self):
        canvas = self.canvas
        canvas.delete("row")                            # only the rows, the bubble stays
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1:
            return

        if not self.names:
            canvas.create_text(width / 2, 40, text=self.empty_text, fill=self.empty_color,
                               font=self.font, tags="row")
            return

        self.offset = max(0.0, min(self.offset, self._max_offset()))
        first = max(0, int((self.offset - self.PADDING) // self.ROW_HEIGHT))
        last = min(len(self.names), int((self.offset + height) // self.ROW_HEIGHT) + 2)

        for index in range(first, last):
            name = self.names[index]
            y1 = index * self.ROW_HEIGHT + self.PADDING - self.offset
            y2 = y1 + self.ROW_HEIGHT - self.ROW_GAP
            if name == self.selected:
                fill = SELECTED_COLOR
            elif index == self.hover:
                fill = HOVER_COLOR
            else:
                fill = None
            if fill:
                canvas.create_polygon(rounded_rect_points(4, y1, width - 4, y2, 10),
                                      smooth=True, fill=fill, outline="", tags="row")
            font = self.font_selected if name == self.selected else self.font
            canvas.create_text(14, (y1 + y2) / 2, anchor="w", fill=TEXT, font=font, tags="row",
                               text=self._fit(display_name(name), width - 28, font))

        canvas.tag_raise(self.bubble_shape)             # new rows were drawn on top: bring the bubble back up
        canvas.tag_raise(self.bubble_text)
        self._update_active_letter()

    # ---------- events ----------

    def _on_wheel(self, event):
        if not self.names:
            return
        try:                                            # react only while the pointer is over the list
            widget = self.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return
        if widget not in (self.canvas, self.index_canvas):
            return
        self.offset -= (event.delta / 120) * self.ROW_HEIGHT * self.SCROLL_STEP
        self._redraw()

    def _on_motion(self, event):
        index = self._row_at(event.y)
        if index != self.hover:
            self.hover = index
            self._redraw()

    def _on_leave(self, event):
        if self.hover is not None:
            self.hover = None
            self._redraw()

    def _on_click(self, event):
        index = self._row_at(event.y)
        if index is not None:
            name = self.names[index]
            self.selected = name
            self._redraw()
            self.on_select(name)


class InstrumentPicker(ctk.CTkFrame):
    """Instrument dropdown: stable instruments first, unstable ones last with a red "(unstable)" tag."""
    ROW_HEIGHT = 40          # generous estimate, used to size the popup

    def __init__(self, parent, values, unstable, command=None, width=230, enabled=True):
        super().__init__(parent, width=width, height=34, corner_radius=8,
                         fg_color=CARD, border_width=2, border_color=BORDER)
        self.pack_propagate(False)
        self.design_width = width
        self.command = command
        self.enabled = enabled
        self.unstable = set(unstable)
        stable_values = sorted((v for v in values if v not in self.unstable), key=str.lower)
        unstable_values = sorted((v for v in values if v in self.unstable), key=str.lower)
        self.values = stable_values + unstable_values
        self.value = self.values[0] if self.values else ""
        self.popup = None

        self.name_label = ctk.CTkLabel(self, text="", anchor="w", font=ctk.CTkFont("Segoe UI", 13),
                                       text_color=TEXT if enabled else SUBTLE)
        self.name_label.pack(side="left", padx=(12, 0))
        self.tag_label = ctk.CTkLabel(self, text="", text_color=DANGER,
                                      font=ctk.CTkFont("Segoe UI", 12, "bold"))
        self.tag_label.pack(side="left", padx=(6, 0))
        self.arrow_label = ctk.CTkLabel(self, text="▾", text_color=MUTED,
                                        font=ctk.CTkFont("Segoe UI", 14))
        self.arrow_label.pack(side="right", padx=(0, 10))
        for widget in (self, self.name_label, self.tag_label, self.arrow_label):
            widget.bind("<Button-1>", self._toggle)

        root = self.winfo_toplevel()
        root.bind("<Button-1>", self._on_root_click, add="+")
        root.bind("<Escape>", lambda e: self._close(), add="+")
        self.set(self.value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        self.name_label.configure(text=value)
        self.tag_label.configure(text="(unstable)" if value in self.unstable else "")

    def _toggle(self, event=None):
        if not self.enabled:
            return
        if self.popup is not None:
            self._close()
        else:
            self._open()

    def _open(self):
        root = self.winfo_toplevel()
        self.update_idletasks()
        x = self.winfo_rootx() - root.winfo_rootx()
        y = self.winfo_rooty() - root.winfo_rooty() + self.winfo_height() + 4
        list_height = min(len(self.values) * self.ROW_HEIGHT + 12, 320)

        popup = tk.Frame(root, bg=BORDER, bd=0, highlightthickness=0)   # 1px border look
        scroller = ctk.CTkScrollableFrame(popup, fg_color=CARD, corner_radius=0,
                                          width=self.design_width - 22, height=list_height,
                                          **SCROLL_STYLE)
        scroller.pack(padx=1, pady=1)
        for value in self.values:
            self._build_row(scroller, value)
        popup.place(x=x, y=y)
        popup.lift()
        self.popup = popup

    def _build_row(self, parent, value):
        selected = value == self.value
        row = ctk.CTkFrame(parent, fg_color=SELECTED_COLOR if selected else "transparent",
                           corner_radius=6, height=self.ROW_HEIGHT - 2)
        row.pack(fill="x", pady=1)
        name = ctk.CTkLabel(row, text=value, text_color=TEXT, anchor="w",
                            font=ctk.CTkFont("Segoe UI", 13))
        name.pack(side="left", padx=(10, 0), pady=3)
        widgets = [row, name]
        if value in self.unstable:
            tag = ctk.CTkLabel(row, text="(unstable)", text_color=DANGER,
                               font=ctk.CTkFont("Segoe UI", 12, "bold"))
            tag.pack(side="left", padx=(6, 0))
            widgets.append(tag)

        def on_enter(event, frame=row, is_selected=selected):
            if not is_selected:
                frame.configure(fg_color=HOVER_COLOR)

        def on_leave(event, frame=row, is_selected=selected):
            if not is_selected:
                frame.configure(fg_color="transparent")

        for widget in widgets:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", lambda e, v=value: self._select(v))

    def _select(self, value):
        self.set(value)
        self.after(10, self._close)          # let the click finish before the popup is destroyed
        if self.command:
            self.command(value)

    def _on_root_click(self, event):
        if self.popup is None:
            return
        path = str(event.widget)
        if path.startswith(str(self.popup)) or path.startswith(str(self)):
            return
        self._close()

    def _close(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except Exception:
                pass
            self.popup = None


class ConfirmDialog(ctk.CTkToplevel):
    def __init__(self, parent, title, message, on_confirm):
        super().__init__(parent)
        begin_draw(self)
        self.on_confirm = on_confirm
        self.result = False
        self.title(title)
        self.geometry("400x180")
        self.resizable(False, False)
        self.configure(fg_color=SIDEBAR)
        self.transient(parent)
        self.grab_set()
        self.update_idletasks()
        px = parent.winfo_x() + (parent.winfo_width() - 400) // 2
        py = parent.winfo_y() + (parent.winfo_height() - 180) // 2
        self.geometry(f"400x180+{px}+{py}")
        ctk.CTkLabel(self, text=message, font=ctk.CTkFont(size=14),
                     text_color=TEXT, wraplength=350).pack(pady=(30, 20))
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=10)
        ctk.CTkButton(btn_frame, text="Yes, Delete", width=140, height=40,
                      fg_color=DANGER, hover_color=DANGER_HOVER, text_color=ON_ACCENT,
                      font=ctk.CTkFont(size=13, weight="bold"),
                      command=self.confirm).pack(side="left", padx=10)
        ctk.CTkButton(btn_frame, text="Cancel", width=140, height=40,
                      font=ctk.CTkFont(size=13), command=self.cancel,
                      **NEUTRAL_BUTTON).pack(side="left", padx=10)
        self.bind("<Escape>", lambda e: self.cancel())
        end_draw(self)

    def confirm(self):
        self.result = True
        self.on_confirm()
        self.destroy()

    def cancel(self):
        self.result = False
        self.destroy()


class HintDialog(ctk.CTkToplevel):
    """Info popup with a 'Don't show again' checkbox that is remembered in settings.json."""
    def __init__(self, parent, settings_path, setting_key, title, heading, text, ok_text, on_ok,
                 height=250):
        super().__init__(parent)
        begin_draw(self)
        self.settings_path = settings_path
        self.setting_key = setting_key
        self.on_ok = on_ok
        width = 440
        self.title(title)
        self.resizable(False, False)
        self.configure(fg_color=SIDEBAR)
        self.transient(parent)
        self.grab_set()
        self.update_idletasks()
        px = parent.winfo_x() + (parent.winfo_width() - width) // 2
        py = parent.winfo_y() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(px, 0)}+{max(py, 0)}")
        ctk.CTkLabel(self, text=heading, font=ctk.CTkFont("Segoe UI", 14, "bold"),
                     text_color=TEXT).pack(pady=(22, 6))
        ctk.CTkLabel(self, text=text, font=ctk.CTkFont("Segoe UI", 12), text_color=MUTED,
                     justify="center", wraplength=390).pack(pady=(0, 14))
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=20, pady=(0, 18))
        self.dont_show_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(bottom, text="Don't show again", variable=self.dont_show_var,
                        text_color=MUTED, font=ctk.CTkFont("Segoe UI", 11),
                        **CHECKBOX_STYLE).pack(side="left")
        ctk.CTkButton(bottom, text=ok_text, width=110, height=34,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                      font=ctk.CTkFont("Segoe UI", 12, "bold"),
                      command=self._ok).pack(side="right")
        end_draw(self)

    def _ok(self):
        if self.dont_show_var.get():
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["settings"][0][self.setting_key] = True
                with open(self.settings_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=4, ensure_ascii=False)
            except Exception:
                log.exception("Could not save hint setting %s", self.setting_key)
        self.destroy()
        self.on_ok()


# ================= MAIN APP =================

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        begin_draw(self)
        self.title("Genshin Auto Instrument Player")
        self._center_window(1100, 600)
        self.resizable(False, False)
        self.configure(fg_color=BG)

        self.buttons = {}
        self.selected_music_name = None
        self.current_instrument = None
        self.sound_cache = {}
        self.key_queue = queue.Queue()
        self.processing = True
        self.is_playing = False
        self.play_thread = None
        self.current_bpm = None
        self._play_generation = 0        # bumped on every start/stop so stale threads can't touch the UI
        self._importing = False
        self.settings_dialog = None      # built once, then only shown/hidden (no rebuild lag)

        self.timer_start = 0
        self.timer_ms = 0

        self.key_map = {key: key for key in KEY_ORDER}   # default key -> key pressed in the game
        self._sent_chords = 0
        self._sent_keys = 0
        self._missing_sounds = set()

        self.sheets_dir = writable_path("sheets")
        self.sounds_dir = resource_path("key_sounds")
        self.settings_path = writable_path("settings.json")
        self._ensure_settings_file()
        self._copy_default_sheets_if_needed()
        log.info("Paths | sheets=%s | sounds=%s (exists=%s) | settings=%s",
        self.sheets_dir, self.sounds_dir, os.path.isdir(self.sounds_dir), self.settings_path)

        self.after(5, self.process_key_queue)
        self.build_ui()
        self.bind("<Unmap>", self._on_minimize)
        self.bind("<Map>", self._on_restore)
        self.bind_all("<Delete>", self._on_delete_key)
        self.bind_all("<KeyPress>", self.on_key_press)
        end_draw(self)

        self.after(1200, self._prebuild_settings)
        # start the update check once the window is up (1.5 s), so its result can never arrive too early       
        self.after(1500, lambda: threading.Thread(target=self._check_for_update, daemon=True).start())

    def _on_minimize(self, event=None):
        if event is not None and event.widget is not self:
            return
        try:
            self.attributes("-alpha", 0.0)       # invisible while minimized / being restored
        except Exception:
            pass

    def _on_restore(self, event=None):
        if event is not None and event.widget is not self:
            return
        self.music_list._redraw()
        self.update()                            # let every widget finish drawing while invisible
        self.after(40, lambda: self.attributes("-alpha", 1.0))

    def _center_window(self, width, height):
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        x = max((self.winfo_screenwidth() - int(width * scale)) // 2, 0)
        y = max((self.winfo_screenheight() - int(height * scale)) // 2, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _copy_default_sheets_if_needed(self):
        try:
            bundled_sheets = resource_path("sheets")

            if not os.path.exists(bundled_sheets):
                return

            for file in os.listdir(bundled_sheets):
                source = os.path.join(bundled_sheets, file)
                target = os.path.join(self.sheets_dir, file)

                if not os.path.exists(target):
                    import shutil
                    shutil.copy2(source, target)

        except Exception as e:
            print("Default sheet copy error:", e)

    def build_ui(self):
        try:
            from PIL import Image, ImageTk
            icon = ImageTk.PhotoImage(Image.open(resource_path("assets/logo.png")).resize((64, 64)))
            self.wm_iconbitmap()
            self.after(200, lambda: self.iconphoto(True, icon))  # type: ignore
            self._icon_ref = icon
        except Exception:
            pass
        self.main = ctk.CTkFrame(self, fg_color=BG)
        self.main.pack(fill="both", expand=True)
        self.build_sidebar()
        self.build_content()

    def _ensure_settings_file(self):
        os.makedirs(self.sheets_dir, exist_ok=True)
        if not os.path.exists(self.settings_path):
            default = {
                "settings": [{
                    "Default_keys": "q w e r t y u a s d f g h j z x c v b n m",
                    "language": "en",
                    "keys": "q w e r t y u a s d f g h j z x c v b n m",
                    "changelog": "",
                    "version": "3.0",
                    "target_window": "",
                    "hide_stop_hint": False,
                    "hide_instrument_hint": False,
                    "hide_instrument_hint": False,
                    "cat_enabled": True,
                    "cat_position": "center",
                    "cat_arm": "thick"
                }]
            }
            try:
                with open(self.settings_path, "w", encoding="utf-8") as f:
                    json.dump(default, f, indent=4)
            except Exception as e:
                # the UI does not exist yet at this point, so only log it
                print(f"Settings file error: {e}")

    def build_sidebar(self):
        sidebar = ctk.CTkFrame(self.main, width=230, fg_color=SIDEBAR, corner_radius=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        ctk.CTkLabel(sidebar, text="-🎵Library🎶-",
                     font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT).pack(pady=(20, 10))
        self.music_list = MusicList(sidebar, on_select=self.select_music)
        self.music_list.pack(fill="both", expand=True, padx=10, pady=5)
        self.refresh_music_list()
        self.status_label = ctk.CTkLabel(sidebar, text="Ready", text_color=MUTED,
                                          font=ctk.CTkFont(size=11))
        self.status_label.pack(pady=5)
        # shown only when a newer version exists (see _check_for_update)
        self.update_btn = ctk.CTkButton(sidebar, text="", height=36, fg_color=ACCENT,
                                        hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                                        font=ctk.CTkFont(size=12, weight="bold"),
                                        command=lambda: webbrowser.open(GITHUB_REPO_URL + "/releases"))
        self.add_sheet_btn = ctk.CTkButton(sidebar, text="📂 Add Sheet", height=36,
                                           command=self._add_sheet, **NEUTRAL_BUTTON)
        self.add_sheet_btn.pack(fill="x", padx=15, pady=(5, 2))
        ctk.CTkButton(sidebar, text="⚙ Settings", height=36,
                      command=self.open_settings, **NEUTRAL_BUTTON).pack(fill="x", padx=15, pady=(2, 15))

    def refresh_music_list(self):
        self.selected_music_name = None
        try:
            names = sorted(os.listdir(self.sheets_dir), key=sort_key)
        except FileNotFoundError:
            self.music_list.set_items([], "'sheets' folder not found", DANGER)
            return
        self.music_list.set_items(names, "No music files found")

    def _typing_in_entry(self):
        try:
            widget = self.focus_get()
            return widget is not None and widget.winfo_class() in ("Entry", "Text")
        except Exception:
            return False

    def _on_delete_key(self, event=None):
        if self._typing_in_entry():
            return
        if not self.selected_music_name:
            return
        if self.is_playing:
            return
        if self.focus_get() is None:
            return
        ConfirmDialog(
            self, "Delete Music",
            f"Are you sure you want to delete '{display_name(self.selected_music_name)}'?\n\nThis action cannot be undone.",
            lambda: self._perform_delete(self.selected_music_name)
        )

    def _perform_delete(self, name):
        try:
            os.remove(os.path.join(self.sheets_dir, name))
            if self.selected_music_name == name:
                self.selected_music_name = None
            self.refresh_music_list()
            self.update_status(f"Deleted: {display_name(name)}")
        except Exception as e:
            self.update_status(f"Delete error: {str(e)[:20]}")

    def select_music(self, name):
        self.selected_music_name = name
        display = display_name(name)

        if hasattr(self, '_status_after_id'):
            try:
                self.after_cancel(self._status_after_id)
            except Exception:
                pass

        if len(display) > 30:
            truncated = display[:40] + "..." if len(display) > 40 else display
            self.status_label.configure(text="Selected:")
            self.after(800, lambda: self.status_label.configure(text=truncated))
            self._status_after_id = self.after(2300, lambda: self.status_label.configure(text="DEL to delete"))
        else:
            self.status_label.configure(text=f"Selected: {display}")
            self._status_after_id = self.after(1500, lambda: self.status_label.configure(text="DEL to delete"))

    def build_content(self):
        content = ctk.CTkFrame(self.main, fg_color=BG, corner_radius=0)
        content.pack(side="right", fill="both", expand=True)
        top_bar = ctk.CTkFrame(content, fg_color="transparent", height=60)
        top_bar.pack(fill="x", padx=20, pady=(12,0))
        ctk.CTkLabel(top_bar, text="Instrument:", text_color=TEXT,
                     font=ctk.CTkFont(size=13)).pack(side="left", padx=(0, 10))
        try:
            instruments = sorted(os.listdir(self.sounds_dir))
        except FileNotFoundError:
            instruments = []
        if instruments:
            self.instrument_box = InstrumentPicker(top_bar, values=instruments,
                                                   unstable=UNSTABLE_INSTRUMENTS,
                                                   command=self.change_instrument)
        else:
            self.instrument_box = InstrumentPicker(top_bar, values=["No instruments found"],
                                                   unstable=[], enabled=False)
        self.instrument_box.pack(side="left")

        if "Lyre" in instruments:
            self.instrument_box.set("Lyre")
            self.current_instrument = "Lyre"
        elif instruments:
            self.current_instrument = self.instrument_box.get()
            if self.current_instrument in UNSTABLE_INSTRUMENTS:
                self.update_status(f"{self.current_instrument} — Not stable, may have issues")

        if self.current_instrument:
            self._preload_instrument(self.current_instrument)

        self.bpm_label = ctk.CTkLabel(top_bar, text="", text_color=MUTED, font=ctk.CTkFont(size=12))
        self.bpm_label.pack(side="left", padx=15)
        self.play_indicator = ctk.CTkLabel(top_bar, text="", text_color=DANGER,
                                            font=ctk.CTkFont(size=12, weight="bold"))
        self.play_indicator.pack(side="left", padx=10)
        self.midi_btn = ctk.CTkButton(top_bar, text="🎼  Import MIDI", width=140, height=34,
                                corner_radius=10, fg_color=PLAY_1, hover_color=PLAY_1_HOVER,
                                text_color=ON_ACCENT, font=ctk.CTkFont(size=13, weight="bold"),
                                command=self.import_midi_button)
        self.midi_btn.pack(side="right")
        self.build_button_grid(content)
        self.build_play_controls(content)

    def build_button_grid(self, parent):
        self.buttons = {key: None for key in KEY_ORDER}   # only used for key lookups
        self.keypad_parent = parent
        self.keypad = None
        self._build_keypad()

    def _build_keypad(self):
        """(Re)builds the key layout. Called at startup and whenever the cat settings change."""
        if self.keypad is not None:
            self.keypad.destroy()
        cat = get_cat_settings(self.settings_path)
        self.keypad = KeyPad(self.keypad_parent, lambda k: self.trigger_button(k, show_note=True),
                             cat if cat["enabled"] else None)
        if self.keypad.cat:
            self.keypad.cat.mouse_follow = lambda: not self.is_playing    # çalarken fareye bakma
        options: dict = {"pady": (6, 0)} if cat["enabled"] else {"pady": 0, "expand": True}
        play = getattr(self, "play_container", None)
        if play is not None:
            options["before"] = play         # yeniden kurulunca sıra bozulmasın
        self.keypad.pack(**options)

    def apply_cat_settings(self):
        self._build_keypad()

    def build_play_controls(self, parent):
        self.play_container = play_container = ctk.CTkFrame(parent, fg_color=BG)
        play_container.pack(side="bottom", anchor="e", padx=40, pady=(0, 16))
        self.play_here_btn = ctk.CTkButton(play_container, text="Play Here", width=140, height=45,
                                            corner_radius=10, fg_color=PLAY_1, hover_color=PLAY_1_HOVER,
                                            text_color=ON_ACCENT, font=ctk.CTkFont(size=14, weight="bold"),
                                            command=self.play_here)
        self.play_here_btn.pack(side="left", padx=8)
        self.play_game_btn = ctk.CTkButton(play_container, text="Play at Game", width=140, height=45,
                                            corner_radius=10, fg_color=PLAY_2, hover_color=PLAY_2_HOVER,
                                            text_color=ON_ACCENT, font=ctk.CTkFont(size=14, weight="bold"),
                                            command=self.play_game)
        self.play_game_btn.pack(side="left", padx=8)

    def _show_note(self, key, note):
        label_text = f"🎵{note}"
        if not hasattr(self, "_note_labels"):
            self._note_labels = {}
        if key in self._note_labels:
            try:
                self._note_labels[key].configure(text=label_text)
            except Exception:
                pass
            return
        lbl = ctk.CTkLabel(self.play_indicator.master, text=label_text,
                            text_color=ACCENT, font=ctk.CTkFont(size=13, weight="bold"))
        lbl.pack(side="left", padx=4)
        self._note_labels[key] = lbl
        delay = int((ANIMATION_DURATION / 80) * 1000) + 100
        self.after(delay, lambda k=key: self._remove_note(k))

    def _remove_note(self, key):
        if hasattr(self, "_note_labels") and key in self._note_labels:
            try:
                self._note_labels[key].destroy()
            except Exception:
                pass
            del self._note_labels[key]

    # ================= IMPORT =================

    def _add_sheet(self):
        from tkinter import filedialog
        import shutil
        paths = filedialog.askopenfilenames(
            title="Select Sheet or MIDI Files",
            filetypes=[
                ("All supported", "*.json *.txt *.genshinsheet *.skysheet *.mid *.midi"),
                ("Sheet files", "*.json *.txt *.genshinsheet *.skysheet"),
                ("MIDI files", "*.mid *.midi"),
            ]
        )
        added = 0
        midi_paths = []
        for path in paths:
            if path.lower().endswith(MIDI_EXTENSIONS):
                midi_paths.append(path)
                continue
            try:
                shutil.copy2(path, os.path.join(self.sheets_dir, os.path.basename(path)))
                added += 1
            except Exception as e:
                self.update_status(f"Error: {str(e)[:20]}")
        added += self._import_midi_files(midi_paths)
        if added:
            self.refresh_music_list()
            self.update_status(f"{added} file(s) added")

    def _import_midi_files(self, paths):
        """Open the import dialog once per file, one after another. Returns how many were saved."""
        if self._importing or not paths:
            return 0
        unique = {}
        for path in paths:                       # the same file can never be queued twice
            unique.setdefault(os.path.normcase(os.path.abspath(path)), path)
        paths = list(unique.values())

        self._importing = True
        added = 0
        try:
            for number, path in enumerate(paths, 1):
                if self._import_midi_file(path, number, len(paths)):
                    added += 1
        finally:
            self._importing = False
        return added

    def _import_midi_file(self, path, number=1, total=1):
        try:
            midi_info = load_midi(path)
        except Exception as e:
            self.update_status(f"MIDI error: {str(e)[:20]}")
            return False
        if not midi_info.channels:
            self.update_status("MIDI has no notes")
            return False
        dialog = MidiImportDialog(self, path, midi_info, self.sheets_dir, number, total)
        self.wait_window(dialog)
        try:                                     # make sure no finished dialog can ever linger
            if dialog.winfo_exists():
                dialog.destroy()
        except Exception:
            pass
        return bool(dialog.saved_name)

    def import_midi_button(self):
        from tkinter import filedialog
        paths = filedialog.askopenfilenames(
            title="Select MIDI Files",
            filetypes=[("MIDI files", "*.mid *.midi")]
        )
        added = self._import_midi_files(list(paths))
        if added:
            self.refresh_music_list()
            self.update_status(f"{added} MIDI imported")

    # ================= UPDATE CHECK =================

    def _check_for_update(self):
        try:
            remote = fetch_remote_version()
            local = str(load_bundled_info().get("version", "0"))
            if is_newer_version(remote, local):
                self.after(0, lambda: self._show_update_banner(remote))
        except Exception:
            pass                                 # offline or GitHub unreachable: stay silent

    def _show_update_banner(self, version):
        self.update_btn.configure(text=f"🎉 New version v{version}")
        self.update_btn.pack(fill="x", padx=15, pady=(0, 4), before=self.add_sheet_btn)

    # ================= CORE =================

    def change_instrument(self, choice):
        log.info("Instrument changed: %s", choice)
        self._preload_instrument(choice)
        self.current_instrument = choice
        if choice in UNSTABLE_INSTRUMENTS:
            self.update_status(f"{choice} — Not stable, may have issues")
        else:
            self.update_status(f"Instrument: {choice}")

    def _prebuild_settings(self):
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self, self.settings_path)
        return self.settings_dialog

    def open_settings(self):
        self._prebuild_settings().show()

    def update_status(self, message):
        if hasattr(self, '_status_after_id'):
            try:
                self.after_cancel(self._status_after_id)
            except:
                pass

        self.status_label.configure(text=message)
        self._status_after_id = self.after(3000, lambda: self.status_label.configure(text="Ready"))

    # def _should_show_stop_hint(self):
    #     try:
    #         with open(self.settings_path, "r", encoding="utf-8") as f:
    #             data = json.load(f)
    #         return not data["settings"][0].get("hide_stop_hint", False)
    #     except Exception:
    #         return True

    # ================= KEY HANDLING =================

    def on_key_press(self, event):
        """Keys pressed while this window has focus (the game uses the global watcher instead)."""
        if self._typing_in_entry():
            return

        if self.is_playing:
            if event.keysym == "Escape" or event.char == '"':
                self.stop_playback()
            return

        key = event.char.lower()
        if key in self.buttons:
            self.trigger_button(key, show_note=True)

    def press_key(self, key):
        """Called from worker threads: the sound plays right away (pygame is thread-safe),
        only the animation goes through the queue to the UI thread."""
        if key in self.buttons:
            self.play_sound(key)
            self.key_queue.put(key)

    def process_key_queue(self):
        try:
            while not self.key_queue.empty():
                key = self.key_queue.get_nowait()
                self.start_animation(key)
        except queue.Empty:
            pass
        if self.processing:
            self.after(5, self.process_key_queue)

    def trigger_button(self, key, show_note=False):
        self.play_sound(key)
        self.start_animation(key)
        if show_note and not self.is_playing:
            note = NOTE_NAMES.get(key, "")
            if note:
                self._show_note(key, note)

    def _get_sound(self, instrument, index):
        cache_key = (instrument, index)

        
        sound = self.sound_cache.get(cache_key)
        if sound is None:
            path = os.path.join(self.sounds_dir, instrument, f"{index}.mp3")
            if not os.path.exists(path):
                return None
            sound = pygame.mixer.Sound(path)
            self.sound_cache[cache_key] = sound

            if not os.path.exists(path):
                if cache_key not in self._missing_sounds:
                    self._missing_sounds.add(cache_key)
                    log.warning("Sound file missing: %s", path)
                return None
        return sound

    def _preload_instrument(self, instrument):
        def worker():
            for index in range(21):
                try:
                    self._get_sound(instrument, index)
                except Exception:
                    pass
        threading.Thread(target=worker, daemon=True).start()

    def play_sound(self, key):
        if not self.current_instrument:
            return
        index = KEY_INDEX.get(key)
        if index is None:
            return
        try:
            sound = self._get_sound(self.current_instrument, index)
            if sound:
                sound.play()
        except Exception as e:
            print(f"Error playing sound: {e}")

    # ================= ANIMATION =================

    def start_animation(self, key):
        if self.keypad is not None:
            self.keypad.pulse(key)

    # ================= PLAYBACK =================

    def _get_target_window(self):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                s = json.load(f)
            return s["settings"][0].get("target_window", "")
        except Exception:
            return ""

    def _is_target_focused(self, target_title):
        return get_foreground_info()[0] == target_title

    def _wait_for_focus(self, target_title):
        while not self._is_target_focused(target_title):
            if not self.is_playing:
                return False
            time.sleep(0.1)
        return True

    def _sleep(self, seconds):
        """Sleep that wakes up immediately when playback is stopped. False = stopped."""
        end = time.perf_counter() + seconds
        while self.is_playing:
            remaining = end - time.perf_counter()
            if remaining <= 0:
                return True
            time.sleep(min(remaining, 0.02))
        return False

    def play_here(self):
        if not self.selected_music_name:
            self.update_status("Please select a music file")
            return
        if self.is_playing:
            self.stop_playback()
            return
        self._maybe_show_hint(mode="here")

    def play_game(self):
        if not self.selected_music_name:
            self.update_status("Please select a music file")
            return
        if self.is_playing:
            self.stop_playback()
            return
        target = self._get_target_window()
        if not target:
            log.warning("Play at Game pressed but no target window is set")
            self.update_status("No window selected — set it in Settings")
            return
        windows = gw.getWindowsWithTitle(target)
        log.info("Play at Game pressed | target=%r | matching windows=%d", target, len(windows))
        if not windows:
            log.warning("Target window not found: %r", target)
            self.update_status("Window not found: open the game first")
            return
        self._maybe_show_hint(mode="game")

    def _maybe_show_hint(self, mode):
        def show_stop_hint():
            if self._hint_enabled("hide_stop_hint"):
                HintDialog(self, self.settings_path, "hide_stop_hint",
                           title="How to Stop",
                           heading="Music is about to start playing!",
                           text='To stop playback at any time, press  ESC  (or  "  ).\n'
                                "It works even while the game window has focus.",
                           ok_text="OK, Start", on_ok=lambda: self.start_playback(mode), height=210)
            else:
                self.start_playback(mode)

        if mode == "game" and self._hint_enabled("hide_instrument_hint"):
            HintDialog(self, self.settings_path, "hide_instrument_hint",
                       title="Before You Start",
                       heading="Open your instrument first!",
                       text="Take out your instrument in the game (Windsong Lyre, etc.) so the note "
                            "keys are visible on screen.\n\n"
                            "After pressing OK, click once on the game window so it gets focus. "
                            "Playback starts as soon as the game is focused.",
                       ok_text="OK", on_ok=show_stop_hint, height=290)
        else:
            show_stop_hint()

    def start_playback(self, mode):
        self.is_playing = True
        self._play_generation += 1
        generation = self._play_generation
        self.key_map = self._load_key_map()
        self._sent_chords = 0
        self._sent_keys = 0
        self.play_indicator.configure(text="PLAYING  ·  press ESC to stop")
        self.play_here_btn.configure(text="⏹ Stop", command=self.stop_playback)
        self.play_game_btn.configure(text="⏹ Stop", command=self.stop_playback)
        self._start_stop_watcher(generation)
        self.play_thread = threading.Thread(target=self._playback_worker, args=(mode, generation), daemon=True)
        self.play_thread.start()

    def stop_playback(self, message="Stopped"):
        log.info("Playback stopped: %s", message)
        log.info("Stop key pressed")
        self.is_playing = False
        self._play_generation += 1               # retires the worker and the stop-key watcher
        self.play_indicator.configure(text="")
        self.bpm_label.configure(text="")
        self.play_here_btn.configure(text="Play Here", command=self.play_here)
        self.play_game_btn.configure(text="Play at Game", command=self.play_game)
        self.update_status(message)

    def _finish_playback(self, generation, message):
        if generation == self._play_generation:  # ignore threads of an older playback
            self.stop_playback(message or "Stopped")

    def _start_stop_watcher(self, generation):
        """Own thread that polls ESC (and the '"' key) for the whole playback. It does not depend
        on window focus or on keyboard hooks, so it also works while the game is in front."""
        if not hasattr(ctypes, "windll"):
            return
        combos = get_stop_key_combos()

        def watcher():
            user32 = ctypes.windll.user32
            # ignore a key that is already held down (e.g. ESC that just closed a dialog)
            while generation == self._play_generation and stop_keys_pressed(user32, combos):
                time.sleep(0.01)
            while generation == self._play_generation and self.is_playing:
                if stop_keys_pressed(user32, combos):
                    self.is_playing = False      # every playback loop checks this flag
                    return
                time.sleep(0.005)

        threading.Thread(target=watcher, daemon=True).start()

    def _playback_worker(self, mode, generation):
        message = None
        try:
            path = os.path.join(self.sheets_dir, self.selected_music_name)  # type: ignore
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not data:
                raise ValueError("Empty music file")
            target_title = self._get_target_window() if mode == "game" else ""
            sheet_format = next((k for k in ("notes", "columns", "songNotes") if k in data[0]), "unknown")
            _, exe_name, _ = get_foreground_info()
            log.info("Playback started | mode=%s | song=%s | format=%s | instrument=%s | target=%r | "
                     "foreground app=%s | keyboard layout=%s",
                     mode, self.selected_music_name, sheet_format, self.current_instrument,
                     target_title, exe_name, describe_active_layout())
            if "notes" in data[0]:
                self.current_bpm = None
                self.after(0, lambda: self.bpm_label.configure(text=""))
                self._play_notes_format(data[0]["notes"], mode, target_title)
            elif "columns" in data[0]:
                bpm = data[0].get("bpm", 120)
                self.current_bpm = bpm
                self.after(0, lambda: self.bpm_label.configure(text=f"{bpm} BPM"))
                self._play_columns_format(data[0]["columns"], bpm, mode, target_title)
            elif "songNotes" in data[0]:
                bpm = data[0].get("bpm", 120)
                self.current_bpm = bpm
                self.after(0, lambda: self.bpm_label.configure(text=f"{bpm} BPM"))
                self._play_song_notes_format(data[0]["songNotes"], mode, target_title)
            else:
                raise ValueError(f"Unknown format, keys={list(data[0].keys())}")
            if self.is_playing:                  # still playing at the end = the song finished by itself
                message = "Finished"
        except FileNotFoundError:
            log.error("Sheet file not found: %s", self.selected_music_name)
            message = "File not found"
        except json.JSONDecodeError:
            log.error("Invalid JSON in sheet: %s", self.selected_music_name)
            message = "Invalid JSON"
        except Exception as e:
            log.exception("Playback error")
            message = f"Error: {str(e)[:60]}"
        finally:
            log.info("Playback ended | result=%s | chords sent=%d | keys sent=%d",
                     message or "stopped", self._sent_chords, self._sent_keys)
            if mode == "game" and self._sent_chords == 0:
                log.warning("No keys were sent to the game (the game window was probably never focused)")
            try:
                self.after(0, lambda m=message: self._finish_playback(generation, m))
            except Exception:
                pass

    def _play_columns_format(self, columns, bpm, mode, target_title=""):
        bps = bpm / 60
        wait = 1 / bps
        min_wait = MIN_EVENT_GAP_MS / 1000
        for column in columns:
            if not self.is_playing:
                break
            if mode == "game" and target_title and not self._is_target_focused(target_title):
                if not self._pause_until_focused(target_title):
                    break
            tempo = TEMPO_DICT.get(column[0], 1)
            wait_time = max(wait / tempo, min_wait)
            if not column[1]:
                if not self._sleep(wait_time):
                    break
                continue
            keys_to_press = []
            for note in column[1]:
                note_num = str(note[0])
                if note_num in NUMBERS:
                    idx = NUMBERS.index(note_num)
                    keys_to_press.append(KEYS[idx])
            if not self.is_playing:
                break
            self._send_keys(keys_to_press, mode)
            if not self._sleep(wait_time):
                break

    def _send_keys(self, keys, mode):
        if not self.is_playing:
            return
        if mode == "here":
            for key in keys:
                self.press_key(key)
        else:
            real_keys = [str(self.key_map.get(key, key)) for key in keys]
            if self._sent_chords == 0:
                _, exe_name, _ = get_foreground_info()
                log.info("First chord sent to game | keys=%s | foreground app=%s | keyboard layout=%s",
                         real_keys, exe_name, describe_active_layout())
            for key in real_keys:
                pyautogui.keyDown(key)
            for key in real_keys:
                pyautogui.keyUp(key)
            for key in keys:
                self.key_queue.put(key)          # animation uses the default key names
        self._sent_chords += 1
        self._sent_keys += len(keys)

    def _run_timeline(self, events, mode, target_title=""):
        """events: {time_ms: [keys]}. Plays them on a real-time clock. The game window focus is only
        checked right before a chord is sent, and playback pauses while it is lost."""
        events = merge_close_events(events)
        if events:
            log.info("Timeline ready | %d chords | %.1f s", len(events), max(events) / 1000)
        start = time.perf_counter()
        for note_time in sorted(events):
            while True:
                if not self.is_playing:
                    return
                remaining = note_time / 1000 - (time.perf_counter() - start)
                if remaining > 0:
                    time.sleep(min(remaining, 0.005))
                    continue
                if mode == "game" and target_title and not self._is_target_focused(target_title):
                    pause_start = time.perf_counter()
                    if not self._pause_until_focused(target_title):
                        return
                    start += time.perf_counter() - pause_start   # don't skip notes after a pause
                    continue
                break
            self._send_keys(events[note_time], mode)

    def _play_notes_format(self, notes, mode, target_title=""):
        events = {}
        for note in notes:
            index, time_ms = int(note[0]), int(note[1])
            if 0 <= index < len(KEY_ORDER):
                keys = events.setdefault(time_ms, [])
                if KEY_ORDER[index] not in keys:
                    keys.append(KEY_ORDER[index])
        self._run_timeline(events, mode, target_title)

    def _play_song_notes_format(self, notes, mode, target_title=""):
        if not notes:
            return

        first_time = min(note.get("time", 0) for note in notes)
        events = {}
        for note in notes:
            key_name = note.get("key", "")
            if "Key" not in key_name:
                continue
            key = SKY_KEY_MAP.get(key_name.split("Key")[-1])
            if not key:
                continue
            time_ms = note.get("time", 0) - first_time
            keys = events.setdefault(time_ms, [])
            if key not in keys:
                keys.append(key)
        self._run_timeline(events, mode, target_title)


    def report_callback_exception(self, exc, val, tb):
        """Tkinter swallows errors inside callbacks: this puts them in the log."""
        log.error("Tkinter callback error", exc_info=(exc, val, tb))

    def _hint_enabled(self, setting_key):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return not data["settings"][0].get(setting_key, False)
        except Exception:
            return True

    def _load_key_map(self):
        """default key -> key set in Settings > Key Bindings (what is really pressed in the game)."""
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                saved = json.load(f)["settings"][0].get("keys", "").split()
        except Exception:
            saved = []
        mapping = {default: (saved[i] if i < len(saved) else default)
                   for i, default in enumerate(KEY_ORDER)}
        changed = {d: c for d, c in mapping.items() if d != c}
        if changed:
            log.info("Custom key bindings in use: %s", changed)
        unknown = [c for c in mapping.values() if c not in pyautogui.KEYBOARD_KEYS]
        if unknown:
            log.warning("Keys unknown to pyautogui (they will be ignored in game): %s", unknown)
        return mapping

    def _pause_until_focused(self, target_title):
        """Game window is not focused: wait until it is. Returns False if playback was stopped."""
        _, exe_name, _ = get_foreground_info()
        log.warning("Game window not focused (foreground app: %s) - waiting", exe_name or "unknown")
        self.after(0, lambda: self.update_status("Paused — focus lost"))
        self.after(0, lambda: self.play_indicator.configure(text="WAITING  ·  click on the game window"))
        started = time.perf_counter()
        if not self._wait_for_focus(target_title):
            log.info("Stopped while waiting for the game window")
            return False
        log.info("Game window focused after %.1f s", time.perf_counter() - started)
        self.after(0, lambda: self.update_status("Resumed"))
        self.after(0, lambda: self.play_indicator.configure(text="PLAYING  ·  press ESC to stop"))
        return True

    def destroy(self):
        self.processing = False
        self.is_playing = False
        self._play_generation += 1
        if self.play_thread and self.play_thread.is_alive():
            self.play_thread.join(timeout=1)
        super().destroy()


if __name__ == "__main__":
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass

    admin = bool(check_admin())
    log_system_info(load_bundled_info().get("version", "?"), admin)
    if not admin:
        log.warning("Not running as administrator - Play at Game may not work")
    ctk.set_appearance_mode(APPEARANCE_MODE)
    app = App()
    app.mainloop()