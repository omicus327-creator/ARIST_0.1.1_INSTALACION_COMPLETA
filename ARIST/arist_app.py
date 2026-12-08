"""Interfaz web local de ARIST. Se sirve únicamente en localhost."""
from __future__ import annotations

import json
import base64
import binascii
import os
import queue
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from arist_core import config
from arist_core import computer_control
from arist_core.ai import AIClient
from arist_core.conversation_store import ConversationStore
from arist_core.voice import Voice

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
store = ConversationStore(config.MEMORY_DIR)
client = AIClient(store)
client_lock = threading.Lock()
events = queue.Queue()
overlay_events = queue.Queue()
glow_flag = config.DATA_DIR / "neon-listening.flag"
voice_active = False
voice_enabled = True
voice_ready = False
dictation_active = False
voice_instance = None
selected_microphone_index = None
selected_microphone_name = ""
microphone_change_lock = threading.Lock()
voice_run_event = threading.Event()
voice_run_event.set()
voice_lock = threading.Lock()
desktop_webview = None


def handle_dictation_text(text):
    events.put({"type": "voice_transcription", "text": text})


def handle_dictation_error(exc):
    global dictation_active
    with voice_lock:
        dictation_active = False
    events.put({"type": "voice_dictation_error", "message": str(exc)})
    events.put({"type": "voice_control", "dictation_active": False})
    if voice_enabled:
        voice_run_event.set()


def enumerate_microphones():
    try:
        import pyaudio
    except Exception:
        return [], None
    audio = pyaudio.PyAudio()
    try:
        try:
            default_index = int(audio.get_default_input_device_info()["index"])
        except Exception:
            default_index = None
        devices = []
        by_name = {}
        for index in range(audio.get_device_count()):
            info = audio.get_device_info_by_index(index)
            if int(info.get("maxInputChannels", 0)) <= 0:
                continue
            name = str(info.get("name", "Micrófono")).strip()
            if not name:
                continue
            api = audio.get_host_api_info_by_index(int(info["hostApi"])).get("name", "")
            item = {"index": index, "name": name, "host_api": api, "default": index == default_index}
            key = name.casefold()
            if key not in by_name:
                by_name[key] = len(devices)
                devices.append(item)
            elif index == default_index:
                devices[by_name[key]] = item
        return devices, default_index
    finally:
        audio.terminate()


def load_microphone_preference():
    path = config.DATA_DIR / "arist-preferences.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("microphone_name", "")).strip()
    except (OSError, ValueError, TypeError):
        return ""


