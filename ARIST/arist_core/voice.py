from __future__ import annotations

import json
import time


class Voice:
    def __init__(self, microphone=None):
        self.microphone = microphone
        self._vosk_model = None
        self.tts = None
        try:
            import pyttsx3
            self.tts = pyttsx3.init()
            self.tts.setProperty("rate", 175)
        except Exception:
            self.tts = None

    def say(self, text):
        print("ARIST:", text)
        if self.tts:
            try:
                self.tts.say(text)
                self.tts.runAndWait()
            except Exception:
                self.tts = None

    def listen(self, timeout=8, limit=20):
        """Transcribe localmente con Vosk; el audio no se envía a servicios externos."""
        try:
            import pyaudio
            from vosk import KaldiRecognizer, Model
        except Exception as exc:
            raise RuntimeError("Instala la voz local con: pip install -r requirements-wakeword.txt") from exc
        from . import config

        if not config.VOSK_MODEL_PATH:
            raise RuntimeError("Configura ARIST_VOSK_MODEL_PATH para el reconocimiento local.")
        if self._vosk_model is None:
            self._vosk_model = Model(config.VOSK_MODEL_PATH)

        pa = pyaudio.PyAudio()
        stream = None
        try:
            options = {"format": pyaudio.paInt16, "channels": 1, "rate": 16000,
                       "input": True, "frames_per_buffer": 4000}
            if self.microphone is not None:
                options["input_device_index"] = self.microphone
            stream = pa.open(**options)
            recognizer = KaldiRecognizer(self._vosk_model, 16000)
            started = time.monotonic()
            heard_speech = False
            while True:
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

    def wake_loop(self, callback, wake_word="oye arist", model_path="", on_wake=None):
        try:
            from vosk import Model, KaldiRecognizer
            import pyaudio
        except Exception as exc:
            raise RuntimeError("Para voz local instala requirements-wakeword.txt") from exc
        if not model_path:
            raise RuntimeError("Configura ARIST_VOSK_MODEL_PATH con el modelo español Vosk.")
        model = Model(model_path)
        pa = pyaudio.PyAudio()
        stream = None
        recognizer = KaldiRecognizer(model, 16000)
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True, frames_per_buffer=8000)
            stream.start_stream()
            self.say(f"Activación local por palabra clave habilitada. Di {wake_word}.")
            while True:
                data = stream.read(4000, exception_on_overflow=False)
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
                    callback(self.listen(timeout=8, limit=25))
                except Exception as exc:
                    self.say(f"No pude procesar la instrucción: {exc}")
                finally:
                    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True, frames_per_buffer=8000)
                    stream.start_stream()
                    recognizer = KaldiRecognizer(model, 16000)
        finally:
            if stream:
                stream.stop_stream()
                stream.close()
            pa.terminate()