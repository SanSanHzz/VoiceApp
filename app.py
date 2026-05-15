import tkinter as tk
import threading
import os
import sys
import json
import subprocess
import ctypes
import ctypes.wintypes
import winreg

import sounddevice as sd

from audio_capture import AudioCapturer
from recognizer import SpeechRecognizer
from matcher import AppMatcher
from scanner import scan_executables

try:
    from pystray import MenuItem, Icon
    PYSTRAY_AVAILABLE = True
except ImportError:
    PYSTRAY_AVAILABLE = False

from PIL import Image, ImageDraw

APP_NAME = "Voice Launcher"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
TRAINING_FILE = os.path.join(APP_DIR, "training_data.json")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")

HOTKEY_ID = 1
WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
VK_BACKTICK = 0xC0


def create_tray_icon():
    img = Image.new('RGB', (64, 64), color=(26, 26, 46))
    draw = ImageDraw.Draw(img)
    draw.ellipse([12, 12, 52, 52], fill=(233, 69, 96))
    draw.polygon([(26, 18), (26, 42), (38, 30)], fill=(26, 26, 46))
    draw.rectangle([31, 36, 33, 46], fill=(26, 26, 46))
    draw.ellipse([29, 44, 35, 50], fill=(26, 26, 46))
    return img


class VoiceLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("500x300")
        self.root.configure(bg="#1a1a2e")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self.tray_icon = None
        self.minimize_to_tray = True
        self.is_listening = False
        self.hotkey_hwnd = None
        self.overlay_window = None
        self.mic_device = None
        self.audio_capturer = None
        self._load_config()

        self.recognizer = SpeechRecognizer()
        self.executables = {}
        self.matcher = AppMatcher()
        self.matcher.load_training(TRAINING_FILE)

        self.build_ui()
        self.setup_tray()
        self.scan_apps()
        self.register_hotkey()

        if "--startup" in sys.argv:
            self.add_to_startup()
        if "--nostartup" in sys.argv:
            self.remove_from_startup()

        self.root.withdraw()
        print("[DEBUG] Voice Launcher iniciado", file=sys.stderr)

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

        tk.Label(info_frame,
                 text="Presioná Ctrl + `  para grabar (se detiene solo)",
                 font=("Segoe UI", 10), fg="#e94560", bg="#1a1a2e").pack()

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
        print("[DEBUG] System tray iniciado", file=sys.stderr)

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
        except Exception:
            return "Desconocido"

    def _show_mic_info(self):
        try:
            info = f"Mic: {self._get_mic_name()}"
            self.mic_label.config(text=info)
            self.show_overlay(info, "#00ff88", 3.0)
        except Exception as e:
            self.mic_label.config(text=f"Error: {e}")

    def _save_config(self):
        try:
            cfg = {"mic_device": self.mic_device}
            with open(CONFIG_FILE, 'w') as f:
                json.dump(cfg, f)
        except Exception:
            pass

    def _load_config(self):
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r') as f:
                    cfg = json.load(f)
                    self.mic_device = cfg.get("mic_device", None)
        except Exception:
            pass
        self._validate_mic_device()

    def _validate_mic_device(self):
        if self.mic_device is None:
            return
        try:
            devices = sd.query_devices()
            if self.mic_device < 0 or self.mic_device >= len(devices):
                raise ValueError("Index out of range")
            if devices[self.mic_device]["max_input_channels"] == 0:
                raise ValueError("Not an input device")
        except Exception as e:
            print(f"[DEBUG] Mic device {self.mic_device} invalido: {e}. Usando default.", file=sys.stderr)
            self.mic_device = None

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
            self._save_config()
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
            exes = scan_executables()
            self.root.after(0, self._on_scan_done, exes)

        threading.Thread(target=_scan, daemon=True).start()

    def _on_scan_done(self, exes):
        self.executables = exes
        self.matcher.executables = exes
        self.apps_label.config(text=f"{len(exes)} aplicaciones disponibles")
        print(f"[DEBUG] {len(exes)} apps escaneadas", file=sys.stderr)

    # ---------- Hotkey ----------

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

        user32.RegisterHotKey(hwnd, HOTKEY_ID, MOD_CONTROL, VK_BACKTICK)

        msg = ctypes.wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                self.root.after(0, self._toggle_listening)
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        user32.DestroyWindow(hwnd)
        user32.UnregisterHotKey(hwnd, HOTKEY_ID)

    # ---------- Recording ----------

    def _toggle_listening(self):
        if self.is_listening:
            self._cancel_recording()
        else:
            self._start_listening()

    def _start_listening(self):
        if not self.executables:
            self.show_overlay("Sin aplicaciones escaneadas", "#e94560")
            return

        self.is_listening = True
        self.show_persistent_overlay("Escuchando...", "#e94560")

        self.audio_capturer = AudioCapturer(device=self.mic_device)
        self.audio_capturer.start(on_complete=self._on_audio_captured)

    def _cancel_recording(self):
        self.is_listening = False
        if self.audio_capturer:
            self.audio_capturer.cancel()
            self.audio_capturer = None
        self._hide_overlay()

    def _on_audio_captured(self, raw_audio_bytes, duration):
        self.is_listening = False
        self.audio_capturer = None

        if not raw_audio_bytes or len(raw_audio_bytes) < 3200:
            self.root.after(0, self.show_overlay, "No se detectó voz", "#e94560", 2.0)
            return

        self.root.after(0, self.show_overlay, "Procesando...", "#00ff88")
        print(f"[DEBUG] Audio capturado: {len(raw_audio_bytes)} bytes ({duration:.1f}s)", file=sys.stderr)

        def process():
            text, engine = self.recognizer.recognize(raw_audio_bytes)
            engine_label = {"vosk": "offline", "google": "online"}.get(engine, "?")
            print(f"[DEBUG] Transcripción ({engine_label}): '{text}'", file=sys.stderr)

            if not text:
                self.root.after(0, self._show_overlay_delayed, "No entendí. Intentá de nuevo.", "#e94560", 2.0)
                return

            self.root.after(0, self._process_text, text)

        threading.Thread(target=process, daemon=True).start()

    # ---------- Command Processing ----------

    def _process_text(self, text):
        self.show_overlay(f"\"{text}\"", "#bdfff4", 2.5)
        match = self.matcher.find_match(text)
        if match:
            path, name = match
            self.show_overlay(f"{name}", "#00ff88", 2.5)
            self._launch(path, name)
        else:
            self.root.after(500, self._show_teach_dialog, text)

    def _launch(self, path, name):
        self.show_overlay(f"Abriendo {name}...", "#00ff88", 1.5)
        print(f"[DEBUG] Lanzando: {path}", file=sys.stderr)

        if path == "ms-settings":
            subprocess.Popen("start ms-settings:", shell=True)
            return

        def _do_launch():
            try:
                ctypes.windll.shell32.ShellExecuteW(0, "open", path, None, None, 1)
            except Exception as e:
                print(f"[ERROR] Launch: {e}", file=sys.stderr)
                self.root.after(0, self.show_overlay, f"Error al abrir {name}", "#e94560", 2.0)

        threading.Thread(target=_do_launch, daemon=True).start()

    # ---------- Teach Dialog ----------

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
            self.matcher.learn(spoken, app_name)
            self.matcher.save_training(TRAINING_FILE)
            self.show_overlay(f"Aprendí: \"{spoken}\" → {app_name}", "#00ff88", 3.0)
            dialog.destroy()

        tk.Button(dialog, text="Enseñar esta app",
                  font=("Segoe UI", 11, "bold"), bg="#e94560", fg="white",
                  relief="flat", padx=15, pady=8, cursor="hand2",
                  command=on_select).pack(pady=(0, 15))

    # ---------- Overlay ----------

    def show_overlay(self, text, color="#e94560", duration=1.5):
        if self.overlay_window and not hasattr(self.overlay_window, '_persistent'):
            try:
                self.overlay_window.destroy()
            except Exception:
                pass
            self.overlay_window = None

        if self.overlay_window:
            if hasattr(self.overlay_window, '_hide_id'):
                try:
                    self.root.after_cancel(self.overlay_window._hide_id)
                except Exception:
                    pass
            self.overlay_window.label.config(text=text, fg=color)
            if hasattr(self.overlay_window, '_persistent'):
                del self.overlay_window._persistent
            if duration > 0:
                self.overlay_window._hide_id = self.root.after(
                    int(duration * 1000), self._hide_overlay)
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
            except Exception:
                pass
            self.overlay_window = None

    def _show_overlay_delayed(self, *args):
        self.show_overlay(*args)

    # ---------- Startup ----------

    def add_to_startup(self):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_SET_VALUE)
            exe_dir = os.path.dirname(sys.executable)
            pythonw = os.path.join(exe_dir, "pythonw.exe")
            if not os.path.exists(pythonw):
                pythonw = sys.executable
            script_path = os.path.abspath(__file__)
            winreg.SetValueEx(key, "VoiceLauncher", 0, winreg.REG_SZ,
                              f'"{pythonw}" "{script_path}"')
            winreg.CloseKey(key)
            print("[DEBUG] Agregado a startup", file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] Startup: {e}", file=sys.stderr)

    def remove_from_startup(self):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key, "VoiceLauncher")
            winreg.CloseKey(key)
            print("[DEBUG] Removido de startup", file=sys.stderr)
        except Exception:
            pass

    def on_closing(self):
        print("[DEBUG] Cerrando...", file=sys.stderr)
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = VoiceLauncher(root)
    root.mainloop()
