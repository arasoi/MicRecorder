import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import subprocess
import json
import os
import re
import sys
import math
import time
import random
from datetime import datetime

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

FORMATS = ["wav", "mp3", "flac", "ogg", "m4a", "mp4"]

DEFAULT_CONFIG = {
    "output_folder": os.path.join(os.path.expanduser("~"), "Documents", "Recordings"),
    "output_format": "wav",
    "microphone": "",
}

# Extra FFmpeg codec args per format (wav and flac need nothing extra)
FORMAT_ARGS = {
    "mp3":  ["-codec:a", "libmp3lame", "-qscale:a", "2"],
    "ogg":  ["-codec:a", "libvorbis", "-q:a", "4"],
    "m4a":  ["-codec:a", "aac", "-b:a", "192k"],
    "mp4":  ["-codec:a", "aac", "-b:a", "192k"],
    "flac": ["-codec:a", "flac"],
    "wav":  [],
}

CREATE_NO_WINDOW = 0x08000000  # Windows flag to suppress console

# Waveform display constants
WF_BARS    = 28
WF_BAR_W   = 4
WF_BAR_GAP = 2
WF_W       = WF_BARS * (WF_BAR_W + WF_BAR_GAP) - WF_BAR_GAP  # 166 px
WF_H       = 52
WF_IDLE_H  = 3   # bar height when idle


def get_ffmpeg_path() -> str:
    """Return path to ffmpeg.exe.

    When the app is frozen by PyInstaller (sys.frozen == True), FFmpeg is
    extracted alongside the other bundled files in sys._MEIPASS.
    """
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "ffmpeg.exe")
    return "ffmpeg"


def run_hidden(*args, **kwargs):
    """Run a subprocess with no console window on Windows."""
    return subprocess.run(
        *args,
        creationflags=CREATE_NO_WINDOW,
        **kwargs,
    )


def popen_hidden(*args, **kwargs):
    return subprocess.Popen(
        *args,
        creationflags=CREATE_NO_WINDOW,
        **kwargs,
    )


def load_config():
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


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


def get_microphones():
    """Return a list of DirectShow audio device names via FFmpeg.

    Supports both the legacy section-header format (older FFmpeg) and the
    newer per-line ``"Name" (audio)`` format used by FFmpeg 6+.
    """
    try:
        result = run_hidden(
            [get_ffmpeg_path(), "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
        )
        output = result.stderr
        mics = []

        # Newer FFmpeg (6+): lines end with  (audio)  or  (video)
        for line in output.splitlines():
            if "(audio)" in line:
                match = re.search(r'"([^"]+)"', line)
                if match:
                    name = match.group(1)
                    if not name.startswith("@device_"):
                        mics.append(name)

        # Fallback: legacy section-header format
        if not mics:
            in_audio_section = False
            for line in output.splitlines():
                if "DirectShow audio devices" in line:
                    in_audio_section = True
                    continue
                if in_audio_section:
                    if "DirectShow video devices" in line:
                        break
                    match = re.search(r'"([^"]+)"', line)
                    if match:
                        name = match.group(1)
                        if not name.startswith("@device_"):
                            mics.append(name)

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

    def _center(self, parent):
        self.win.update_idletasks()
        pw = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pW = parent.winfo_width()
        pH = parent.winfo_height()
        w = self.win.winfo_width()
        h = self.win.winfo_height()
        x = pw + (pW - w) // 2
        y = py + (pH - h) // 2
        self.win.geometry(f"+{x}+{y}")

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
        ttk.Button(outer, text="↺", width=3, command=self._refresh_mics).grid(
            row=1, column=2, padx=(0, 10)
        )
        self._refresh_mics(set_current=True)

        # --- Output format ---
        ttk.Label(outer, text="Output Format:").grid(row=2, column=0, sticky="w", **pad)
        self.fmt_var = tk.StringVar(value=self.app.config.get("output_format", "wav"))
        fmt_combo = ttk.Combobox(
            outer, textvariable=self.fmt_var, values=FORMATS, width=38, state="readonly"
        )
        fmt_combo.grid(row=2, column=1, sticky="ew", **pad)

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
        ttk.Button(btn_frame, text="Save", command=self._save, width=10).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn_frame, text="Cancel", command=self.win.destroy, width=10).pack(
            side=tk.LEFT, padx=5
        )

    def _refresh_mics(self, set_current=False):
        mics = get_microphones()
        self.mic_combo["values"] = mics
        current = self.mic_var.get()
        if mics:
            if set_current and current in mics:
                self.mic_combo.set(current)
            elif set_current:
                self.mic_combo.current(0)
                self.mic_var.set(mics[0])

    def _browse_folder(self):
        folder = filedialog.askdirectory(
            initialdir=self.folder_var.get() or os.path.expanduser("~"),
            parent=self.win,
        )
        if folder:
            self.folder_var.set(folder)

    def _save(self):
        self.app.config["microphone"] = self.mic_var.get()
        self.app.config["output_format"] = self.fmt_var.get()
        self.app.config["output_folder"] = self.folder_var.get()
        save_config(self.app.config)
        self.win.destroy()


