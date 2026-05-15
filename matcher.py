import os
import re
import json
import subprocess
import sys
from difflib import SequenceMatcher

try:
    from rapidfuzz import fuzz, utils
    RAPIDFUZZ_AVAILABLE = True
except ImportError:
    RAPIDFUZZ_AVAILABLE = False


class AppMatcher:
    def __init__(self, executables=None):
        self.executables = executables or {}
        self.training_map = {}

    def load_training(self, path):
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    self.training_map = json.load(f)
                return True
            except Exception:
                pass
        return False

    def save_training(self, path):
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(self.training_map, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"[ERROR] Guardando training: {e}", file=sys.stderr)
            return False

    def learn(self, spoken, app_name):
        self.training_map[spoken.lower().strip()] = app_name

    def extract_app_name(self, text):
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
        return app if app else text

    def map_special_words(self, text):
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
            "league of legends": "leagueclient",
            "league": "leagueclient",
            "lol": "leagueclient",
            "valorant": "valorant",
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

    def find_match(self, text):
        if not text:
            return None
        text = text.lower().strip()

        if text in self.training_map:
            app_name = self.training_map[text]
            path = self.executables.get(app_name)
            if path:
                return (path, app_name)
            where_path = self._find_by_where(app_name)
            if where_path:
                return (where_path, app_name)

        candidates = set()
        candidates.add(text)
        candidates.add(self.extract_app_name(text))
        candidates.add(self.map_special_words(text))
        candidates.add(self.map_special_words(self.extract_app_name(text)))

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

        best_score = 0.0
        best = None

        for t in candidates:
            if not t or len(t) < 2:
                continue
            for name, path in self.executables.items():
                simple = os.path.splitext(os.path.basename(path))[0].lower()

                if t == name or t == simple:
                    return (path, name)
                if len(t) >= 3 and (t in name or name in t):
                    return (path, name)

                if RAPIDFUZZ_AVAILABLE:
                    score = max(
                        fuzz.ratio(t, name, processor=utils.default_process) / 100.0,
                        fuzz.ratio(t, simple, processor=utils.default_process) / 100.0,
                        fuzz.partial_ratio(t, name) / 100.0 * 0.9
                    )
                else:
                    score = max(
                        SequenceMatcher(None, t, name).ratio(),
                        SequenceMatcher(None, t, simple).ratio()
                    )

                if t and name and t[0] != name[0]:
                    score *= 0.8

                if score > best_score:
                    best_score = score
                    best = (path, name)

        threshold = 0.50 if RAPIDFUZZ_AVAILABLE else 0.55
        if best_score >= threshold:
            return best

        return None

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
        except Exception:
            pass
        return None
