# 🎵 Genshin Auto Instrument Player (MIDI & Sheet Auto-Player)

Play music automatically in **Genshin Impact** using sheet files or MIDI files! A lightweight, open-source **Genshin auto instrument player** and **MIDI player** supporting the **Windsong Lyre**, **Floral Zither**, **Vintage Lyre**, **HarmonicKey**, and more.






https://github.com/user-attachments/assets/8869107c-1057-4b79-8d56-09355124b607




<p align="center">
  <img src="assets/Auto_instrument_player.gif" alt="Genshin Auto Lyre and MIDI Player Demo" width="1000"/>
</p>

---

## ✨ Features

- 🎹 **21-Key Genshin Instrument Interface** – Built-in virtual keyboard for practicing and previewing songs locally
- 🎵 **Multi-Instrument Support** – Works with Windsong Lyre, Vintage Lyre, Floral Zither, Old Zither, Leaping Spirit Piano, HarmonicKey, and Drums. Ukulele and Lingering Euphonia are also available but marked as *unstable*
- 🎼 **Advanced MIDI Import** – Import `.mid` / `.midi` files with multi-channel selection, auto-transpose, and **Smart-snap sharps** (automatically maps black keys to the best neighboring white key)
- 📂 **Sheet Library Management** – Easily organize, rename, and play custom music sheets
- 🎮 **Safe In-Game Playback** – Automatically pauses when Genshin Impact loses focus and merges rapid events (<15 ms) into clean chords without dropping notes
- 🛑 **Instant Emergency Stop** – Stop playback anytime with `ESC` (or `"`), even while the game window is active
- 📜 **Broad Format Compatibility** – Supports `.genshinsheet`, `.skysheet`, `.json`, `.txt`, and `.mid` formats
- 🔔 **Built-in Update Checker** – Automatically notifies you when a new release is available

---

## 📥 Installation

> **Requires Windows 10 / 11.**

### Option 1: Executable (Easiest – No Python Required)

1. Download `GenshinAutoPlayer.exe` from the [**latest release**](https://github.com/MERT-CKR/Genshin-AutoLyrePlayer/releases/latest)  
2. Right-click and **Run as Administrator**  
3. Done!

#### Why administrator privileges?

Because **Genshin Impact runs with administrator privileges**, Windows blocks standard applications from sending keyboard inputs to the game window.

#### Windows SmartScreen or antivirus warning?

The executable is not code-signed yet, so Windows may display *"Windows protected your PC"*. Click **More info → Run anyway**.

Because this auto-player simulates keyboard presses, some heuristic antivirus scanners may trigger a false positive. The source code is 100% open, and every release page includes the file's **SHA256 hash** and **VirusTotal** scan link for verification. If you prefer, you can run it directly from source (Option 2).

---

### Option 2: Python (For Developers)

1. Install Python 3.8+  
2. Clone this repository:

```bash
git clone https://github.com/MERT-CKR/Genshin-AutoLyrePlayer.git
cd Genshin-AutoLyrePlayer
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Run the application:

```bash
python main.py
```

---

## 🎮 How to Use

1. **Select Instrument** – Choose your in-game instrument (Lyre, Zither, HarmonicKey, Piano, etc.) from the dropdown  
2. **Add Sheet or MIDI** – Click **Add Sheet** or **Import MIDI**  
3. **Select Music** – Click on a song from your library  
4. **Play** – Choose **Play Here** to preview locally or **Play at Game** for automatic in-game performance

### ⏯️ Play at Game

- Set the target window once: **Settings → Key Bindings → Select Game Window**  
- Equip and open your instrument in **Genshin Impact** and keep the game window focused  
- Press **Play at Game**  
- Press `ESC` or `"` to stop playback immediately from any window  
- If you Alt-Tab or the game loses focus, playback pauses automatically and resumes when you return

---

## 🎼 Importing MIDI Files

1. Click **Import MIDI** and select one or more `.mid` / `.midi` files  
2. Select the MIDI channels you want to include (drum tracks are muted by default). Click `▶` to preview any channel individually  
3. Leave **Auto transpose** enabled, or manually adjust the semitones  
4. Keep **Smart-snap sharps** enabled so sharp/flat notes are intelligently mapped to the 21-key Genshin scale  
5. Click **Add to Library** (or **Export File…** to save as a standalone sheet file)

---

## 📝 Supported Sheet Formats

This Genshin music player supports multiple community sheet schemas:

- `notes` structure  
- `columns` structure  
- `songNotes` structure (*Sky: Children of the Light* & Genshin sheets)  
- `midi` / `mid` files (automatically converted on import)

It is fully compatible with sheets created on:

👉 [**Genshin Music Nightly**](https://genshin-music.specy.app/)

You can compose, edit, or download songs there and play them directly in Genshin Impact using this tool.

---

## 🎵 Where to Find Ready-Made Sheet Music

- **Discord Community:** [Sky & Genshin Music Nightly](https://discord.gg/Arsf65YYHq)  
- **Small Sheet Library:** [Sky Music Library](https://sky-music.herokuapp.com/songLibrary.html) (Sky sheets are supported too)  
- **MIDI Files:** Search Google for your favorite song followed by `.mid` or `.midi` (e.g., `Alan Walker Alone .mid`) and import it directly

---

## 📂 Adding & Managing Sheets

Use **Add Sheet** or **Import MIDI**. Supported file extensions:

- `.mid` / `.midi`  
- `.genshinsheet`  
- `.skysheet`  
- `.json`  
- `.txt`  

### Managing Your Library

- **Quick access:** Settings → **📂 Open Sheets Folder**  
- **Manual access:** Press `Win + R` → type `%appdata%` → open `GenshinAutoPlayer\sheets`  
- Select any song and press `Delete` to remove it, or rename files freely

---

## 🔗 Related Projects

- Looking for an auto-player for *Sky: Children of the Light*? Check out my other projects on [**GitHub**](https://github.com/MERT-CKR).

---

## 📜 License

Licensed under the **Apache License 2.0**.

---

## 🙏 Credits

- Developed by **Mert Çakır**  
- Built with **CustomTkinter**, **Pygame**, **PyAutoGUI**, and **mido**

---

## 💬 Feedback & Support

- **🐛 Report a Bug or Request a Feature:** Open an issue in the [GitHub Issues](https://github.com/MERT-CKR/Genshin-AutoLyrePlayer/issues) tab.  
- **💬 Ask the Developer on Discord:** For faster feedback or direct support, reach out on Discord: **`luvica0`**
