import customtkinter as ctk
import datetime
import json
import os
import webbrowser
import threading
import time
import sys
from typing import Any, Dict

from theme import *
from logger import log, get_log_path
from window_utils import list_open_windows, get_window_icon, is_game_window

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    requests = None
    HAS_REQUESTS = False


def resource_path(relative_path):
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS # type: ignore
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


GITHUB_RAW_VERSION_URL = (
    "https://raw.githubusercontent.com/MERT-CKR/Genshin-AutoLyrePlayer/main/settings.json"
)
GITHUB_REPO_URL   = "https://github.com/MERT-CKR/Genshin-AutoLyrePlayer"
DISCORD_URL       = "https://discord.gg/luvica0"
GITHUB_SPONSORS   = "https://github.com/sponsors/MERT-CKR"

KEY_LAYOUT = [
    ["q", "w", "e", "r", "t", "y", "u"],
    ["a", "s", "d", "f", "g", "h", "j"],
    ["z", "x", "c", "v", "b", "n", "m"],
]

ICON_GITHUB    = "⌥"
ICON_DISCORD   = "◈"
ICON_SOPONSORS = "🤍"
ICON_SAVE      = "💾"
ICON_RESET     = "↺"

WINDOW_WIDTH = 780
WINDOW_HEIGHT = 680

# Tab icons come from the Segoe MDL2 Assets font (ships with Windows 10 / 11).
# It is monochrome and looks the same on every PC, unlike emoji.
ICON_FONT = "Segoe MDL2 Assets"
GLYPH_SETTINGS = "\uE713"
GLYPH_UPDATES = "\uE895"
GLYPH_KEYBOARD = "\uE765"
GLYPH_HELP = "\uE897"
GLYPH_ABOUT = "\uE946"
GLYPH_CAT = "\uE734"

FAQ_ITEMS = [
    ("How do I play a song in the game?",
     "1.  Run the app as Administrator (it asks automatically).\n"
     "2.  Start Genshin Impact and enter the world (windowed or borderless is fine).\n"
     "3.  Settings → Key Bindings → Select Game Window → choose “Genshin Impact” → Select.\n"
     "     You only need to do this once.\n"
     "4.  In the game, take out your instrument (Windsong Lyre, etc.) so the note keys are on screen.\n"
     "5.  In the app, pick the same instrument and a song, then press Play at Game.\n"
     "6.  Click once on the game window so it has focus. Playback starts as soon as the game is focused.\n"
     "7.  Press ESC (or \") at any time to stop."),
    ("What is “focus” and how do I use it?",
     "Focus means which window is active, the one that receives your keyboard input. The app sends the "
     "note keys to Genshin Impact, and Windows only delivers them to the window that has focus.\n\n"
     "•  After pressing Play at Game, click once anywhere on the game window. Playback starts as soon as "
     "the game has focus.\n"
     "•  If you Alt-Tab or click another window, playback pauses by itself and the app shows "
     "“WAITING · click on the game window”. Click the game again and it continues where it stopped. "
     "No notes are skipped.\n"
     "•  ESC stops playback no matter which window has focus."),
    ("The keys in the game must match the keys in the app",
     "The app presses the keys you set in Settings → Key Bindings. They must be exactly the same as "
     "the instrument keys in the game, otherwise the wrong notes (or nothing) will play.\n\n"
     "Default layout:\n"
     "     Q W E R T Y U\n     A S D F G H J\n     Z X C V B N M\n\n"
     "If you changed the instrument keys in the game, enter the same keys in Settings → Key Bindings "
     "and press Save Keys. A QWERTY-based keyboard layout works best; other layouts "
     "(for example AZERTY) can press different physical keys."),
    ("Which window should I select?",
     "Select “Genshin Impact”. If it is found, it is listed under “Game” at the top. This app's own "
     "windows are never shown. If the game is not in the list, open the game first and reopen the window."),
    ("Nothing happens / the game is silent",
     "•  Check that the app runs as Administrator.\n"
     "•  Check that you selected the “Genshin Impact” window, not another one.\n"
     "•  Click on the game window after pressing Play at Game. While the game is not focused, the "
     "app waits and shows “WAITING · click on the game window”.\n"
     "•  The instrument must be open in the game, with the same keys as in the app.\n"
     "•  “Play Here” plays the sound inside this app. “Play at Game” only sends key presses, so the sound "
     "comes from the game itself."),
    ("Something is broken. What should I send to the developer?",
     "The app writes a log file that records every step (selected window, focus changes, errors, crashes) "
     "together with your keyboard layout and Windows language. Press “Show Log File” below to see app.log "
     "in Explorer, then press “Ask Developer” (Discord: luvica0) and drag the file into the chat, "
     "or attach it to a GitHub issue."),
]


# ══════════════════════════════════════════════════════════════════════════════
# helpers shared with main.py
# ══════════════════════════════════════════════════════════════════════════════
def parse_version(text):
    """'3.10' -> (3, 10). Compares numerically, so 3.10 is newer than 3.5."""
    parts = []
    for chunk in str(text).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer_version(remote, local):
    remote_parts, local_parts = parse_version(remote), parse_version(local)
    size = max(len(remote_parts), len(local_parts))
    remote_parts += (0,) * (size - len(remote_parts))
    local_parts += (0,) * (size - len(local_parts))
    return remote_parts > local_parts