# ---------------------------------------------------------------------------
# Main application window
# ---------------------------------------------------------------------------

class RecorderApp:
    IDLE_COLOR = "#6c757d"
    REC_COLOR  = "#dc3545"
    BTN_REC    = ("#28a745", "#218838")   # bg, active
    BTN_STOP   = ("#dc3545", "#c82333")

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Mic Recorder")
        self.root.resizable(False, False)

        self.config = load_config()
        self.recording = False
        self.ffmpeg_proc: subprocess.Popen | None = None
        self._wf_animating = False
        self._wf_bars: list[int] = []   # canvas item IDs

        self._build_ui()
        self._center()

    def _center(self):
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"+{(sw - w) // 2}+{(sh - h) // 2}")

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=24)
        outer.pack(fill=tk.BOTH, expand=True)

        # Title
        ttk.Label(outer, text="Mic Recorder", font=("Segoe UI", 17, "bold")).pack(
            anchor="center", pady=(0, 18)
        )

        # --- Waveform indicator ---
        wf_frame = ttk.Frame(outer)
        wf_frame.pack(anchor="center", pady=(0, 16))

        bg = self.root["bg"]
        self._wf_canvas = tk.Canvas(
            wf_frame, width=WF_W, height=WF_H,
            highlightthickness=0, bg=bg,
        )
        self._wf_canvas.pack()

        # Create bar rectangles (all start as flat idle bars)
        mid = WF_H // 2
        for i in range(WF_BARS):
            x0 = i * (WF_BAR_W + WF_BAR_GAP)
            x1 = x0 + WF_BAR_W
            bar_id = self._wf_canvas.create_rectangle(
                x0, mid - WF_IDLE_H, x1, mid + WF_IDLE_H,
                fill=self.IDLE_COLOR, outline="",
            )
            self._wf_bars.append(bar_id)

        self._status_lbl = ttk.Label(wf_frame, text="Idle", font=("Segoe UI", 10))
        self._status_lbl.pack(pady=(4, 0))

        # --- Record / Stop button ---
        self._rec_btn = tk.Button(
            outer,
            text="⏺  Start Recording",
            font=("Segoe UI", 12, "bold"),
            bg=self.BTN_REC[0],
            fg="white",
            activebackground=self.BTN_REC[1],
            activeforeground="white",
            relief=tk.FLAT,
            padx=24,
            pady=10,
            cursor="hand2",
            command=self._toggle_recording,
        )
        self._rec_btn.pack(fill=tk.X, pady=(0, 10))

        # --- Settings button ---
        settings_btn = tk.Button(
            outer,
            text="⚙  Settings",
            font=("Segoe UI", 11),
            bg="#0d6efd",
            fg="white",
            activebackground="#0b5ed7",
            activeforeground="white",
            relief=tk.FLAT,
            padx=20,
            pady=8,
            cursor="hand2",
            command=self._open_settings,
        )
        settings_btn.pack(fill=tk.X)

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
                messagebox.showerror(
                    "Folder Error",
                    f"Cannot create output folder:\n{exc}",
                    parent=self.root,
                )
                return

        fmt = self.config.get("output_format", "wav")
        timestamp = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        out_path = os.path.join(folder, f"{timestamp}.{fmt}")

        extra = FORMAT_ARGS.get(fmt, [])
        cmd = [get_ffmpeg_path(), "-f", "dshow", "-i", f"audio={mic}"] + extra + [out_path]

        try:
            self.ffmpeg_proc = popen_hidden(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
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
        self._set_recording_ui(True)
        self._start_waveform()

    def _stop_recording(self):
        if self.ffmpeg_proc:
            try:
                # Send 'q' to FFmpeg's stdin — the clean way to stop it
                self.ffmpeg_proc.communicate(input=b"q\n", timeout=5)
            except Exception:
                try:
                    self.ffmpeg_proc.terminate()
                    self.ffmpeg_proc.wait(timeout=3)
                except Exception:
                    pass
            self.ffmpeg_proc = None

        self.recording = False
        self._set_recording_ui(False)

    def _set_recording_ui(self, recording: bool):
        mid = WF_H // 2
        if recording:
            self._rec_btn.config(
                text="⏹  Stop Recording",
                bg=self.BTN_STOP[0],
                activebackground=self.BTN_STOP[1],
            )
            self._status_lbl.config(text="Recording…")
            for bar_id in self._wf_bars:
                self._wf_canvas.itemconfig(bar_id, fill=self.REC_COLOR)
        else:
            self._rec_btn.config(
                text="⏺  Start Recording",
                bg=self.BTN_REC[0],
                activebackground=self.BTN_REC[1],
            )
            self._status_lbl.config(text="Idle")
            self._wf_animating = False
            for i, bar_id in enumerate(self._wf_bars):
                x0 = i * (WF_BAR_W + WF_BAR_GAP)
                x1 = x0 + WF_BAR_W
                self._wf_canvas.coords(bar_id, x0, mid - WF_IDLE_H, x1, mid + WF_IDLE_H)
                self._wf_canvas.itemconfig(bar_id, fill=self.IDLE_COLOR)

    # ------------------------------------------------------------------
    # Waveform animation
    # ------------------------------------------------------------------

    def _start_waveform(self):
        self._wf_animating = True
        self._wf_t0 = time.time()
        self._do_waveform()

    def _do_waveform(self):
        if not self._wf_animating:
            return
        t = time.time() - self._wf_t0
        mid = WF_H // 2
        max_h = (WF_H // 2) - 2
        for i, bar_id in enumerate(self._wf_bars):
            phase = i * 0.45
            # Blend several sine waves + tiny noise for an organic look
            h_norm = (
                0.45 * math.sin(t * 4.2 + phase) +
                0.28 * math.sin(t * 7.5 + phase * 1.4) +
                0.17 * math.sin(t * 2.3 + phase * 0.8) +
                0.10 * (random.random() * 2 - 1)
            )
            h_norm = (h_norm + 1.0) / 2.0          # normalise to 0..1
            bar_h = max(WF_IDLE_H, int(h_norm * max_h))
            x0 = i * (WF_BAR_W + WF_BAR_GAP)
            x1 = x0 + WF_BAR_W
            self._wf_canvas.coords(
                bar_id, x0, mid - bar_h, x1, mid + bar_h,
            )
        self.root.after(45, self._do_waveform)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _open_settings(self):
        SettingsWindow(self.root, self)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    root = tk.Tk()
    RecorderApp(root)
    root.mainloop()
