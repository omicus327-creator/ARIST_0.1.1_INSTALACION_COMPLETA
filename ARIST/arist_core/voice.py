from __future__ import annotations
import array
from concurrent.futures import ThreadPoolExecutor
import math
import sys
import time

class Voice:
    def __init__(self, microphone=None):
        self.microphone=microphone; self.sr=None; self.tts=None
        self.speech_enabled=True
        self._background_stop=None
        self.latest_volume_db=-96.0
        self.latest_volume_level='sin datos'
        self.latest_audio_events=[]
        self.latest_audio_events_at=0.0
        self.audio_event_detection_enabled=False
        try:
            import speech_recognition as sr
            self.sr=sr; self.rec=sr.Recognizer()
        except Exception: self.rec=None
        try:
            import pyttsx3
            self.tts=pyttsx3.init(); self.tts.setProperty('rate',175)
        except Exception: self.tts=None
    def say(self,text):
        print('ARIST:',text)
        if self.tts and self.speech_enabled:
            try: self.tts.say(text); self.tts.runAndWait()
            except Exception: self.tts=None
    def set_speech_enabled(self,enabled):
        self.speech_enabled=enabled
    @property
    def is_listening(self):
        return self._background_stop is not None
    def start_listening(self,callback):
        if not self.rec: raise RuntimeError('Instala dependencias de voz: pip install -r requirements-voice.txt')
        if self._background_stop: return False
        microphone=self.sr.Microphone(device_index=self.microphone)
        def receive_audio(recognizer,audio):
            try:
                text=recognizer.recognize_google(audio,language='es-MX')
            except self.sr.UnknownValueError:
                return
            except self.sr.RequestError as e:
                self.say(f'Error de reconocimiento de voz: {e}')
                return
            if text.strip():
                callback(text)
        self._background_stop=self.rec.listen_in_background(
            microphone,receive_audio,phrase_time_limit=20
        )
        print('Escuchando... Escribe "basta" para desactivar el micrófono.')
        return True
    def stop_listening(self):
        if not self._background_stop: return False
        stop=self._background_stop
        self._background_stop=None
        stop(wait_for_stop=False)
        return True
    def listen(self,timeout=8,limit=20):
        if not self.rec: raise RuntimeError('Instala dependencias de voz: pip install -r requirements-voice.txt')
        with self.sr.Microphone(device_index=self.microphone) as source:
            self.rec.adjust_for_ambient_noise(source,duration=.4)
            print('Escuchando...')
            audio=self.rec.listen(source,timeout=timeout,phrase_time_limit=limit)
        return self.rec.recognize_google(audio,language='es-MX')
    def _update_volume(self,data):
        samples=array.array('h')
        samples.frombytes(data)
        if sys.byteorder!='little': samples.byteswap()
        if not samples: return
        rms=math.sqrt(sum(value*value for value in samples)/len(samples))
        self.latest_volume_db=20*math.log10(rms/32768.0) if rms else -96.0
        if rms < 100: self.latest_volume_level='silencio'
        elif rms < 500: self.latest_volume_level='bajo'
        elif rms < 1500: self.latest_volume_level='moderado'
        else: self.latest_volume_level='alto'
    def auditory_status(self):
        if self.latest_volume_level=='sin datos' and not self.latest_audio_events:
            return 'Todavía no hay datos de nivel auditivo.'
        status='Nivel sonoro no calibrado'
        if self.latest_volume_level!='sin datos':
            db=max(-96.0,self.latest_volume_db)
            status=f'Nivel sonoro {self.latest_volume_level} ({db:.1f} dBFS aproximados)'
        if self.latest_audio_events and time.time()-self.latest_audio_events_at <= 20:
            events=', '.join(f'{label} ({confidence:.0%})' for label,confidence in self.latest_audio_events)
            return f'{status}. El modelo estima estos sonidos recientes: {events}. Son predicciones, no certezas.'
        if self.audio_event_detection_enabled:
            return f'{status}. Todavía no hay una clasificación reciente de sonidos.'
        return f'{status}. Solo se mide el nivel: la detección de sonidos ambientales no está activada.'
    def audio_context(self):
        if not self.latest_audio_events or time.time()-self.latest_audio_events_at > 20:
            return ''
        events=', '.join(f'{label} ({confidence:.0%})' for label,confidence in self.latest_audio_events)
        return (
            'Contexto acústico local estimado en la ventana reciente: '
            f'{events}. Son predicciones probabilísticas, no hechos confirmados.'
        )
    def listen_offline_loop(self,callback,model_path='',wake_word='',event_classifier=None):
        try:
            from vosk import Model, KaldiRecognizer
            import json, pyaudio
        except Exception as e:
            raise RuntimeError('Instala vosk y PyAudio: pip install -r requirements-voice.txt -r requirements-wakeword.txt') from e
        if not model_path:
            raise RuntimeError('Configura ARIST_VOSK_MODEL_PATH con la carpeta del modelo español Vosk.')
        model=Model(model_path)
        pa=pyaudio.PyAudio()
        try:
            stream=pa.open(format=pyaudio.paInt16,channels=1,rate=16000,input=True,frames_per_buffer=4000,input_device_index=self.microphone)
        except TypeError:
            stream=pa.open(format=pyaudio.paInt16,channels=1,rate=16000,input=True,frames_per_buffer=4000)
        recognizer=KaldiRecognizer(model,16000)
        stream.start_stream()
        self.audio_event_detection_enabled=event_classifier is not None
        event_executor=ThreadPoolExecutor(max_workers=1) if event_classifier else None
        event_future=None
        event_audio=bytearray()
        event_window_bytes=163840*2
        print('Escucha local activada.')
        try:
            while True:
                data=stream.read(4000,exception_on_overflow=False)
                self._update_volume(data)
                if event_classifier:
                    event_audio.extend(data)
                    if event_future is not None and event_future.done():
                        try:
                            self.latest_audio_events=event_future.result()
                            self.latest_audio_events_at=time.time()
                        except Exception as exc:
                            self.say(f'Error al clasificar el audio ambiental: {exc}')
                            event_classifier=None
                            self.audio_event_detection_enabled=False
                        event_future=None
                    if event_classifier and event_future is None and len(event_audio)>=event_window_bytes:
                        audio_window=bytes(event_audio[:event_window_bytes])
                        del event_audio[:event_window_bytes]
                        event_future=event_executor.submit(event_classifier.classify_pcm,audio_window)
                if not recognizer.AcceptWaveform(data): continue
                text=json.loads(recognizer.Result()).get('text','').strip().lower()
                if not text: continue
                if wake_word:
                    wake=wake_word.lower().strip()
                    if wake not in text: continue
                    parts=text.split(wake,1)
                    text=parts[1].strip() if len(parts)>1 else ''
                    if not text:
                        self.say('Te escucho.')
                        continue
                callback(text)
        finally:
            if event_executor:
                event_executor.shutdown(wait=True)
            stream.stop_stream()
            stream.close()
            pa.terminate()
    def wake_loop(self, callback, wake_word='arist', model_path=''):
        self.say(f'Activación por palabra clave habilitada. Di {wake_word}.')
        self.listen_offline_loop(callback,wake_word=wake_word,model_path=model_path)
