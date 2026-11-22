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
voice_lock = threading.Lock()
desktop_webview = None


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
        if path == "/api/status":
            try:
                models = client.models() if config.AI_PROVIDER != "cloud" else [config.CLOUD_MODEL]
                self.send_json({"ok": True, "provider": config.AI_PROVIDER, "model": config.OLLAMA_MODEL if config.AI_PROVIDER != "cloud" else config.CLOUD_MODEL, "models": models})
            except Exception as exc:
                self.send_json({"ok": False, "provider": config.AI_PROVIDER, "model": config.OLLAMA_MODEL, "error": str(exc)})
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
        path = urlparse(self.path).path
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
        global voice_active
        from arist_core import config
        if not config.VOSK_MODEL_PATH or not Path(config.VOSK_MODEL_PATH).is_dir():
            events.put({"type": "voice_status", "ok": False, "message": "Falta configurar el modelo de voz Vosk."})
            return
        voice = Voice()
        events.put({"type": "voice_status", "ok": True, "message": "En segundo plano · di ARIST"})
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
            last_error = None
            while True:
                try:
                    voice.wake_loop(process_voice, config.WAKE_WORD, config.VOSK_MODEL_PATH, on_wake=on_wake)
                    return
                except Exception as exc:
                    message = "Windows no pudo abrir el micrófono. Revisa el acceso de micrófono para aplicaciones de escritorio y vuelve a intentarlo." if "-9999" in str(exc) else str(exc)
                    if message != last_error:
                        events.put({"type": "voice_status", "ok": False, "message": message})
                        last_error = message
                    threading.Event().wait(12)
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
