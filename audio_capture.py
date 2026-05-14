import sounddevice as sd
import numpy as np
import threading
import time
import winsound
import sys


class AudioCapturer:
    def __init__(self, device=None, silence_timeout=1.2,
                 min_recording_duration=0.6, max_recording_duration=12.0,
                 no_speech_timeout=3.0,
                 noise_profile_duration=0.5, threshold_multiplier=2.5):
        self.device = device
        self.silence_timeout = silence_timeout
        self.min_duration = min_recording_duration
        self.max_duration = max_recording_duration
        self.no_speech_timeout = no_speech_timeout
        self.noise_profile_duration = noise_profile_duration
        self.threshold_multiplier = threshold_multiplier

        self.is_recording = False
        self.stream = None
        self.audio_buffer = bytearray()
        self._on_complete = None
        self._last_speech_time = 0.0
        self._start_time = 0.0
        self._has_speech = False
        self._noise_rms = None
        self._speech_threshold = None

        self._block_size = 4800

    def _compute_rms(self, frame):
        arr = np.frombuffer(frame, dtype=np.int16).astype(np.float64)
        if len(arr) == 0:
            return 0.0
        return np.sqrt(np.mean(arr ** 2))

    def _is_speech_frame(self, frame):
        rms = self._compute_rms(frame)
        if self._speech_threshold is None:
            return False
        return rms > self._speech_threshold

    def start(self, on_complete):
        self.audio_buffer = bytearray()
        self._on_complete = on_complete
        self._last_speech_time = 0.0
        self._start_time = time.time()
        self._has_speech = False
        self._noise_rms = None
        self._speech_threshold = None
        self.is_recording = True

        self._beep(880, 120)

        profile_frames = []
        profile_lock = threading.Lock()
        profile_complete = threading.Event()

        def profile_callback(indata, frames, time_info, status):
            with profile_lock:
                profile_frames.append(bytes(indata))

        self._noise_rms = 10.0
        self._speech_threshold = 30.0

        try:
            profile_stream = sd.RawInputStream(
                samplerate=16000, blocksize=self._block_size,
                dtype='int16', channels=1,
                device=self.device, callback=profile_callback
            )
            profile_stream.start()
            time.sleep(self.noise_profile_duration)
            profile_stream.stop()
            profile_stream.close()

            with profile_lock:
                if profile_frames:
                    combined = b''.join(profile_frames)
                    noise_rms = self._compute_rms(combined)
                    self._noise_rms = max(noise_rms, 1.0)
                else:
                    self._noise_rms = 10.0
            self._speech_threshold = self._noise_rms * self.threshold_multiplier
            print(f"[DEBUG] Noise RMS: {self._noise_rms:.1f}, Threshold: {self._speech_threshold:.1f}",
                  file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] Noise profiling: {e}", file=sys.stderr)

        def callback(indata, frames, time_info, status):
            if not self.is_recording:
                return
            chunk = bytes(indata)
            self.audio_buffer.extend(chunk)

            if self._is_speech_frame(chunk):
                if not self._has_speech:
                    self._has_speech = True
                    print("[DEBUG] Speech detected", file=sys.stderr)
                self._last_speech_time = time.time()

        devices_to_try = [self.device, None]
        stream_opened = False
        for dev in devices_to_try:
            try:
                self.stream = sd.RawInputStream(
                    samplerate=16000, blocksize=self._block_size,
                    dtype='int16', channels=1,
                    device=dev, callback=callback
                )
                self.stream.start()
                stream_opened = True
                break
            except Exception:
                continue

        if not stream_opened:
            self.is_recording = False
            print(f"[ERROR] No se pudo abrir ningun microfono", file=sys.stderr)
            if on_complete:
                on_complete(b"", 0.0)
            return

        threading.Thread(target=self._monitor_thread, daemon=True).start()

    def _monitor_thread(self):
        while self.is_recording:
            time.sleep(0.05)
            elapsed = time.time() - self._start_time
            silence = time.time() - self._last_speech_time if self._has_speech else 999.0

            if elapsed >= self.max_duration:
                break
            if not self._has_speech and elapsed >= self.no_speech_timeout:
                break
            if self._has_speech and silence >= self.silence_timeout and elapsed >= self.min_duration:
                break

        self._finish()

    def _finish(self):
        if not self.is_recording:
            return
        self.is_recording = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

        duration = time.time() - self._start_time
        audio = bytes(self.audio_buffer) if self.audio_buffer else b""

        if audio and len(audio) >= 1600 and self._has_speech:
            self._beep(660, 100)
        else:
            self._beep(220, 200)

        if self._on_complete:
            self._on_complete(audio, duration)

    def cancel(self):
        self.is_recording = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def _beep(self, freq, duration_ms):
        try:
            winsound.Beep(freq, duration_ms)
        except Exception:
            pass
