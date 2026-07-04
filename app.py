import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import subprocess
import threading
import json
import os
import re
import sys
import math
import time
import random
import ctypes
from datetime import datetime

# Tell Windows this process is per-monitor DPI-aware so Tkinter renders
# crisp pixels instead of being bitmap-scaled by the DWM compositor.
# Must be called before any window is created.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()    # fallback: system DPI
    except Exception:
        pass

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
ICON_FILE   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")

FORMATS = ["wav", "mp3", "flac", "ogg", "m4a", "mp4"]

DEFAULT_CONFIG = {
    "output_folder": os.path.join(os.path.expanduser("~"), "Documents", "Recordings"),
    "output_format": "wav",
    "microphone": "",
}

# Extra FFmpeg codec args per format
_AAC = ["-codec:a", "aac", "-b:a", "192k"]
FORMAT_ARGS: dict[str, list[str]] = {
    "mp3":  ["-codec:a", "libmp3lame", "-qscale:a", "2"],
    "ogg":  ["-codec:a", "libvorbis", "-q:a", "4"],
    "m4a":  _AAC,
    "mp4":  _AAC,
    "flac": ["-codec:a", "flac"],
    "wav":  [],
}

# Suppress Windows console for any subprocess we spawn
_POPEN_KW: dict = {"creationflags": 0x08000000}

# Waveform display constants
WF_BARS    = 28
WF_BAR_W   = 4
WF_BAR_GAP = 2
WF_W       = WF_BARS * (WF_BAR_W + WF_BAR_GAP) - WF_BAR_GAP
WF_H       = 52
WF_IDLE_H  = 3
WF_MID     = WF_H // 2
WF_MAX_H   = WF_MID - 2
# Pre-computed (x0, x1) per bar — never change
WF_BAR_X   = [(i * (WF_BAR_W + WF_BAR_GAP), i * (WF_BAR_W + WF_BAR_GAP) + WF_BAR_W)
               for i in range(WF_BARS)]


def get_ffmpeg_path() -> str:
    """Return path to ffmpeg.exe, supporting PyInstaller bundles."""
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "ffmpeg.exe")
    return "ffmpeg"


def get_icon_path() -> str:
    """Return path to icon.ico, supporting PyInstaller bundles."""
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "icon.ico")
    return ICON_FILE


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                cfg = json.load(f)
            for k, v in DEFAULT_CONFIG.items():
                cfg.setdefault(k, v)
            return cfg
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_config(cfg: dict) -> bool:
    """Save config; returns False and shows an error dialog on failure."""
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(cfg, f, indent=2)
        return True
    except OSError as exc:
        messagebox.showerror("Save Error",
                             f"Could not save settings:\n{exc}\n\n"
                             "Check that the config folder is writable.")
        return False


