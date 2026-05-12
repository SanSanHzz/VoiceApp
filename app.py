import tkinter as tk
from tkinter import ttk
import threading
import subprocess
import os
import sys
import json
import time
import platform
import re
import ctypes
import ctypes.wintypes
from difflib import SequenceMatcher

import sounddevice as sd
import speech_recognition as sr
from PIL import Image, ImageDraw, ImageTk

try:
    from pystray import MenuItem as MenuItem
    from pystray import Icon as Icon
    PYSTRAY_AVAILABLE = True
except ImportError:
    PYSTRAY_AVAILABLE = False

import winreg

print("[DEBUG] Starting Voice Launcher...", file=sys.stderr)

# ============================================================
# Constants
# ============================================================

APP_NAME = "Voice Launcher"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
TRAINING_FILE = os.path.join(APP_DIR, "training_data.json")

HOTKEY_ID = 1
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_WIN = 0x0008
VK_BACKTICK = 0xC0

# ============================================================
# Tray Icon
# ============================================================

def create_tray_icon():
    img = Image.new('RGB', (64, 64), color=(26, 26, 46))
    draw = ImageDraw.Draw(img)
    draw.ellipse([12, 12, 52, 52], fill=(233, 69, 96))
    draw.polygon([(26, 18), (26, 42), (38, 30)], fill=(26, 26, 46))
    draw.rectangle([31, 36, 33, 46], fill=(26, 26, 46))
    draw.ellipse([29, 44, 35, 50], fill=(26, 26, 46))
    return img

# ============================================================
# Executable Scanner
# ============================================================

def resolve_shortcut(lnk_path):
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(lnk_path)
        target = shortcut.Targetpath
        if target and os.path.isfile(target):
            return target
    except:
        pass
    return None

def scan_executables():
    exe_map = {}
    scanned_dirs = set()

    dirs_to_scan = set()
    sm_user = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
    sm_common = os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
    for d in [sm_user, sm_common]:
        if d and os.path.isdir(d):
            dirs_to_scan.add(os.path.normpath(d))

    for pf_key in ["ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"]:
        val = os.environ.get(pf_key, "")
        if val and os.path.isdir(val):
            dirs_to_scan.add(os.path.normpath(val))

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        dirs_to_scan.add(os.path.normpath(os.path.join(local_appdata, "Programs")))
        dirs_to_scan.add(os.path.normpath(os.path.join(local_appdata, "Microsoft", "WindowsApps")))

    appdata = os.environ.get("APPDATA", "")
    if appdata:
        dirs_to_scan.add(os.path.normpath(appdata))

    path_dirs = os.environ.get("PATH", "").split(";")
    for d in path_dirs:
        d = d.strip()
        if d and os.path.isdir(d):
            dirs_to_scan.add(os.path.normpath(d))

    def scan_dir_recursive(directory, depth=0):
        if depth > 2:
            return
        norm_dir = os.path.normpath(directory).lower()
        if norm_dir in scanned_dirs:
            return
        scanned_dirs.add(norm_dir)
        try:
            for entry in os.scandir(directory):
                try:
                    if entry.is_dir(follow_symlinks=False):
                        scan_dir_recursive(entry.path, depth + 1)
                    elif entry.is_file(follow_symlinks=False):
                        ext = os.path.splitext(entry.name)[1].lower()
                        fpath = entry.path
                        if ext == ".exe":
                            name = os.path.splitext(entry.name)[0].lower()
                            if name not in exe_map:
                                exe_map[name] = fpath
                        elif ext == ".lnk":
                            target = resolve_shortcut(fpath)
                            if target and os.path.isfile(target):
                                tname = os.path.splitext(os.path.basename(target))[0].lower()
                                if tname not in exe_map:
                                    exe_map[tname] = target
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            pass

    for d in dirs_to_scan:
        scan_dir_recursive(d)

    known_paths = {
        "whatsapp": [
            os.path.join(local_appdata, "WhatsApp", "WhatsApp.exe") if local_appdata else "",
            os.path.join(local_appdata, "Programs", "WhatsApp", "WhatsApp.exe") if local_appdata else "",
            os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local", "WhatsApp", "WhatsApp.exe"),
        ],
        "telegram": [
            os.path.join(local_appdata, "Telegram Desktop", "Telegram.exe") if local_appdata else "",
            os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Roaming", "Telegram Desktop", "Telegram.exe"),
        ],
        "discord": [
            os.path.join(local_appdata, "Discord", "Update.exe") if local_appdata else "",
        ],
        "slack": [
            os.path.join(local_appdata, "slack", "slack.exe") if local_appdata else "",
        ],
        "spotify": [
            os.path.join(local_appdata, "Spotify", "Spotify.exe") if local_appdata else "",
        ],
        "obsidian": [
            os.path.join(local_appdata, "Obsidian", "Obsidian.exe") if local_appdata else "",
        ],
        "notion": [
            os.path.join(local_appdata, "Notion", "Notion.exe") if local_appdata else "",
            os.path.join(local_appdata, "Programs", "Notion", "Notion.exe") if local_appdata else "",
        ],
    }
    for name, paths in known_paths.items():
        for p in paths:
            if p and os.path.isfile(p):
                key = name.lower()
                if key not in exe_map:
                    exe_map[key] = p

    print(f"[DEBUG] Scanned {len(exe_map)} executables", file=sys.stderr)
    return exe_map