def save_microphone_preference(name):
    path = config.DATA_DIR / "arist-preferences.json"
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(current, dict):
            current = {}
    except (OSError, ValueError, TypeError):
        current = {}
    current["microphone_name"] = name
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/moodle":
            self.send_response(302); self.send_header("Location", config.MOODLE_URL); self.end_headers(); return
        if path == "/api/events":
            pending = []
            while True:
                try: pending.append(events.get_nowait())
                except queue.Empty: break
            self.send_json({"events": pending, "listening": voice_active})
            return
        if path == "/api/briefing":
            from datetime import datetime
            hour = datetime.now().hour
            greeting = "Buenos días" if hour < 12 else ("Buenas tardes" if hour < 19 else "Buenas noches")
            projects = []
            try:
                projects = [p.name for p in sorted(config.WORKSPACE.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:4]]
            except OSError: pass
            self.send_json({"greeting": greeting, "projects": projects, "moodle": config.MOODLE_URL})
            return
        if path == "/api/audio-devices":
            devices, default_index = enumerate_microphones()
            self.send_json({"ok": True, "devices": devices, "default_index": default_index, "selected_index": selected_microphone_index, "selected_name": selected_microphone_name})
            return
        if path == "/api/status":
            try:
                models = client.models() if config.AI_PROVIDER != "cloud" else [config.CLOUD_MODEL]
                self.send_json({"ok": True, "provider": config.AI_PROVIDER, "model": config.OLLAMA_MODEL if config.AI_PROVIDER != "cloud" else config.CLOUD_MODEL, "models": models, "microphone_enabled": voice_enabled, "microphone_ready": voice_ready, "dictation_active": dictation_active, "microphone_index": selected_microphone_index, "microphone_name": selected_microphone_name})
            except Exception as exc:
                self.send_json({"ok": False, "provider": config.AI_PROVIDER, "model": config.OLLAMA_MODEL, "error": str(exc), "microphone_enabled": voice_enabled, "microphone_ready": voice_ready, "dictation_active": dictation_active, "microphone_index": selected_microphone_index, "microphone_name": selected_microphone_name})
            return
        if path in {"/", "/index.html"}:
            body = (ROOT / "web" / "index.html").read_bytes()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
            return
        if path in {"/style.css", "/blue.css", "/app.js"}:
            name = path.lstrip("/")
            body = (ROOT / "web" / name).read_bytes()
            kind = "text/css" if name.endswith(".css") else "text/javascript"
            self.send_response(200); self.send_header("Content-Type", f"{kind}; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        global selected_microphone_index, selected_microphone_name, dictation_active, voice_active
        path = urlparse(self.path).path
        if path == "/api/audio-device":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(size))
                index = payload.get("index")
                if not isinstance(index, int) or isinstance(index, bool):
                    raise ValueError("Selecciona un micrófono de la lista.")
                devices, _ = enumerate_microphones()
                selected = next((device for device in devices if device["index"] == index), None)
                if selected is None:
                    self.send_json({"error": "Ese micrófono ya no está disponible."}, 409)
                    return
                with microphone_change_lock:
                    was_dictation = dictation_active
                    voice_run_event.clear()
                    if voice_instance and was_dictation:
                        voice_instance.stop_listening()
                    for _ in range(20):
                        if not voice_ready:
                            break
                        threading.Event().wait(0.05)
                    with voice_lock:
                        selected_microphone_index = selected["index"]
                        selected_microphone_name = selected["name"]
                        if voice_instance:
                            voice_instance.microphone = selected_microphone_index
                    save_microphone_preference(selected_microphone_name)
                    if was_dictation and voice_instance:
                        if not voice_instance.start_listening(handle_dictation_text, on_error=handle_dictation_error):
                            with voice_lock:
                                dictation_active = False
                            self.send_json({"error": "No pude iniciar el micrófono seleccionado."}, 409)
                            return
                    elif voice_enabled:
                        voice_run_event.set()
                events.put({"type": "microphone_selected", "index": selected_microphone_index, "name": selected_microphone_name})
                self.send_json({"ok": True, "index": selected_microphone_index, "name": selected_microphone_name, "dictation_active": dictation_active})
            except (ValueError, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
            except OSError as exc:
                self.send_json({"error": f"No pude guardar el micrófono: {exc}"}, 500)
            return
        if path == "/api/voice":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(size))
                enabled = payload.get("dictation")
                if not isinstance(enabled, bool):
                    raise ValueError("Indica si quieres iniciar o detener el dictado.")
                if enabled and (not config.VOSK_MODEL_PATH or not Path(config.VOSK_MODEL_PATH).is_dir()):
                    self.send_json({"error": "Falta configurar el modelo de voz Vosk."}, 409)
                    return
                if enabled:
                    if voice_instance is None:
                        self.send_json({"error": "La función de voz todavía está iniciando. Inténtalo de nuevo en un momento."}, 503)
                        return
                    with voice_lock:
                        if dictation_active:
                            self.send_json({"ok": True, "dictation_active": True})
                            return
                        dictation_active = True
                    voice_run_event.clear()
                    for _ in range(20):
                        if not voice_ready:
                            break
                        threading.Event().wait(0.05)
                    started = voice_instance.start_listening(handle_dictation_text, on_error=handle_dictation_error)
                    if not started:
                        with voice_lock:
                            dictation_active = False
                        voice_run_event.set()
                        self.send_json({"error": "El micrófono ya está ocupado por otra escucha."}, 409)
                        return
                else:
                    with voice_lock:
                        dictation_active = False
                        voice_active = False
                    if voice_instance is not None:
                        voice_instance.stop_listening()
                    if voice_enabled:
                        voice_run_event.set()
                    overlay_events.put(False)
                    try:
                        glow_flag.unlink(missing_ok=True)
                    except OSError:
                        pass
                events.put({"type": "voice_control", "dictation_active": enabled})
                self.send_json({"ok": True, "dictation_active": enabled})
            except (ValueError, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
            return
        if path == "/api/new":
            with client_lock:
                from arist_core.ai import SYSTEM_PROMPT
                client.history = [{"role": "system", "content": SYSTEM_PROMPT}]
                store.save_ai_context(client.history)
            self.send_json({"ok": True})
            return
        if path == "/api/vision":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size <= 0 or size > 7_000_000:
                    raise ValueError("La imagen está vacía o supera el límite de 5 MB.")
                payload = json.loads(self.rfile.read(size))
                encoded = payload.get("image", "")
                if isinstance(encoded, str) and encoded.startswith("data:"):
                    encoded = encoded.split(",", 1)[-1]
                image = base64.b64decode(encoded, validate=True)
                if not image or len(image) > 5_000_000:
                    raise ValueError("La imagen está vacía o supera el límite de 5 MB.")
                with client_lock:
                    answer = client.describe_image(base64.b64encode(image).decode("ascii"))
                    store.log("user", "Analizó una imagen de la cámara (la imagen no se guardó).")
                    store.log("assistant", answer)
                self.send_json({"answer": answer})
            except (ValueError, binascii.Error, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 502)
            return
        if path != "/api/chat":
            self.send_error(404); return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 100_000: raise ValueError("El mensaje es demasiado largo.")
            payload = json.loads(self.rfile.read(size))
            prompt = payload.get("message", "").strip()
            if not prompt: raise ValueError("Escribe un mensaje para ARIST.")
            if len(prompt) > 20_000: raise ValueError("El mensaje supera el límite de 20,000 caracteres.")
            desktop_action = computer_control.desktop_command(prompt)
            if desktop_action is not None:
                answer, open_url = desktop_action
                if open_url:
                    computer_control.open_url_in_browser(open_url)
                self.send_json({"answer": answer})
                return
            with client_lock:
                store.log("user", prompt)
                answer = client.chat(prompt)
                store.log("assistant", answer)
            self.send_json({"answer": answer})
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)

    def log_message(self, fmt, *args):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("ARIST está listo en http://127.0.0.1:8765")
    def start_voice():
        global voice_active, voice_ready, voice_instance, selected_microphone_index, selected_microphone_name
        from arist_core import config
        if not config.VOSK_MODEL_PATH or not Path(config.VOSK_MODEL_PATH).is_dir():
            events.put({"type": "voice_status", "ok": False, "message": "Falta configurar el modelo de voz Vosk."})
            return
        microphone_devices, default_microphone = enumerate_microphones()
        preferred_name = load_microphone_preference()
        selected_microphone = next((device for device in microphone_devices if device["name"] == preferred_name), None)
        if selected_microphone is None:
            selected_microphone = next((device for device in microphone_devices if device["index"] == default_microphone), None)
        if selected_microphone:
            selected_microphone_index = selected_microphone["index"]
            selected_microphone_name = selected_microphone["name"]
        voice = Voice(selected_microphone_index)
        voice_instance = voice
        from datetime import datetime
        hour = datetime.now().hour
        greeting = "Buenos días" if hour < 12 else ("Buenas tardes" if hour < 19 else "Buenas noches")
        try:
            recent = sorted(config.WORKSPACE.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
            project_note = f" Veo que tienes {recent[0].name} en tu espacio de proyectos." if recent else ""
        except OSError: project_note = ""
        voice.say(f"{greeting}. Soy ARIST, bienvenida a tu computadora.{project_note} Recuerda revisar Moodle de SEMS UDG.")
        def on_wake():
            global voice_active
            with voice_lock: voice_active = True
            overlay_events.put(True)
            glow_flag.touch()
            events.put({"type": "listening", "active": True})
        def process_voice(prompt):
            global voice_active
            try:
                normalized = " ".join(prompt.lower().strip().split())
                if normalized in {"hand mouse", "activa mouse de mano", "activa el mouse de mano"}:
                    events.put({"type": "hand_mouse", "active": True})
                    voice.say("Activando la cámara para el mouse de mano. Di oye Arist y luego apagar hand mouse para detenerlo.")
                    return
                if normalized in {"apagar hand mouse", "desactivar hand mouse", "detener mouse de mano"}:
                    events.put({"type": "hand_mouse", "active": False})
                    voice.say("Mouse de mano desactivado.")
                    return
                store.log("user", prompt)
                with client_lock: answer = client.chat(prompt)
                store.log("assistant", answer)
                events.put({"type": "voice_message", "prompt": prompt, "answer": answer})
                voice.say(answer)
            except Exception as exc:
                events.put({"type": "voice_error", "message": str(exc)})
            finally:
                with voice_lock: voice_active = False
                overlay_events.put(False)
                try: glow_flag.unlink(missing_ok=True)
                except OSError: pass
                events.put({"type": "listening", "active": False})
        def wake_loop():
            global voice_ready
            last_error = None
            while True:
                voice_run_event.wait()
                try:
                    voice.wake_loop(process_voice, config.WAKE_WORD, config.VOSK_MODEL_PATH, on_wake=on_wake, run_event=voice_run_event, on_ready=lambda ready: report_voice_ready(ready))
                    if not voice_run_event.is_set():
                        continue
                except Exception as exc:
                    if not voice_run_event.is_set():
                        continue
                    with voice_lock:
                        voice_ready = False
                    message = "Windows no pudo abrir el micrófono. Revisa el acceso de micrófono para aplicaciones de escritorio y vuelve a intentarlo." if "-9999" in str(exc) else str(exc)
                    if message != last_error:
                        events.put({"type": "voice_status", "ok": False, "message": message})
                        last_error = message
                    for _ in range(120):
                        if not voice_run_event.is_set():
                            break
                        threading.Event().wait(0.1)
        def report_voice_ready(ready):
            global voice_ready
            with voice_lock:
                voice_ready = bool(ready)
            events.put({"type": "voice_ready", "ready": voice_ready, "enabled": voice_enabled})
        threading.Thread(target=wake_loop, name="ARIST-wakeword", daemon=True).start()

    overlay_script = ROOT / "neon_overlay.ps1"
    if overlay_script.is_file():
        subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(overlay_script), "-FlagPath", str(glow_flag), "-ParentPid", str(os.getpid())], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    threading.Thread(target=start_voice, name="ARIST-voice-setup", daemon=True).start()
    url = "http://127.0.0.1:8765"
    def open_app():
        global desktop_webview
        try:
            import webview
            desktop_webview = webview
            webview.create_window("ARIST — Tu espacio", url, width=1380, height=900,
                                  min_size=(980, 680), text_select=True)
            webview.start(gui="edgechromium", debug=False)
            return
        except Exception as exc:
            events.put({"type": "desktop_error", "message": f"No pude abrir la ventana de ARIST: {exc}"})
        candidates = [Path(shutil.which("msedge") or "__missing_edge__"),
                      Path(sys.prefix) / ".." / ".." / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                      Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                      Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
                      Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Opera GX" / "opera.exe"]
        edge = next((p.resolve() for p in candidates if p.is_file()), None)
        if edge:
            subprocess.Popen([str(edge), f"--app={url}"])
        else:
            webbrowser.open(url)
    threading.Thread(target=server.serve_forever, name="ARIST-web", daemon=True).start()
    try: open_app()
    except KeyboardInterrupt: pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if getattr(sys, "frozen", False):
            import traceback
            log = Path(sys.executable).resolve().parent / "ARIST_error.log"
            try:
                log.write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
        raise
