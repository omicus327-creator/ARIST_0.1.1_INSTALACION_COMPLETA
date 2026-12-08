from __future__ import annotations

import json
import threading
import time


class Voice:
    def __init__(self, microphone=None):
        self.microphone = microphone
        self._vosk_model = None
        self._background_stop: threading.Event | None = None
        self._background_lock = threading.Lock()
        self._background_thread: threading.Thread | None = None
        self.tts = None
        self.speech_enabled = True
        try:
            import pyttsx3

            self.tts = pyttsx3.init()
            self.tts.setProperty("rate", 175)
        except Exception:
            self.tts = None

    def say(self, text):
        print("ARIST:", text)
        if self.tts and self.speech_enabled:
            try:
                self.tts.say(text)
                self.tts.runAndWait()
            except Exception:
                self.tts = None

    def set_speech_enabled(self, enabled):
        self.speech_enabled = bool(enabled)

    @property
    def is_listening(self):
        with self._background_lock:
            return self._background_stop is not None and not self._background_stop.is_set()

    def _get_vosk_model(self):
        from vosk import Model
        from . import config

        if not config.VOSK_MODEL_PATH:
            raise RuntimeError("Configura ARIST_VOSK_MODEL_PATH para el reconocimiento local.")
        if self._vosk_model is None:
            self._vosk_model = Model(config.VOSK_MODEL_PATH)
        return self._vosk_model

    def listen(self, timeout=8, limit=20, stop_event=None):
        """Transcribe localmente con Vosk; el audio no se envía a servicios externos."""
        try:
            import pyaudio
            from vosk import KaldiRecognizer
        except Exception as exc:
            raise RuntimeError("Instala la voz local con: pip install -r requirements-wakeword.txt") from exc

        model = self._get_vosk_model()
        pa = pyaudio.PyAudio()
        stream = None
        try:
            options = {
                "format": pyaudio.paInt16,
                "channels": 1,
                "rate": 16000,
                "input": True,
                "frames_per_buffer": 4000,
            }
            if self.microphone is not None:
                options["input_device_index"] = self.microphone
            stream = pa.open(**options)
            recognizer = KaldiRecognizer(model, 16000)
            started = time.monotonic()
            heard_speech = False
            while True:
                if stop_event is not None and not stop_event.is_set():
                    return ""
                data = stream.read(4000, exception_on_overflow=False)
                if recognizer.AcceptWaveform(data):
                    text = json.loads(recognizer.Result()).get("text", "").strip()
                    if text:
                        return text
                else:
                    partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
                    heard_speech = heard_speech or bool(partial)
                elapsed = time.monotonic() - started
                if elapsed >= (timeout + limit if heard_speech else timeout):
                    final_text = json.loads(recognizer.FinalResult()).get("text", "").strip()
                    if final_text:
                        return final_text
                    raise TimeoutError("No detecté una instrucción de voz.")
        finally:
            if stream:
                stream.stop_stream()
                stream.close()
            pa.terminate()

    def start_listening(self, callback, on_error=None):
        with self._background_lock:
            if self._background_stop and not self._background_stop.is_set():
                return False
            stop_event = threading.Event()
            self._background_stop = stop_event

        def listen_loop():
            try:
                while not stop_event.is_set():
                    try:
                        text = self.listen(timeout=4, limit=20, stop_event=stop_event)
                    except TimeoutError:
                        continue
                    if text.strip() and not stop_event.is_set():
                        callback(text)
            except Exception as exc:
                if not stop_event.is_set():
                    if on_error:
                        on_error(exc)
                    self.say(f"La escucha se detuvo: {exc}")
            finally:
                with self._background_lock:
                    if self._background_stop is stop_event:
                        self._background_stop = None
                    if self._background_thread is threading.current_thread():
                        self._background_thread = None

        thread = threading.Thread(target=listen_loop, name="ARIST-manual-listener", daemon=True)
        with self._background_lock:
            self._background_thread = thread
        thread.start()
        return True

    def stop_listening(self):
        with self._background_lock:
            stop_event = self._background_stop
            if not stop_event or stop_event.is_set():
                return False
            stop_event.set()
            self._background_stop = None
            thread = self._background_thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=2)
        return True

    def wake_loop(self, callback, wake_word="arist", model_path="", on_wake=None, run_event=None, on_ready=None):
        try:
            import pyaudio
            from vosk import KaldiRecognizer, Model
        except Exception as exc:
            raise RuntimeError("Para voz local instala requirements-wakeword.txt") from exc
        if not model_path:
            raise RuntimeError("Configura ARIST_VOSK_MODEL_PATH con el modelo español Vosk.")

        model = Model(model_path)
        pa = pyaudio.PyAudio()
        stream = None
        recognizer = KaldiRecognizer(model, 16000)
        should_run = lambda: run_event is None or run_event.is_set()
        try:
            options = {
                "format": pyaudio.paInt16,
                "channels": 1,
                "rate": 16000,
                "input": True,
                "frames_per_buffer": 8000,
            }
            if self.microphone is not None:
                options["input_device_index"] = self.microphone
            stream = pa.open(**options)
            stream.start_stream()
            if on_ready:
                on_ready(True)
            self.say(f"Activación local por palabra clave habilitada. Di {wake_word}.")
            while should_run():
                data = stream.read(4000, exception_on_overflow=False)
                if not should_run():
                    break
                if not recognizer.AcceptWaveform(data):
                    continue
                text = json.loads(recognizer.Result()).get("text", "").lower()
                if wake_word.lower() not in text:
                    continue

                stream.stop_stream()
                stream.close()
                stream = None
                if on_wake:
                    on_wake()
                self.say("Te escucho.")
                try:
                    prompt = self.listen(timeout=8, limit=25, stop_event=run_event)
                    if prompt.strip() and should_run():
                        callback(prompt)
                except Exception as exc:
                    self.say(f"No pude procesar la instrucción: {exc}")
                finally:
                    if not should_run():
                        break
                    stream = pa.open(**options)
                    stream.start_stream()
                    recognizer = KaldiRecognizer(model, 16000)
        finally:
            if on_ready:
                on_ready(False)
            if stream:
                stream.stop_stream()
                stream.close()
            pa.terminate()