# ============================================================
# Voice Launcher Application
# ============================================================

class VoiceLauncher:
    def __init__(self, root):
        print("[DEBUG] VoiceLauncher.__init__", file=sys.stderr)
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("500x300")
        self.root.configure(bg="#1a1a2e")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self.executables = {}
        self.tray_icon = None
        self.is_listening = False
        self.minimize_to_tray = True
        self.hotkey_hwnd = None
        self.overlay_window = None
        self.rec_stream = None
        self.audio_chunks = []
        self.google_recognizer = sr.Recognizer()
        self.training_map = self._load_training_data()
        self.mic_device = None
        self._load_mic_config()

        self.build_ui()
        self.setup_tray()
        self.scan_apps()
        self.register_hotkey()

        if "--startup" in sys.argv:
            self.add_to_startup()
        if "--nostartup" in sys.argv:
            self.remove_from_startup()

        self.root.withdraw()
        print("[DEBUG] VoiceLauncher initialized", file=sys.stderr)

    # ---------- UI ----------

    def build_ui(self):
        title = tk.Label(self.root, text="Voice Launcher",
                         font=("Segoe UI", 22, "bold"), fg="#eee2dc", bg="#1a1a2e")
        title.pack(pady=(25, 10))

        self.status_label = tk.Label(self.root, text="Iniciando...",
                                     font=("Segoe UI", 12), fg="#bdfff4", bg="#1a1a2e")
        self.status_label.pack(pady=5)

        info_frame = tk.Frame(self.root, bg="#1a1a2e")
        info_frame.pack(pady=20)

        hotkey_label = tk.Label(info_frame,
                                text="Presioná  Ctrl + `  para grabar/parar",
                                font=("Segoe UI", 10), fg="#e94560", bg="#1a1a2e")
        hotkey_label.pack()

        self.apps_label = tk.Label(self.root, text="Escaneando aplicaciones...",
                                   font=("Segoe UI", 9), fg="#7a7a8c", bg="#1a1a2e")
        self.apps_label.pack(pady=5)

        self.mic_label = tk.Label(self.root, text="",
                                  font=("Segoe UI", 9), fg="#5a5a6c", bg="#1a1a2e")
        self.mic_label.pack()

        btn_frame = tk.Frame(self.root, bg="#1a1a2e")
        btn_frame.pack(pady=8)

        self.scan_btn = tk.Button(btn_frame, text="Re-escanear Apps",
                                  font=("Segoe UI", 12, "bold"), bg="#16213e", fg="white",
                                  activebackground="#0f3460", relief="flat", padx=20, pady=8,
                                  cursor="hand2", command=self.scan_apps)
        self.scan_btn.pack(side="left", padx=5)

        self.mic_btn = tk.Button(btn_frame, text="Cambiar Micrófono",
                                 font=("Segoe UI", 12, "bold"), bg="#16213e", fg="white",
                                 activebackground="#0f3460", relief="flat", padx=20, pady=8,
                                 cursor="hand2", command=self._show_mic_selector)
        self.mic_btn.pack(side="left", padx=5)

        self.status_label.config(text="En segundo plano. Ctrl+` para grabar")
        self._show_mic_info()

    # ---------- System Tray ----------

    def setup_tray(self):
        if not PYSTRAY_AVAILABLE:
            self.status_label.config(text="System tray no disponible")
            return

        def on_show(icon=None, item=None):
            self.root.after(0, self.show_window)

        def on_quit(icon=None, item=None):
            if icon:
                icon.stop()
            self.root.after(0, self.root.destroy)

        def on_listen(icon=None, item=None):
            self.root.after(0, self._toggle_listening)

        def on_mic(icon=None, item=None):
            self.root.after(0, self._show_mic_info)

        def on_chmic(icon=None, item=None):
            self.root.after(0, self._show_mic_selector)

        menu_items = [
            MenuItem("Grabar/Detener (Ctrl+`)", on_listen),
            MenuItem("Micrófono actual...", on_mic),
            MenuItem("Cambiar micrófono...", on_chmic),
            MenuItem("Mostrar", on_show),
            MenuItem("Salir", on_quit)
        ]

        icon_image = create_tray_icon()
        self.tray_icon = Icon(APP_NAME.replace(" ", ""), icon_image, APP_NAME, menu_items)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()
        print("[DEBUG] System tray initialized", file=sys.stderr)

    def hide_to_tray(self):
        if self.minimize_to_tray and PYSTRAY_AVAILABLE:
            self.root.withdraw()
        else:
            self.on_closing()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus()

    def _get_mic_name(self):
        try:
            devices = sd.query_devices()
            idx = self.mic_device if self.mic_device is not None else sd.default.device
            if isinstance(idx, tuple):
                idx = idx[0]
            if idx is None:
                input_devs = [(i, d) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
                if input_devs:
                    idx = input_devs[0][0]
            dev = devices[idx]
            return f"{dev['name']} ({dev['max_input_channels']}ch, {dev['default_samplerate']:.0f}Hz)"
        except:
            return "Desconocido"

    def _show_mic_info(self):
        try:
            info = f"Mic: {self._get_mic_name()}"
            self.mic_label.config(text=info)
            self.show_overlay(info, "#00ff88", 3.0)
        except Exception as e:
            self.mic_label.config(text=f"Error: {e}")

    def _save_mic_config(self):
        try:
            cfg = {"mic_device": self.mic_device}
            with open(os.path.join(APP_DIR, "config.json"), 'w') as f:
                json.dump(cfg, f)
        except:
            pass

    def _load_mic_config(self):
        try:
            cf = os.path.join(APP_DIR, "config.json")
            if os.path.exists(cf):
                with open(cf, 'r') as f:
                    cfg = json.load(f)
                    self.mic_device = cfg.get("mic_device", None)
        except:
            pass

    def _show_mic_selector(self):
        try:
            devices = sd.query_devices()
            input_devs = [(i, d) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
            if not input_devs:
                self.show_overlay("No hay micrófonos disponibles", "#e94560", 2.0)
                return
        except Exception as e:
            self.show_overlay(f"Error: {e}", "#e94560", 2.0)
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Seleccionar micrófono")
        dialog.geometry("500x300")
        dialog.configure(bg="#1a1a2e")
        dialog.attributes("-topmost", True)

        tk.Label(dialog, text="Elegí el micrófono a usar:",
                 font=("Segoe UI", 12, "bold"), fg="#eee2dc", bg="#1a1a2e"
                 ).pack(pady=(15, 10))

        listbox = tk.Listbox(dialog, font=("Segoe UI", 11),
                             bg="#2a2a4e", fg="#eee2dc",
                             selectbackground="#e94560", relief="flat")
        listbox.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        device_indices = []
        current = self.mic_device if self.mic_device is not None else sd.default.device
        if isinstance(current, tuple):
            current = current[0]

        for i, d in input_devs:
            label = f"{d['name']}  ({d['max_input_channels']} ch, {d['default_samplerate']:.0f} Hz)"
            listbox.insert(tk.END, label)
            device_indices.append(i)
            if i == current:
                listbox.selection_clear(0, tk.END)
                listbox.selection_set(len(device_indices) - 1)

        def on_select():
            sel = listbox.curselection()
            if not sel:
                return
            idx = device_indices[sel[0]]
            self.mic_device = idx
            self._save_mic_config()
            self._show_mic_info()
            dialog.destroy()

        tk.Button(dialog, text="Usar este micrófono",
                  font=("Segoe UI", 11, "bold"), bg="#e94560", fg="white",
                  relief="flat", padx=15, pady=8, cursor="hand2",
                  command=on_select).pack(pady=(0, 15))

        listbox.bind("<Double-Button-1>", lambda e: on_select())

    # ---------- App Scanner ----------

    def scan_apps(self):
        self.apps_label.config(text="Escaneando aplicaciones...")
        self.root.update()

        def _scan():
            self.executables = scan_executables()
            self.root.after(0, self._on_scan_done)

        threading.Thread(target=_scan, daemon=True).start()

    def _on_scan_done(self):
        count = len(self.executables)
        self.apps_label.config(text=f"{count} aplicaciones disponibles")
        print(f"[DEBUG] {count} apps scanned", file=sys.stderr)

    # ---------- Hotkey (Windows API) ----------

    def register_hotkey(self):
        thread = threading.Thread(target=self._hotkey_pump, daemon=True)
        thread.start()

    def _hotkey_pump(self):
        user32 = ctypes.windll.user32
        hwnd = user32.CreateWindowExW(
            0, "STATIC", "HotkeyWindow", 0,
            0, 0, 0, 0,
            ctypes.wintypes.HWND(-3),
            0, 0, 0
        )
        self.hotkey_hwnd = hwnd

        mods = MOD_CONTROL
        user32.RegisterHotKey(hwnd, HOTKEY_ID, mods, VK_BACKTICK)

        msg = ctypes.wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                self.root.after(0, self._toggle_listening)
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        user32.DestroyWindow(hwnd)
        user32.UnregisterHotKey(hwnd, HOTKEY_ID)

    # ---------- Toggle Recording ----------

    def _toggle_listening(self):
        if not self.is_listening:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        if not self.executables:
            self.show_overlay("Sin aplicaciones escaneadas", "#e94560")
            return

        self.audio_chunks = []
        self.is_listening = True
        self.show_persistent_overlay("Grabando... Ctrl+` para detener", "#e94560")
        print("[DEBUG] Recording started", file=sys.stderr)

        def callback(indata, frames, time_info, status):
            if self.is_listening:
                self.audio_chunks.append(bytes(indata))

        self.rec_stream = sd.RawInputStream(
            samplerate=16000, blocksize=8000,
            dtype='int16', channels=1,
            device=self.mic_device,
            callback=callback
        )
        self.rec_stream.start()

    def _stop_recording(self):
        self.is_listening = False
        if self.rec_stream:
            self.rec_stream.stop()
            self.rec_stream.close()
            self.rec_stream = None

        if not self.audio_chunks:
            self.show_overlay("No se grabó audio", "#e94560", 1.5)
            return

        self._hide_overlay()
        self.show_overlay("Procesando...", "#00ff88")
        duration = len(self.audio_chunks) * 8000 / 16000
        print(f"[DEBUG] Recording stopped, {len(self.audio_chunks)} chunks ({duration:.1f}s)", file=sys.stderr)

        full_audio = b''.join(self.audio_chunks)

        def process():
            try:
                audio_data = sr.AudioData(full_audio, 16000, 2)
                text = self.google_recognizer.recognize_google(audio_data, language="es-ES")
                print(f"[DEBUG] Google: '{text}'", file=sys.stderr)
                self.root.after(0, self._on_listen_done, text)
            except sr.UnknownValueError:
                print("[DEBUG] Google: No se entendio el audio", file=sys.stderr)
                self.root.after(0, self._on_listen_done, "")
            except sr.RequestError as e:
                print(f"[ERROR] Google API: {e}", file=sys.stderr)
                self.root.after(0, self.show_overlay, f"Error de conexion: {e}", "#e94560", 2.5)

        threading.Thread(target=process, daemon=True).start()

    def _on_listen_done(self, text):
        if not text:
            self.show_overlay("No entendí. Intentá de nuevo.", "#e94560", 2.0)
            return
        if self._process_command(text, ""):
            return
        self.show_overlay(f"No encontré: \"{text}\"", "#e94560", 2.5)

    # ---------- Training ----------

    def _load_training_data(self):
        if os.path.exists(TRAINING_FILE):
            try:
                with open(TRAINING_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return {}

    def _save_training_data(self):
        try:
            with open(TRAINING_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.training_map, f, ensure_ascii=False, indent=2)
            print("[DEBUG] Training data saved", file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] Saving training data: {e}", file=sys.stderr)

    def _learn_app(self, spoken, app_name):
        key = spoken.lower().strip()
        self.training_map[key] = app_name
        self._save_training_data()
        self.show_overlay(f"Aprendí: \"{key}\" → {app_name}", "#00ff88", 3.0)

    def _show_teach_dialog(self, spoken):
        if not self.executables:
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Enseñar aplicación")
        dialog.geometry("400x400")
        dialog.configure(bg="#1a1a2e")
        dialog.attributes("-topmost", True)

        tk.Label(dialog, text=f"¿Qué app querías abrir con \"{spoken}\"?",
                 font=("Segoe UI", 12, "bold"), fg="#eee2dc", bg="#1a1a2e",
                 wraplength=360).pack(pady=(15, 5))

        tk.Label(dialog, text="Buscá y seleccioná:",
                 font=("Segoe UI", 10), fg="#7a7a8c", bg="#1a1a2e").pack(pady=(0, 10))

        search_var = tk.StringVar()
        search_entry = tk.Entry(dialog, textvariable=search_var,
                                font=("Segoe UI", 11), bg="#2a2a4e", fg="white",
                                insertbackground="white", relief="flat")
        search_entry.pack(fill="x", padx=20, pady=(0, 10))
        search_entry.focus()

        listbox = tk.Listbox(dialog, font=("Segoe UI", 10),
                             bg="#2a2a4e", fg="#eee2dc",
                             selectbackground="#e94560", relief="flat")
        listbox.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        sorted_apps = sorted(self.executables.items(), key=lambda x: x[0])

        def refresh_list(*args):
            query = search_var.get().lower()
            listbox.delete(0, tk.END)
            for name, path in sorted_apps:
                if query in name or query in os.path.basename(path).lower():
                    display = f"{name}  —  {os.path.basename(path)}"
                    listbox.insert(tk.END, display)

        search_var.trace_add("write", refresh_list)
        refresh_list()

        def on_select():
            sel = listbox.curselection()
            if not sel:
                return
            display = listbox.get(sel[0])
            app_name = display.split("  —  ")[0].strip()
            self._learn_app(spoken, app_name)
            dialog.destroy()

        tk.Button(dialog, text="Enseñar esta app",
                  font=("Segoe UI", 11, "bold"), bg="#e94560", fg="white",
                  relief="flat", padx=15, pady=8, cursor="hand2",
                  command=on_select).pack(pady=(0, 15))

    # ---------- Command Processing ----------

    def _extract_app_name(self, text):
        text = text.lower().strip()
        prefixes = [
            r"^abrir\s+", r"^abre\s+", r"^abrime\s+", r"^abrí\s+",
            r"^iniciar\s+", r"^inicia\s+", r"^lanzar\s+", r"^lanza\s+",
            r"^ejecutar\s+", r"^ejecuta\s+", r"^abrir el\s+", r"^abre el\s+",
            r"^abrime el\s+", r"^abrí el\s+", r"^abrir la\s+", r"^abre la\s+",
            r"^abrime la\s+", r"^abrir\s+el\s+", r"^quiero\s+", r"^necesito\s+",
            r"^por favor\s+", r"^abrime\s+el\s+", r"^abrime\s+la\s+",
            r"^abrir\s+la\s+", r"^ábreme\s+", r"^open\s+", r"^launch\s+",
            r"^start\s+", r"^run\s+",
        ]
        app = text
        for p in prefixes:
            app = re.sub(p, "", app).strip()
        if not app:
            app = text
        return app

    def _map_special_words(self, text):
        special = {
            "bloc de notas": "notepad",
            "paint": "mspaint",
            "explorador": "explorer",
            "símbolo del sistema": "cmd",
            "terminal": "cmd",
            "panel de control": "control",
            "configuración": "ms-settings",
            "ajustes": "ms-settings",
            "chrome": "chrome",
            "google chrome": "chrome",
            "firefox": "firefox",
            "mozilla firefox": "firefox",
            "edge": "msedge",
            "microsoft edge": "msedge",
            "opera": "opera",
            "brave": "brave",
            "spotify": "spotify",
            "música": "spotify",
            "discord": "discord",
            "slack": "slack",
            "teams": "teams",
            "word": "winword",
            "excel": "excel",
            "powerpoint": "powerpoint",
            "outlook": "outlook",
            "code": "code",
            "vs code": "code",
            "visual studio code": "code",
            "vscode": "code",
            "warp": "warp",
            "opencode": "opencode",
            "telegram": "telegram",
            "whatsapp": "whatsapp",
            "zoom": "zoom",
            "vlc": "vlc",
            "steam": "steam",
            "spotube": "spotube",
            "juegos": "steam",
            "cortana": "cortana",
            "calendario": "outlookcal",
            "cámara": "camera",
            "fotos": "photos",
            "reloj": "clock",
            "alarma": "clock",
            "notas": "notepad",
            "mapas": "maps",
            "calculadora": "calc",
            "administrador de tareas": "taskmgr",
            "task manager": "taskmgr",
            "regedit": "regedit",
            "editor del registro": "regedit",
            "administrador de dispositivos": "devmgmt",
            "bluetooth": "fsquirt",
            "escritorio remoto": "mstsc",
            "libre office": "soffice",
            "jupyter": "jupyter-notebook",
            "python": "python",
            "git bash": "git-bash",
            "youtube": "chrome",
            "netflix": "msedge",
            "calculator": "calc",
            "settings": "ms-settings",
            "control panel": "control",
            "file explorer": "explorer",
            "notepad": "notepad",
            "command prompt": "cmd",
            "power shell": "powershell",
        }
        text_lower = text.lower().strip()
        if text_lower in special:
            return special[text_lower]
        for phrase, mapped in special.items():
            if phrase in text_lower:
                return mapped
        return text

    def _try_all_match_attempts(self, text, check_training=True):
        if not text:
            return None
        text = text.lower().strip()

        if check_training and text in self.training_map:
            app_name = self.training_map[text]
            path = self.executables.get(app_name)
            if path:
                return (path, app_name)
            where_path = self._find_by_where(app_name)
            if where_path:
                return (where_path, app_name)

        candidates = set()
        candidates.add(text)
        candidates.add(self._extract_app_name(text))
        candidates.add(self._map_special_words(text))
        candidates.add(self._map_special_words(self._extract_app_name(text)))

        for t in candidates:
            if not t:
                continue
            if t == "ms-settings":
                return ("ms-settings", "Configuración")
            exact = self.executables.get(t)
            if exact:
                return (exact, t)
            where_path = self._find_by_where(t)
            if where_path:
                base = os.path.splitext(os.path.basename(where_path))[0]
                return (where_path, base)

        best_score = 0
        best = None
        for t in candidates:
            if not t:
                continue
            for name, path in self.executables.items():
                simple = os.path.splitext(os.path.basename(path))[0].lower()
                if t == name or t == simple:
                    return (path, name)
                if len(t) >= 3 and (t in name or name in t):
                    return (path, name)

                score = SequenceMatcher(None, t, name).ratio()
                alt = SequenceMatcher(None, t, simple).ratio()
                score = max(score, alt)
                if t and name and t[0] != name[0]:
                    score *= 0.5
                if score > best_score:
                    best_score = score
                    best = (path, name)

        if best_score >= 0.55:
            return best

        return None

    def _process_command(self, text, _unused):
        print(f"[DEBUG] Transcribed: '{text}'", file=sys.stderr)
        self.show_overlay(f"Escuché: \"{text}\"", "#bdfff4", 2.5)

        match = self._try_all_match_attempts(text)
        if match:
            path, name = match
            self.show_overlay(f"\"{text}\" → {name}", "#00ff88", 2.5)
            self._launch(path, name)
            return True

        self.root.after(500, self._show_teach_dialog, text)
        return False

    def _find_by_where(self, app_name):
        try:
            result = subprocess.run(
                f'where {app_name}.exe {app_name}',
                shell=True, capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.strip().splitlines():
                line = line.strip()
                if line.lower().endswith(".exe") and os.path.isfile(line):
                    return line
            for line in result.stdout.strip().splitlines():
                line = line.strip()
                if os.path.isfile(line):
                    return line
        except:
            pass
        return None

    def _launch(self, path, name):
        self.show_overlay(f"Abriendo {name}...", "#00ff88", 1.5)
        print(f"[DEBUG] Launching: {path}", file=sys.stderr)

        if path == "ms-settings":
            subprocess.Popen("start ms-settings:", shell=True)
            return

        def _do_launch():
            try:
                ctypes.windll.shell32.ShellExecuteW(0, "open", path, None, None, 1)
            except Exception as e:
                print(f"[ERROR] Launch failed: {e}", file=sys.stderr)
                self.root.after(0, self.show_overlay, f"Error al abrir {name}", "#e94560", 2.0)

        threading.Thread(target=_do_launch, daemon=True).start()

    # ---------- Overlay ----------

    def show_overlay(self, text, color="#e94560", duration=1.5):
        if self.overlay_window and not hasattr(self.overlay_window, '_persistent'):
            try:
                self.overlay_window.destroy()
            except:
                pass

        if self.overlay_window and hasattr(self.overlay_window, '_persistent'):
            self.overlay_window.label.config(text=text, fg=color)
            return

        self.overlay_window = tk.Toplevel(self.root)
        self.overlay_window.overrideredirect(True)
        self.overlay_window.attributes("-topmost", True)
        self.overlay_window.attributes("-alpha", 0.92)
        self.overlay_window.configure(bg="#1a1a2e")

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        win_w, win_h = 420, 60
        x = (screen_w - win_w) // 2
        y = screen_h - 120
        self.overlay_window.geometry(f"{win_w}x{win_h}+{x}+{y}")

        self.overlay_window.label = tk.Label(self.overlay_window, text=text,
                         font=("Segoe UI", 14, "bold"), fg=color, bg="#1a1a2e",
                         wraplength=400)
        self.overlay_window.label.pack(expand=True, fill="both")

        self.overlay_window.lift()
        if duration > 0:
            self.root.after(int(duration * 1000), self._hide_overlay)

    def show_persistent_overlay(self, text, color="#e94560"):
        self.show_overlay(text, color, duration=0)
        self.overlay_window._persistent = True

    def _hide_overlay(self):
        if self.overlay_window:
            try:
                self.overlay_window.destroy()
            except:
                pass
            self.overlay_window = None

    # ---------- Startup ----------

    def add_to_startup(self):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_SET_VALUE)
            exe_path = sys.executable
            script_path = os.path.abspath(__file__)
            winreg.SetValueEx(key, "VoiceLauncher", 0, winreg.REG_SZ,
                              f'"{exe_path}" "{script_path}"')
            winreg.CloseKey(key)
            print("[DEBUG] Added to startup", file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] Failed to add to startup: {e}", file=sys.stderr)

    def remove_from_startup(self):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key, "VoiceLauncher")
            winreg.CloseKey(key)
            print("[DEBUG] Removed from startup", file=sys.stderr)
        except:
            pass

    def on_closing(self):
        print("[DEBUG] Closing...", file=sys.stderr)
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.destroy()

# ============================================================
# Main
# ============================================================

if __name__ == "__main__":
    root = tk.Tk()
    app = VoiceLauncher(root)
    root.mainloop()