def fetch_remote_version(timeout=5):
    """Version string from the settings.json on GitHub. Raises on any failure."""
    if not HAS_REQUESTS or requests is None:
        raise RuntimeError("'requests' module not installed")
    response = requests.get(GITHUB_RAW_VERSION_URL, timeout=timeout)
    response.raise_for_status()
    return str(response.json()["settings"][0]["version"])


def load_settings(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data["settings"][0] if "settings" in data else {}
    except Exception:
        return {}


def load_bundled_info() -> dict:
    """Version and changelog always come from the settings.json shipped with the app."""
    try:
        with open(resource_path("settings.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data["settings"][0]
    except Exception:
        return {}


def save_settings(path: str, new_keys: dict) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "keys" in new_keys and new_keys["keys"]:
            data["settings"][0]["keys"] = new_keys["keys"]
        if "target_window" in new_keys:
            data["settings"][0]["target_window"] = new_keys["target_window"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Save error: {e}")
        return False

def save_values(path: str, values: dict) -> bool:
    """Writes any number of keys into settings[0], leaving everything else untouched."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["settings"][0].update(values)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Save error: {e}")
        return False


def get_cat_settings(path: str) -> dict:
    settings = load_settings(path)
    position = settings.get("cat_position", "center")
    arm = settings.get("cat_arm", "thick")
    return {
        "enabled": bool(settings.get("cat_enabled", True)),
        "position": position if position in ("center", "right") else "center",
        "arm": arm if arm in ("thick", "thin") else "thick",
    }


# ══════════════════════════════════════════════════════════════════════════════
class WindowPickerDialog(ctk.CTkToplevel):
    WIDTH, HEIGHT = 480, 620
    ICON_SIZE = 24

    def __init__(self, parent, on_select):
        super().__init__(parent)
        begin_draw(self)
        self.on_select = on_select
        self.selected_title = None
        self.rows = {}
        self._images = []                    # keep references, or the icons disappear
        self.title("Select Game Window")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.transient(parent)
        self.grab_set()
        px = parent.winfo_x() + (parent.winfo_width() - self.WIDTH) // 2
        py = parent.winfo_y() + (parent.winfo_height() - self.HEIGHT) // 2
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}+{max(px, 0)}+{max(py, 0)}")

        info = ctk.CTkFrame(self, fg_color=ACCENT_SOFT, corner_radius=10)
        info.pack(fill="x", padx=20, pady=(18, 10))
        ctk.CTkLabel(info, text="Select the “Genshin Impact” game window",
                     font=ctk.CTkFont("Segoe UI", 14, "bold"), text_color=TEXT).pack(pady=(12, 2))
        ctk.CTkLabel(info, text="After pressing Select, click once on the game window\n"
                                "so it gets focus. Playback starts when the game is focused.",
                     font=ctk.CTkFont("Segoe UI", 12), text_color=MUTED,
                     justify="center").pack(pady=(0, 12))

        self.listbox = ctk.CTkScrollableFrame(self, fg_color=SIDEBAR, **SCROLL_STYLE)
        self.listbox.pack(fill="both", expand=True, padx=20)

        self.select_btn = ctk.CTkButton(self, text="✓ Select", width=160, height=38, fg_color=ACCENT,
                                        hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                                        state="disabled", command=self._confirm)
        self.select_btn.pack(pady=14)

        self._load_windows()
        self.bind("<Escape>", lambda e: self.destroy())
        end_draw(self)

    def _load_windows(self):
        try:
            windows = list_open_windows()
            game = [w for w in windows if is_game_window(w["title"])]
            others = sorted((w for w in windows if not is_game_window(w["title"])),
                            key=lambda w: w["title"].lower())
            log.info("Window picker opened | %d windows listed | Genshin Impact found: %s",
                     len(windows), bool(game))
            icon_bg = tuple(int(CARD[i:i + 2], 16) for i in (1, 3, 5))

            if game:
                self._add_header("🎮  Game", ACCENT)
                for window in game:
                    self._add_row(window, icon_bg)
                if others:
                    self._add_header("Other windows", SUBTLE)
            else:
                ctk.CTkLabel(self.listbox, text="Genshin Impact window not found. Open the game first, "
                                                "then reopen this window.",
                             font=ctk.CTkFont("Segoe UI", 11), text_color=WARNING,
                             wraplength=380, justify="left").pack(anchor="w", padx=8, pady=(6, 8))
            for window in others:
                self._add_row(window, icon_bg)
        except Exception as e:
            log.exception("Could not list windows")
            ctk.CTkLabel(self.listbox, text=f"Error: {e}", text_color=DANGER).pack()

    def _add_header(self, text, color):
        ctk.CTkLabel(self.listbox, text=text, font=ctk.CTkFont("Segoe UI", 12, "bold"),
                     text_color=color).pack(anchor="w", padx=8, pady=(8, 4))

    def _add_row(self, window, icon_bg):
        title = window["title"]
        row = ctk.CTkFrame(self.listbox, fg_color=CARD, corner_radius=8,
                           border_width=2, border_color=BORDER)
        row.pack(fill="x", pady=2, padx=2)

        image = get_window_icon(window, size=32, bg_rgb=icon_bg)
        if image is not None:
            ctk_image = ctk.CTkImage(light_image=image, size=(self.ICON_SIZE, self.ICON_SIZE))
            self._images.append(ctk_image)
            icon = ctk.CTkLabel(row, image=ctk_image, text="", width=self.ICON_SIZE)
        else:
            icon = ctk.CTkLabel(row, text="▫", width=self.ICON_SIZE, text_color=SUBTLE)
        icon.pack(side="left", padx=(10, 8), pady=8)

        shown = title if len(title) <= 48 else title[:47] + "…"
        label = ctk.CTkLabel(row, text=shown, anchor="w", text_color=TEXT,
                             font=ctk.CTkFont("Segoe UI", 12))
        label.pack(side="left", fill="x", expand=True, padx=(0, 10))

        for widget in (row, icon, label):
            widget.bind("<Button-1>", lambda e, t=title: self._select(t))
            widget.bind("<Double-Button-1>", lambda e, t=title: (self._select(t), self._confirm()))
        self.rows[title] = row

    def _select(self, title):
        if self.selected_title in self.rows:
            self.rows[self.selected_title].configure(border_color=BORDER)
        self.selected_title = title
        self.rows[title].configure(border_color=ACCENT)
        self.select_btn.configure(state="normal")

    def _confirm(self):
        if not self.selected_title:
            return
        log.info("Target window selected: %r (is Genshin Impact: %s)",
                 self.selected_title, is_game_window(self.selected_title))
        self.on_select(self.selected_title)
        self.destroy()


class NavTab(ctk.CTkFrame):
    """One tab button: monochrome Segoe MDL2 icon + text."""
    def __init__(self, parent, glyph, text, command):
        super().__init__(parent, fg_color="transparent", corner_radius=10)
        self.command = command
        self.active = False
        self.icon = ctk.CTkLabel(self, text=glyph, width=22, text_color=MUTED,
                                 font=ctk.CTkFont(ICON_FONT, 15))
        self.icon.pack(side="left", padx=(14, 6), pady=9)
        self.label = ctk.CTkLabel(self, text=text, text_color=MUTED,
                                  font=ctk.CTkFont("Segoe UI", 13, "bold"))
        self.label.pack(side="left", padx=(0, 16))
        for widget in (self, self.icon, self.label):
            widget.bind("<Button-1>", lambda e: self.command())
            widget.bind("<Enter>", lambda e: self._paint(True))
            widget.bind("<Leave>", lambda e: self._paint(self._pointer_inside()))
        try:
            self.configure(cursor="hand2")
        except Exception:
            pass

    def _pointer_inside(self):
        x, y = self.winfo_pointerxy()
        left, top = self.winfo_rootx(), self.winfo_rooty()
        return left <= x < left + self.winfo_width() and top <= y < top + self.winfo_height()

    def _paint(self, hovered):
        if self.active:
            fill, icon_color, text_color = ACCENT_SOFT, ACCENT, TEXT
        elif hovered:
            fill, icon_color, text_color = HOVER_COLOR, TEXT, TEXT
        else:
            fill, icon_color, text_color = "transparent", MUTED, MUTED
        self.configure(fg_color=fill)
        self.icon.configure(text_color=icon_color)
        self.label.configure(text_color=text_color)

    def set_active(self, active):
        self.active = active
        self._paint(self._pointer_inside())


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent, settings_path: str):
        super().__init__(parent)
        self.withdraw()                    # built once at startup, then only shown/hidden
        self._opening = False
        self.parent_window = parent

        self.settings_path = settings_path
        self.settings      = load_settings(settings_path)
        bundled = load_bundled_info()
        self.settings["version"] = bundled.get("version", self.settings.get("version", "?"))
        self.settings["changelog"] = bundled.get("changelog", self.settings.get("changelog", ""))
        self.key_entries   = {}   # key_name → CTkEntry widget
        self._checking = False
        self._last_check = 0.0
        self.current_page = None

        # ── window ─────────────────────────────────────────────────────────
        self.title("Settings")
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.transient(parent)

        self._build()
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self.bind("<Escape>", lambda e: self.hide())
        self.bind("<Unmap>", self._on_minimize)
        self.bind("<Map>", self._on_restore)

    def show(self):
        self._refresh()
        begin_draw(self)                   # invisible while it is mapped and drawn...
        self.update_idletasks()
        parent = self.parent_window
        px = parent.winfo_x() + (parent.winfo_width()  - WINDOW_WIDTH) // 2
        py = parent.winfo_y() + (parent.winfo_height() - WINDOW_HEIGHT) // 2
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+{max(px, 0)}+{max(py, 0)}")
        self._opening = True
        self.deiconify()
        end_draw(self)                     # ...then everything appears at once
        self._opening = False
        self.lift()
        self.focus_set()
        self.after(400, lambda: self._check_updates(auto=True))   # every time the window opens (max once per 5 min)

    def _on_minimize(self, event=None):
        if event is not None and event.widget is not self:
            return
        if self.state() == "withdrawn":          # closed with hide(), not minimized
            return
        try:
            self.attributes("-alpha", 0.0)       # invisible while minimized / being restored
        except Exception:
            pass

    def _on_restore(self, event=None):
        if event is not None and event.widget is not self:
            return
        if self._opening:                        # show() already handles its own fade-in
            return
        self.update()                            # let every widget finish drawing while invisible
        self.after(40, lambda: self.attributes("-alpha", 1.0))

    def hide(self):
        self.withdraw()

    def _refresh(self):
        """Re-read the saved settings every time the window is shown."""
        self.settings = load_settings(self.settings_path)
        bundled = load_bundled_info()
        self.settings["version"] = bundled.get("version", self.settings.get("version", "?"))
        self.settings["changelog"] = bundled.get("changelog", self.settings.get("changelog", ""))
        self._update_target_state()
        self._show_page("updates")           # the window always opens on the Updates tab
        saved_keys = self.settings.get("keys", "").split()
        flat_defaults = [key for row in KEY_LAYOUT for key in row]
        for index, key in enumerate(flat_defaults):
            entry = self.key_entries[key]
            entry.delete(0, "end")
            entry.insert(0, (saved_keys[index] if index < len(saved_keys) else key).upper())
            entry.configure(border_color=BORDER)
        self._keybind_status.configure(text="")
        self._load_cat_controls()

    def _build(self):
        header = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        ctk.CTkLabel(header, text=GLYPH_SETTINGS, font=ctk.CTkFont(ICON_FONT, 20),
                     text_color=ACCENT).pack(side="left", padx=(24, 10))
        ctk.CTkLabel(header, text="Settings", font=ctk.CTkFont("Segoe UI", 20, "bold"),
                     text_color=TEXT).pack(side="left")

        ver = self.settings.get("version", "?")
        ctk.CTkLabel(
            header,
            text=f"v{ver}",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=MUTED,
            fg_color=CARD,
            corner_radius=8,
            padx=10, pady=4
        ).pack(side="right", padx=20)

        self.tab_bar = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=12)
        self.tab_bar.pack(fill="x", padx=16, pady=(10, 6))
        self.tab_inner = ctk.CTkFrame(self.tab_bar, fg_color="transparent")
        self.tab_inner.pack(pady=0)          # fill yok = ortada durur

        body = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        body.pack(fill="both", expand=True, padx=16)

        self.pages = {}
        self.nav_tabs = {}
        tabs = [
            ("updates", GLYPH_UPDATES, "Updates", self._build_updates),
            ("keys", GLYPH_KEYBOARD, "Key Bindings", self._build_keybindings),
            ("cat", GLYPH_CAT, "Bongo Cat", self._build_cat),
            ("faq", GLYPH_HELP, "FAQ", self._build_faq),
            ("about", GLYPH_ABOUT, "About", self._build_about),
        ]
        for name, glyph, text, builder in tabs:
            nav = NavTab(self.tab_inner, glyph, text, lambda n=name: self._show_page(n))   # parent: tab_inner
            nav.pack(side="left", padx=6, pady=6)                                          # simetrik padx
            page = ctk.CTkFrame(body, fg_color=BG, corner_radius=0)
            builder(page)
            self.pages[name] = page
            self.nav_tabs[name] = nav
        self._show_page("updates")

    def _show_page(self, name):
        for key, page in self.pages.items():
            if key == name:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for key, nav in self.nav_tabs.items():
            nav.set_active(key == name)
        self.current_page = name

    def _update_target_state(self):
        """Warns until a game window has been chosen."""
        target = self.settings.get("target_window") or ""
        if target:
            self._window_label.configure(text=f"Target: {target}", text_color=SUBTLE)
            self._pick_btn.configure(border_color=BORDER, border_width=1)
        else:
            self._window_label.configure(
                text="⚠  No game window selected yet. Press “Select Game Window” and choose "
                     "“Genshin Impact”, otherwise Play at Game cannot work.",
                text_color=WARNING, wraplength=620, justify="center")
            self._pick_btn.configure(border_color=WARNING, border_width=2)

    # ══════════════════════════════════════════════════════════════════════════
    # 1. KEY BINDINGS TAB
    # ══════════════════════════════════════════════════════════════════════════
    def _build_keybindings(self, tab):
        current_keys_str = self.settings.get("keys", "q w e r t y u a s d f g h j z x c v b n m")
        current_keys     = current_keys_str.split()

        flat_defaults = []
        for row in KEY_LAYOUT:
            flat_defaults.extend(row)

        ctk.CTkLabel(
            tab,
            text="Click any box and type a key to rebind. Press Save to apply.",
            font=ctk.CTkFont("Segoe UI", 12),
            text_color=MUTED
        ).pack(pady=(10, 6))

        grid_frame = ctk.CTkFrame(tab, fg_color=SIDEBAR, corner_radius=12)
        grid_frame.pack(padx=20, pady=(4, 12))
        ctk.CTkFrame(grid_frame, fg_color="transparent", height=8).grid(row=3, column=0, columnspan=7)

        for r, row in enumerate(KEY_LAYOUT):
            for c, default_key in enumerate(row):
                flat_idx = r * 7 + c
                current_binding = current_keys[flat_idx] if flat_idx < len(current_keys) else default_key

                cell = ctk.CTkFrame(grid_frame, fg_color="transparent", width=76, height=92)
                cell.grid(row=r, column=c, padx=6, pady=0)
                cell.grid_propagate(False)

                ctk.CTkLabel(
                    cell,
                    text=default_key.upper(),
                    font=ctk.CTkFont("Segoe UI", 9),
                    text_color=SUBTLE
                ).place(relx=0.5, y=4, anchor="n")

                # square key cap (small corner radius instead of a pill)
                entry = ctk.CTkEntry(
                    cell,
                    width=64,
                    height=64,
                    corner_radius=12,
                    fg_color=CARD,
                    border_color=BORDER,
                    border_width=2,
                    text_color=TEXT,
                    font=ctk.CTkFont("Segoe UI", 15, "bold"),
                    justify="center"
                )
                entry.insert(0, current_binding.upper())
                entry.place(relx=0.5, rely=0.64, anchor="center")

                def make_validate(e=entry, dk=default_key, idx=flat_idx):
                    def on_key(event, ent=e, i=idx):
                        if event.keysym in ("Tab", "Return", "Escape"):
                            return
                        char = event.char
                        if char and char.isprintable() and len(char) == 1:
                            ent.delete(0, "end")
                            ent.insert(0, char.upper())
                            ent.configure(border_color=ACCENT)
                            next_key = flat_defaults[i + 1] if i + 1 < len(flat_defaults) else None
                            if next_key and next_key in self.key_entries:
                                self.after(10, lambda: self.key_entries[next_key].focus_set())
                        return "break"
                    e.bind("<KeyPress>", on_key)
                    e.bind("<FocusIn>",  lambda ev, en=e: en.configure(border_color=ACCENT))
                    e.bind("<FocusOut>", lambda ev, en=e: en.configure(border_color=BORDER))
                make_validate()

                self.key_entries[default_key] = entry

        btn_row = ctk.CTkFrame(tab, fg_color="transparent")
        btn_row.pack(pady=12)

        ctk.CTkButton(
            btn_row,
            text=f"{ICON_RESET}  Reset to Default",
            width=160, height=38,
            font=ctk.CTkFont("Segoe UI", 13),
            command=self._reset_keys,
            **NEUTRAL_BUTTON
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            btn_row,
            text=f"{ICON_SAVE}  Save Keys",
            width=160, height=38,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color=ON_ACCENT,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            command=self._save_keys
        ).pack(side="left", padx=8)

        self._keybind_status = ctk.CTkLabel(
            tab, text="", text_color=SUCCESS, font=ctk.CTkFont("Segoe UI", 12)
        )
        self._keybind_status.pack()

        btn_row2 = ctk.CTkFrame(tab, fg_color="transparent")
        btn_row2.pack(pady=(4, 0))

        ctk.CTkButton(btn_row2, text="🎮  Select Game Window", width=190, height=36,
                      font=ctk.CTkFont("Segoe UI", 12),
                      command=self._open_window_picker, **NEUTRAL_BUTTON).pack(side="left", padx=4)

        ctk.CTkButton(btn_row2, text="📂  Open Sheets Folder", width=190, height=36,
                      font=ctk.CTkFont("Segoe UI", 12),
                      command=self._open_sheets_dir, **NEUTRAL_BUTTON).pack(side="left", padx=4)

        self._window_label = ctk.CTkLabel(
            tab, text=f"Target: {self.settings.get('target_window') or 'Not set'}",
            font=ctk.CTkFont("Segoe UI", 11), text_color=SUBTLE
        )
        self._window_label.pack()
        self._pick_btn = btn_row2.winfo_children()[0]     # the "Select Game Window" button
        self._update_target_state()

    def _reset_keys(self):
        for key, entry in self.key_entries.items():
            entry.delete(0, "end")
            entry.insert(0, key.upper())
            entry.configure(border_color=BORDER)
        self._keybind_status.configure(text="↺ Defaults restored (not saved yet)", text_color=WARNING)

    def _save_keys(self):
        flat_defaults = []
        for row in KEY_LAYOUT:
            flat_defaults.extend(row)

        new_bindings = []
        for key in flat_defaults:
            val = self.key_entries[key].get().strip().lower()
            new_bindings.append(val if val else key)

        new_keys_str = " ".join(new_bindings)
        ok = save_settings(self.settings_path, {"keys": new_keys_str})

        if ok:
            self.settings["keys"] = new_keys_str
            self._keybind_status.configure(text="✓ Saved successfully!", text_color=SUCCESS)
        else:
            self._keybind_status.configure(text="❌ Save failed – check file permissions", text_color=DANGER)

        self.after(3000, lambda: self._keybind_status.configure(text=""))

    # ══════════════════════════════════════════════════════════════════════════
    # 2. ABOUT TAB
    # ══════════════════════════════════════════════════════════════════════════
    def _build_about(self, tab):
        from PIL import Image
        from customtkinter import CTkImage

        def load_icon(filename, size):
            try:
                return CTkImage(Image.open(resource_path(f"assets/{filename}")), size=size)
            except Exception:
                return None

        gh_img = load_icon("github.png", size=(50, 50))
        dc_img = load_icon("discord.png", size=(59, 50))
        ver = self.settings.get("version", "?")

        # ── footer first, so it stays anchored to the bottom ───────────────
        footer = ctk.CTkFrame(tab, fg_color="transparent")
        footer.pack(side="bottom", fill="x", pady=(0, 16))
        ctk.CTkFrame(footer, fg_color=DIVIDER, height=1).pack(fill="x", padx=60, pady=(0, 10))
        ctk.CTkLabel(footer, text="Made by Mert Çakır",
                     font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=MUTED).pack()
        ctk.CTkLabel(footer,
                     text=f"© {datetime.datetime.now().year} • Licensed under Apache License Version 2.0",
                     font=ctk.CTkFont("Segoe UI", 9), text_color=SUBTLE).pack(pady=(3, 0))

        # ── title + version ────────────────────────────────────────────────
        ctk.CTkLabel(tab, text="Genshin Auto Instrument Player",
                     font=ctk.CTkFont("Segoe UI", 30, "bold"), text_color=TEXT).pack(pady=(22, 6))
        # ctk.CTkLabel(tab, text=f"v{ver}", font=ctk.CTkFont("Segoe UI", 11, "bold"),
        #              text_color=ACCENT, fg_color=ACCENT_SOFT, corner_radius=8,
        #              padx=12, pady=3).pack()

        # ── description ────────────────────────────────────────────────────
        ctk.CTkLabel(tab,
                     text="An open-source auto-player for Genshin Impact's in-game instruments.\n"
                          "Select a sheet, pick an instrument, and let it play.",
                     font=ctk.CTkFont("Segoe UI", 12), text_color=MUTED,
                     justify="center").pack(pady=(14, 18))

        # ── link cards (2) ─────────────────────────────────────────────────
        links_frame = ctk.CTkFrame(tab, fg_color="transparent")
        links_frame.pack()

        links = [
            {"icon": "⌥", "img": gh_img, "label": "Source Code", "sub": "Source code & releases",
             "url": GITHUB_REPO_URL, "color": "#2ea043"},
            {"icon": "◈", "img": dc_img, "label": "Discord", "sub": "Ask Developer",
             "url": DISCORD_URL, "color": "#5865F2"},
        ]

        for link in links:
            card = ctk.CTkFrame(links_frame, fg_color=SIDEBAR, corner_radius=14,
                                width=180, height=126)
            card.pack(side="left", padx=10, pady=4)
            card.pack_propagate(False)

            if link["img"]:
                ctk.CTkLabel(card, image=link["img"], text="").place(relx=0.5, y=18, anchor="n")
            else:
                ctk.CTkLabel(card, text=link["icon"], font=ctk.CTkFont("Segoe UI", 32),
                             text_color=link["color"]).place(relx=0.5, y=18, anchor="n")

            ctk.CTkLabel(card, text=link["label"], font=ctk.CTkFont("Segoe UI", 13, "bold"),
                         text_color=TEXT).place(relx=0.5, y=77, anchor="n")
            ctk.CTkLabel(card, text=link["sub"], font=ctk.CTkFont("Segoe UI", 10),
                         text_color=SUBTLE).place(relx=0.5, y=99, anchor="n")

            for widget in card.winfo_children():
                widget.bind("<Button-1>", lambda e, u=link["url"]: webbrowser.open(u))
            card.bind("<Button-1>", lambda e, u=link["url"]: webbrowser.open(u))
            try:
                card.configure(cursor="hand2")
            except Exception:
                pass

        # ── changelog box ──────────────────────────────────────────────────
        changelog = self.settings.get("changelog", "")
        if changelog:
            box = ctk.CTkFrame(tab, fg_color=SIDEBAR, corner_radius=12)
            box.pack(padx=40, pady=(22, 0), fill="x")
            ctk.CTkLabel(box, text=f"✨  What's new in v{ver}",
                         font=ctk.CTkFont("Segoe UI", 12, "bold"),
                         text_color=TEXT).pack(pady=(12, 4))
            ctk.CTkLabel(box, text=changelog, font=ctk.CTkFont("Segoe UI", 11),
                         text_color=MUTED, wraplength=460,
                         justify="center").pack(padx=16, pady=(0, 12))



    # ══════════════════════════════════════════════════════════════════════════
    # BONGO CAT TAB
    # ══════════════════════════════════════════════════════════════════════════
    def _build_cat(self, tab):
        ctk.CTkLabel(tab, text="Bongo Cat", font=ctk.CTkFont("Segoe UI", 20, "bold"),
                     text_color=TEXT).pack(pady=(26, 2))
        ctk.CTkLabel(tab, text="The cat sits above the keys and taps along with every note.",
                     font=ctk.CTkFont("Segoe UI", 12), text_color=MUTED).pack(pady=(0, 16))

        card = ctk.CTkFrame(tab, fg_color=SIDEBAR, corner_radius=12)
        card.pack(padx=40, fill="x")

        self._cat_enabled_var = ctk.BooleanVar(value=True)
        holder = self._cat_row(card, "Show Bongo Cat", "Turn the cat on or off")
        ctk.CTkSwitch(holder, text="", width=46, variable=self._cat_enabled_var,
                      progress_color=ACCENT, fg_color=BORDER, button_color=CARD,
                      button_hover_color=HOVER_COLOR, command=self._on_cat_change).pack()

        segment_style: Dict[str, Any] = dict(fg_color=BORDER, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                             unselected_color=CARD, unselected_hover_color=HOVER_COLOR, text_color=TEXT,
                             font=ctk.CTkFont("Segoe UI", 12, "bold"))
        holder = self._cat_row(card, "Position", "Centered above the keys, or off to the right")
        self._cat_position_btn = ctk.CTkSegmentedButton(holder, values=["Center", "Right"],
                                                        command=self._on_cat_change, **segment_style)
        self._cat_position_btn.pack()

        holder = self._cat_row(card, "Arm style", "Thick arms, or a thin line that doesn't cover the keys",
                               last=True)
        self._cat_arm_btn = ctk.CTkSegmentedButton(holder, values=["Thick", "Thin"],
                                                   command=self._on_cat_change, **segment_style)
        self._cat_arm_btn.pack()

        self._cat_status = ctk.CTkLabel(tab, text="", font=ctk.CTkFont("Segoe UI", 12),
                                        text_color=SUCCESS)
        self._cat_status.pack(pady=(14, 0))
        self._load_cat_controls()

    def _cat_row(self, parent, title, subtitle, last=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(14, 14 if last else 0))
        text = ctk.CTkFrame(row, fg_color="transparent")
        text.pack(side="left")
        ctk.CTkLabel(text, text=title, anchor="w", font=ctk.CTkFont("Segoe UI", 13, "bold"),
                     text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(text, text=subtitle, anchor="w", font=ctk.CTkFont("Segoe UI", 11),
                     text_color=SUBTLE).pack(anchor="w")
        holder = ctk.CTkFrame(row, fg_color="transparent")
        holder.pack(side="right")
        return holder

    def _load_cat_controls(self):
        cat = get_cat_settings(self.settings_path)
        self._cat_enabled_var.set(cat["enabled"])
        self._cat_position_btn.set(cat["position"].capitalize())
        self._cat_arm_btn.set(cat["arm"].capitalize())
        self._update_cat_control_state()

    def _update_cat_control_state(self):
        state = "normal" if self._cat_enabled_var.get() else "disabled"
        self._cat_position_btn.configure(state=state)
        self._cat_arm_btn.configure(state=state)

    def _on_cat_change(self, *_):
        self._update_cat_control_state()
        values = {
            "cat_enabled": bool(self._cat_enabled_var.get()),
            "cat_position": self._cat_position_btn.get().lower(),
            "cat_arm": self._cat_arm_btn.get().lower(),
        }
        if save_values(self.settings_path, values):
            self.settings.update(values)
            self.parent_window.apply_cat_settings()      # rebuilds the key layout right away
            self._cat_status.configure(text="✓ Applied", text_color=SUCCESS)
        else:
            self._cat_status.configure(text="❌ Save failed – check file permissions", text_color=DANGER)
        self.after(2000, lambda: self._cat_status.configure(text=""))

    # ══════════════════════════════════════════════════════════════════════════
    # FAQ TAB
    # ══════════════════════════════════════════════════════════════════════════
    def _build_faq(self, tab):
        # footer first, so it stays anchored to the bottom while the cards scroll
        footer = ctk.CTkFrame(tab, fg_color="transparent")
        footer.pack(side="bottom", fill="x", pady=(8, 8))
        # packed from the right: the first button ends up farthest right
        ctk.CTkButton(footer, text="💬  Ask Developer", width=180, height=36,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                      font=ctk.CTkFont("Segoe UI", 12, "bold"),
                      command=lambda: webbrowser.open(DISCORD_URL)).pack(side="right", padx=(8, 6))
        ctk.CTkButton(footer, text="📄  Show Log File", width=170, height=36,
                      font=ctk.CTkFont("Segoe UI", 12),
                      command=self._show_log_file, **NEUTRAL_BUTTON).pack(side="right")
        self._faq_status = ctk.CTkLabel(footer, text="", font=ctk.CTkFont("Segoe UI", 11),
                                        text_color=SUCCESS)
        self._faq_status.pack(side="left", padx=6)

        ctk.CTkFrame(tab, fg_color=DIVIDER, height=1, corner_radius=0).pack(fill="x", pady=(4, 0))
        scroller = ctk.CTkScrollableFrame(tab, fg_color=BG, corner_radius=0,
                                          border_width=0, **SCROLL_STYLE)
        scroller.pack(fill="both", expand=True)
        for question, answer in FAQ_ITEMS:
            card = ctk.CTkFrame(scroller, fg_color=SIDEBAR, corner_radius=12)
            card.pack(fill="x", padx=6, pady=5)
            ctk.CTkLabel(card, text=question, anchor="w", justify="left", wraplength=620,
                         font=ctk.CTkFont("Segoe UI", 13, "bold"),
                         text_color=TEXT).pack(fill="x", padx=16, pady=(12, 4))
            ctk.CTkLabel(card, text=answer, anchor="w", justify="left", wraplength=620,
                         font=ctk.CTkFont("Segoe UI", 12),
                         text_color=MUTED).pack(fill="x", padx=16, pady=(0, 12))

    def _show_log_file(self):
        """Shows app.log in Explorer so it can be dragged into Discord or a GitHub issue."""
        import subprocess
        path = get_log_path()
        log.info("Show log file pressed")
        try:
            if os.path.exists(path):
                subprocess.Popen(f'explorer.exe /select,"{path}"')
            else:
                subprocess.Popen(f'explorer.exe "{os.path.dirname(path)}"')
            self._faq_status.configure(text="app.log selected in Explorer", text_color=SUCCESS)
        except Exception as e:
            self._faq_status.configure(text=f"❌ Error: {str(e)[:30]}", text_color=DANGER)
        self.after(6000, lambda: self._faq_status.configure(text=""))
    # ══════════════════════════════════════════════════════════════════════════
    # 3. UPDATES TAB
    # ══════════════════════════════════════════════════════════════════════════
    def _build_updates(self, tab):
        self._update_frame = tab

        self._update_status_label = ctk.CTkLabel(
            tab,
            text="Check if a new version is available on GitHub.",
            font=ctk.CTkFont("Segoe UI", 13),
            text_color=MUTED
        )
        self._update_status_label.pack(pady=(40, 16))

        self._update_detail = ctk.CTkLabel(
            tab,
            text="",
            font=ctk.CTkFont("Segoe UI", 12),
            text_color=TEXT,
            wraplength=480,
            justify="center"
        )
        self._update_detail.pack(pady=(0, 20))

        self._check_btn = ctk.CTkButton(
            tab,
            text="🔍  Check for Updates",
            width=200, height=42,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color=ON_ACCENT,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            command=self._check_updates
        )
        self._check_btn.pack()

        self._open_gh_btn = ctk.CTkButton(
            tab,
            text="⌥  Open GitHub Releases",
            width=200, height=38,
            font=ctk.CTkFont("Segoe UI", 12),
            command=lambda: webbrowser.open(GITHUB_REPO_URL + "/releases"),
            **NEUTRAL_BUTTON
        )
        self._open_gh_btn.pack(pady=(10, 0))

        ver = self.settings.get("version", "?")
        ctk.CTkLabel(
            tab,
            text=f"Current version: v{ver}",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=SUBTLE
        ).pack(pady=(30, 0))

    def _open_window_picker(self):
        def on_select(title):
            save_settings(self.settings_path, {
                "keys": self.settings.get("keys", ""),
                "target_window": title
            })
            self.settings["target_window"] = title
            self._update_target_state()
        WindowPickerDialog(self, on_select)

    def _open_sheets_dir(self):
        import subprocess
        sheets_dir = os.path.join(os.path.dirname(self.settings_path), "sheets")
        try:
            os.makedirs(sheets_dir, exist_ok=True)
            subprocess.Popen(f'explorer.exe "{sheets_dir}"')
            self._keybind_status.configure(text="✓ Opened in Explorer", text_color=SUCCESS)
        except Exception as e:
            self._keybind_status.configure(text=f"❌ Error: {str(e)[:30]}", text_color=DANGER)
        self.after(3000, lambda: self._keybind_status.configure(text=""))

    def _check_updates(self, auto=False):
        if self._checking:
            return
        if auto and time.time() - self._last_check < 300:    # reopened within 5 minutes: keep the last result
            return
        if not HAS_REQUESTS:
            self._update_status_label.configure(
                text="⚠  'requests' module not installed.",
                text_color=WARNING
            )
            return

        self._checking = True
        self._check_btn.configure(text="⏳  Checking...", state="disabled")
        self._update_status_label.configure(text="Fetching version from GitHub...", text_color=MUTED)
        self._update_detail.configure(text="")
        threading.Thread(target=self._fetch_version, daemon=True).start()

    def _fetch_version(self):
        try:
            remote = fetch_remote_version()
            local = str(self.settings.get("version", "0"))
            self._last_check = time.time()
            log.info("Update check | local=%s | remote=%s", local, remote)

            if is_newer_version(remote, local):
                self.after(0, lambda: self._show_update_result(
                    f"🎉  New version available: v{remote}",
                    SUCCESS, show_open=True
                ))
            else:
                self.after(0, lambda: self._show_update_result(
                    f"✓  You're up to date! (v{local})",
                    SUCCESS, show_open=False
                ))
        except Exception as e:
            log.warning("Update check failed: %s", e)
            message = f"❌  Could not reach GitHub: {str(e)[:60]}"
            self.after(0, lambda m=message: self._show_update_result(m, DANGER, show_open=False))
        finally:
            self._checking = False
            self.after(0, lambda: self._check_btn.configure(
                text="🔍  Check for Updates", state="normal"
            ))
    def _show_update_result(self, msg, color, show_open):
        self._update_status_label.configure(text=msg, text_color=color)
        if show_open:
            self._update_detail.configure(
                text="Click 'Open GitHub Releases' below to download the latest version.",
                text_color=MUTED
            )