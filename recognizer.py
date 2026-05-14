import json
import os
import sys
import speech_recognition as sr


class SpeechRecognizer:
    def __init__(self, model_dir="models"):
        self.google_recognizer = sr.Recognizer()
        self.google_recognizer.energy_threshold = 300
        self.google_recognizer.dynamic_energy_threshold = False

        self.vosk_model = None
        self.vosk_available = False

        base_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(base_dir, model_dir)

        if os.path.isdir(model_path):
            for entry in os.scandir(model_path):
                if entry.is_dir() and "vosk" in entry.name.lower():
                    try:
                        import vosk
                        self.vosk_model = vosk.Model(entry.path)
                        self.vosk_available = True
                        print(f"[DEBUG] Vosk cargado: {entry.name}", file=sys.stderr)
                    except Exception as e:
                        print(f"[DEBUG] Vosk no cargado: {e}", file=sys.stderr)
                    break

        if not self.vosk_available:
            print("[DEBUG] Vosk no disponible, solo Google STT", file=sys.stderr)

    def recognize(self, raw_audio_bytes):
        if not raw_audio_bytes or len(raw_audio_bytes) < 1600:
            return "", None

        text, engine = "", None

        if self.vosk_available:
            text = self._recognize_vosk(raw_audio_bytes)
            if text:
                return text, "vosk"

        if not text:
            text = self._recognize_google(raw_audio_bytes)
            if text:
                return text, "google"

        return "", None

    def _recognize_vosk(self, raw_bytes):
        try:
            import vosk
            rec = vosk.KaldiRecognizer(self.vosk_model, 16000)
            rec.SetWords(False)
            if rec.AcceptWaveform(raw_bytes):
                result = json.loads(rec.Result())
                text = result.get("text", "").strip()
                if text:
                    return text
            rec.FinalizeResult()
            result = json.loads(rec.FinalResult())
            text = result.get("text", "").strip()
            if text:
                return text
        except Exception as e:
            print(f"[DEBUG] Vosk error: {e}", file=sys.stderr)
        return ""

    def _recognize_google(self, raw_bytes):
        try:
            audio_data = sr.AudioData(raw_bytes, 16000, 2)
            text = self.google_recognizer.recognize_google(audio_data, language="es-ES")
            return text.strip()
        except sr.UnknownValueError:
            print("[DEBUG] Google: no se entendio el audio", file=sys.stderr)
        except sr.RequestError as e:
            print(f"[ERROR] Google API: {e}", file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] Google: {e}", file=sys.stderr)
        return ""