def get_microphones() -> list[str]:
    """Return DirectShow audio device names via FFmpeg.

    Supports the modern per-line ``"Name" (audio)`` format (FFmpeg 6+)
    and the legacy section-header format.
    """
    try:
        result = subprocess.run(
            [get_ffmpeg_path(), "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True, text=True, **_POPEN_KW,
        )
        output = result.stderr
        mics: list[str] = []

        for line in output.splitlines():
            if "(audio)" in line:
                m = re.search(r'"([^"]+)"', line)
                if m and not m.group(1).startswith("@device_"):
                    mics.append(m.group(1))

        if not mics:
            in_audio = False
            for line in output.splitlines():
                if "DirectShow audio devices" in line:
                    in_audio = True
                    continue
                if in_audio:
                    if "DirectShow video devices" in line:
                        break
                    m = re.search(r'"([^"]+)"', line)
                    if m and not m.group(1).startswith("@device_"):
                        mics.append(m.group(1))

        return mics
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Settings window
# ---------------------------------------------------------------------------

class SettingsWindow:
    def __init__(self, parent, app: "RecorderApp"):
        self.app = app

        self.win = tk.Toplevel(parent)
        self.win.title("Settings")
        self.win.resizable(False, False)
        self.win.transient(parent)
        self.win.grab_set()

        self._build_ui()
        self._center(parent)
        # Enumerate mics on a background thread so the window appears instantly
        self._async_refresh_mics(set_current=True)

    def _center(self, parent):
        self.win.update_idletasks()
        pw, py = parent.winfo_rootx(), parent.winfo_rooty()
        pW, pH = parent.winfo_width(), parent.winfo_height()
        w, h   = self.win.winfo_width(), self.win.winfo_height()
        self.win.geometry(f"+{pw + (pW - w) // 2}+{py + (pH - h) // 2}")

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        outer = ttk.Frame(self.win, padding=20)
        outer.pack(fill=tk.BOTH, expand=True)

        ttk.Label(outer, text="Settings", font=("Segoe UI", 13, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 12)
        )

        # --- Microphone ---
        ttk.Label(outer, text="Microphone:").grid(row=1, column=0, sticky="w", **pad)
        self.mic_var = tk.StringVar(value=self.app.config.get("microphone", ""))
        self.mic_combo = ttk.Combobox(
            outer, textvariable=self.mic_var, width=38, state="readonly"
        )
        self.mic_combo.grid(row=1, column=1, sticky="ew", **pad)
        self._refresh_btn = ttk.Button(outer, text="↺", width=3,
                                       command=self._async_refresh_mics)
        self._refresh_btn.grid(row=1, column=2, padx=(0, 10))

        # --- Output format ---
        ttk.Label(outer, text="Output Format:").grid(row=2, column=0, sticky="w", **pad)
        self.fmt_var = tk.StringVar(value=self.app.config.get("output_format", "wav"))
        ttk.Combobox(outer, textvariable=self.fmt_var, values=FORMATS,
                     width=38, state="readonly").grid(row=2, column=1, sticky="ew", **pad)

        # --- Output folder ---
        ttk.Label(outer, text="Output Folder:").grid(row=3, column=0, sticky="w", **pad)
        self.folder_var = tk.StringVar(value=self.app.config.get("output_folder", ""))
        ttk.Entry(outer, textvariable=self.folder_var, width=38).grid(
            row=3, column=1, sticky="ew", **pad
        )
        ttk.Button(outer, text="…", width=3, command=self._browse_folder).grid(
            row=3, column=2, padx=(0, 10)
        )

        # --- Buttons ---
        btn_frame = ttk.Frame(outer)
        btn_frame.grid(row=4, column=0, columnspan=3, pady=(14, 0))
        ttk.Button(btn_frame, text="Save",   command=self._save,        width=10).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Cancel", command=self.win.destroy,  width=10).pack(side=tk.LEFT, padx=5)

    def _async_refresh_mics(self, set_current=False):
        """Run mic enumeration on a background thread; update combo on completion."""
        self._refresh_btn.config(state="disabled")
        self.mic_combo.set("Scanning…")

        def _work():
            mics = get_microphones()
            # Schedule UI update back on the main thread
            self.win.after(0, lambda: self._apply_mics(mics, set_current))

        threading.Thread(target=_work, daemon=True).start()

    def _apply_mics(self, mics: list[str], set_current: bool):
        if not self.win.winfo_exists():
            return
        self._refresh_btn.config(state="normal")
        self.mic_combo["values"] = mics
        current = self.app.config.get("microphone", "")
        if mics:
            if set_current and current in mics:
                self.mic_combo.set(current)
            else:
                self.mic_combo.current(0)
                self.mic_var.set(mics[0])
        else:
            self.mic_combo.set("")

    def _browse_folder(self):
        folder = filedialog.askdirectory(
            initialdir=self.folder_var.get() or os.path.expanduser("~"),
            parent=self.win,
        )
        if folder:
            self.folder_var.set(folder)

    def _save(self):
        self.app.config["microphone"]    = self.mic_var.get()
        self.app.config["output_format"] = self.fmt_var.get()
        self.app.config["output_folder"] = self.folder_var.get()
        if save_config(self.app.config):
            self.win.destroy()


# ---------------------------------------------------------------------------
# Main application window
# ---------------------------------------------------------------------------

class RecorderApp:
    IDLE_COLOR = "#6c757d"
    REC_COLOR  = "#dc3545"
    BTN_REC    = ("#28a745", "#218838")
    BTN_STOP   = ("#dc3545", "#c82333")

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Mic Recorder")
        self.root.resizable(False, False)

        # Set window icon
        icon = get_icon_path()
        if os.path.exists(icon):
            try:
                self.root.iconbitmap(icon)
            except Exception:
                pass

        self.config = load_config()
        self.recording = False
        self.ffmpeg_proc: subprocess.Popen | None = None
        self._wf_animating = False
        self._wf_t0: float = 0.0
        self._wf_bars: list[int] = []

        self._build_ui()
        self._center()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _center(self):
        self.root.update_idletasks()
        w, h   = self.root.winfo_width(), self.root.winfo_height()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"+{(sw - w) // 2}+{(sh - h) // 2}")

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=24)
        outer.pack(fill=tk.BOTH, expand=True)

        ttk.Label(outer, text="Mic Recorder", font=("Segoe UI", 17, "bold")).pack(
            anchor="center", pady=(0, 18)
        )

        # --- Waveform indicator ---
        wf_frame = ttk.Frame(outer)
        wf_frame.pack(anchor="center", pady=(0, 16))

        self._wf_canvas = tk.Canvas(
            wf_frame, width=WF_W, height=WF_H,
            highlightthickness=0, bg=self.root["bg"],
        )
        self._wf_canvas.pack()

        for x0, x1 in WF_BAR_X:
            self._wf_bars.append(
                self._wf_canvas.create_rectangle(
                    x0, WF_MID - WF_IDLE_H, x1, WF_MID + WF_IDLE_H,
                    fill=self.IDLE_COLOR, outline="",
                )
            )

        self._status_lbl = ttk.Label(wf_frame, text="Idle", font=("Segoe UI", 10))
        self._status_lbl.pack(pady=(4, 0))

        # --- Record / Stop button ---
        self._rec_btn = tk.Button(
            outer,
            text="⏺  Start Recording",
            font=("Segoe UI", 12, "bold"),
            bg=self.BTN_REC[0], fg="white",
            activebackground=self.BTN_REC[1], activeforeground="white",
            relief=tk.FLAT, padx=24, pady=10, cursor="hand2",
            command=self._toggle_recording,
        )
        self._rec_btn.pack(fill=tk.X, pady=(0, 10))

        # --- Settings button ---
        tk.Button(
            outer,
            text="⚙  Settings",
            font=("Segoe UI", 11),
            bg="#0d6efd", fg="white",
            activebackground="#0b5ed7", activeforeground="white",
            relief=tk.FLAT, padx=20, pady=8, cursor="hand2",
            command=self._open_settings,
        ).pack(fill=tk.X)

    # ------------------------------------------------------------------
    # Recording control
    # ------------------------------------------------------------------

    def _toggle_recording(self):
        if self.recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        mic = self.config.get("microphone", "").strip()
        if not mic:
            messagebox.showwarning(
                "No Microphone Selected",
                "Please open Settings and choose a microphone.",
                parent=self.root,
            )
            return

        folder = self.config.get("output_folder", "")
        if not os.path.exists(folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError as exc:
                messagebox.showerror("Folder Error",
                                     f"Cannot create output folder:\n{exc}",
                                     parent=self.root)
                return

        fmt       = self.config.get("output_format", "wav")
        timestamp = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        out_path  = os.path.join(folder, f"{timestamp}.{fmt}")
        cmd       = ([get_ffmpeg_path(), "-f", "dshow", "-i", f"audio={mic}"]
                     + FORMAT_ARGS.get(fmt, []) + [out_path])

        try:
            self.ffmpeg_proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_POPEN_KW,
            )
        except FileNotFoundError:
            messagebox.showerror(
                "FFmpeg Not Found",
                "ffmpeg.exe was not found. Please install FFmpeg and add it to your PATH.",
                parent=self.root,
            )
            return
        except OSError as exc:
            messagebox.showerror("Start Error", str(exc), parent=self.root)
            return

        self.recording = True
        self._rec_btn.config(state="disabled")   # prevent double-click race
        self._set_recording_ui(True)
        self._start_waveform()
        self.root.after(200, lambda: self._rec_btn.config(state="normal"))

    def _stop_recording(self):
        """Stop FFmpeg gracefully on a background thread to keep the UI responsive."""
        self._rec_btn.config(state="disabled")
        self._set_recording_ui(False)
        proc, self.ffmpeg_proc = self.ffmpeg_proc, None
        self.recording = False

        def _do_stop():
            if proc is None:
                return
            try:
                proc.communicate(input=b"q\n", timeout=5)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except Exception:
                    pass
            self.root.after(0, lambda: self._rec_btn.config(state="normal"))

        threading.Thread(target=_do_stop, daemon=True).start()

    def _set_recording_ui(self, recording: bool):
        if recording:
            self._rec_btn.config(text="⏹  Stop Recording",
                                 bg=self.BTN_STOP[0],
                                 activebackground=self.BTN_STOP[1])
            self._status_lbl.config(text="Recording…")
            for bar_id in self._wf_bars:
                self._wf_canvas.itemconfig(bar_id, fill=self.REC_COLOR)
        else:
            self._rec_btn.config(text="⏺  Start Recording",
                                 bg=self.BTN_REC[0],
                                 activebackground=self.BTN_REC[1])
            self._status_lbl.config(text="Idle")
            self._wf_animating = False
            for bar_id, (x0, x1) in zip(self._wf_bars, WF_BAR_X):
                self._wf_canvas.coords(bar_id, x0, WF_MID - WF_IDLE_H, x1, WF_MID + WF_IDLE_H)
                self._wf_canvas.itemconfig(bar_id, fill=self.IDLE_COLOR)

    # ------------------------------------------------------------------
    # Waveform animation
    # ------------------------------------------------------------------

    def _start_waveform(self):
        self._wf_t0 = time.time()
        self._wf_animating = True
        self._do_waveform()

    def _do_waveform(self):
        if not self._wf_animating:
            return
        t = time.time() - self._wf_t0
        for bar_id, (x0, x1), phase in zip(
            self._wf_bars, WF_BAR_X, (i * 0.45 for i in range(WF_BARS))
        ):
            h_norm = (
                0.45 * math.sin(t * 4.2 + phase) +
                0.28 * math.sin(t * 7.5 + phase * 1.4) +
                0.17 * math.sin(t * 2.3 + phase * 0.8) +
                0.10 * (random.random() * 2 - 1)
            )
            bar_h = max(WF_IDLE_H, int(((h_norm + 1.0) / 2.0) * WF_MAX_H))
            self._wf_canvas.coords(bar_id, x0, WF_MID - bar_h, x1, WF_MID + bar_h)
        self.root.after(45, self._do_waveform)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _open_settings(self):
        SettingsWindow(self.root, self)

    # ------------------------------------------------------------------
    # Window close
    # ------------------------------------------------------------------

    def _on_close(self):
        """Stop any active recording cleanly before destroying the window."""
        self._wf_animating = False
        if self.recording:
            proc, self.ffmpeg_proc = self.ffmpeg_proc, None
            self.recording = False
            if proc:
                try:
                    proc.communicate(input=b"q\n", timeout=5)
                except Exception:
                    try:
                        proc.terminate()
                        proc.wait(timeout=3)
                    except Exception:
                        pass
        self.root.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    root = tk.Tk()
    RecorderApp(root)
    root.mainloop()
