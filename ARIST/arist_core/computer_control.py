"""Acciones locales y visibles bajo demanda; sin captura de pantalla ni teclado."""

import csv
import ctypes
import os
import re
import shutil
import subprocess
import webbrowser
from urllib.parse import quote_plus, urlencode
from pathlib import Path
from urllib.parse import urlencode


OPENABLE_EXTENSIONS = {
    ".txt", ".md", ".pdf", ".rtf", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".csv", ".png", ".jpg", ".jpeg", ".gif", ".bmp",
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".wma", ".mp4", ".mkv",
    ".avi", ".mov", ".webm", ".wmv",
}
MEDIA_EXTENSIONS = {
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".wma", ".mp4", ".mkv",
    ".avi", ".mov", ".webm", ".wmv",
}
MAX_GOOGLE_QUERY_LENGTH = 500


def _open_external_url(url: str) -> None:
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        program_files = Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
        program_files_x86 = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
        browsers = [
            local / "Programs/Opera GX/opera.exe",
            local / "Programs/Opera GX/launcher.exe",
            program_files / "Opera GX/opera.exe",
            program_files_x86 / "Opera GX/opera.exe",
        ]
        for browser in browsers:
            if browser.is_file():
                try:
                    subprocess.Popen([str(browser), "--new-window", url],
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    return
                except OSError:
                    continue
        raise FileNotFoundError("No encontre Opera GX. Instala Opera GX para abrir enlaces desde ARIST.")
    if webbrowser.open_new_tab(url):
        return
    if os.name == "nt":
        try:
            os.startfile(url)
            return
        except OSError:
            pass
    raise OSError("No se pudo abrir Opera GX.")


def open_url_in_browser(url: str) -> None:
    """Open a user-requested URL in Opera GX on Windows."""
    _open_external_url(url)

def launch_application(name: str) -> str:
    """Open a known web shortcut or an installed Start Menu app shortcut."""
    if os.name != "nt":
        raise OSError("Abrir aplicaciones solo esta disponible en Windows.")
    name = name.strip().strip('"')
    normalized = name.casefold().strip()
    if normalized in {"yt", "youtube", "youtube.com"}:
        _open_external_url("https://www.youtube.com")
        return "YouTube en el navegador"
    if not name or any(char in name for char in "\\/:*") or name in {".", ".."}:
        raise ValueError("Escribe solo el nombre de la aplicacion, por ejemplo: abre Calculadora.")
    roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    wanted = normalized.removesuffix(".lnk")
    matches = []
    for root in roots:
        if root.is_dir():
            matches.extend(path for path in root.rglob("*.lnk") if path.stem.casefold() == wanted)
    if not matches:
        raise FileNotFoundError(f"No encontre un acceso directo del menu Inicio para '{name}'.")
    if len(matches) > 1:
        options = ", ".join(path.parent.name for path in matches[:5])
        raise ValueError(f"Hay varios accesos directos llamados '{name}' ({options}). Usa el nombre completo del acceso directo.")
    os.startfile(str(matches[0]))
    return matches[0].stem


def search_internet(query: str) -> str:
    """Open results in the default browser; do not fetch or save them."""
    query = query.strip()
    if not query:
        raise ValueError("Escribe que quieres buscar.")
    url = "https://www.google.com/search?q=" + quote_plus(query)
    _open_external_url(url)
    return query


def desktop_command(prompt: str) -> tuple[str, str | None] | None:
    command = prompt.strip()
    command = re.sub(r"^(?:oye\s+)?arist[, :]\s*", "", command, flags=re.I)
    command = re.sub(r"^(?:por\s+favor|porfavor|pofavor|porfa)\s*,?\s+", "", command, flags=re.I)
    search = re.match(r"^(?:busca|buscar)\s+(?:en internet|en la web)\s+(.+)$", command, re.I)
    if search:
        query = search.group(1).strip()
        if len(query) > MAX_GOOGLE_QUERY_LENGTH:
            raise ValueError(f"La búsqueda no puede superar {MAX_GOOGLE_QUERY_LENGTH} caracteres.")
        url = "https://www.google.com/search?q=" + quote_plus(query)
        return f"Envié la búsqueda de '{query}' a Opera GX. ARIST no lee ni guarda los resultados.", url
    app = re.match(r"^(?:abre|abrir|inicia|iniciar)\s+(?:la\s+|el\s+)?(?:(?:aplicaci[o\u00f3]n|app)\s+)?(.+)$", command, re.I)
    if app:
        name = app.group(1).strip().rstrip(".!?")
        if name.casefold().startswith(("archivo ", "carpeta ", "documento ", "enlace ", "url ")):
            return None
        if name.casefold() in {"yt", "youtube", "youtube.com"}:
            return "Envié YouTube a Opera GX.", "https://www.youtube.com"
        try:
            opened = launch_application(name)
        except FileNotFoundError:
            if re.match(r"^(?:abre|abrir|inicia|iniciar)\s+(?:la\s+|el\s+)?(?:aplicaci[o\u00f3]n|app)\s+", command, re.I):
                raise
            return None
        return f"Abri {opened}.", None
    return None


def handle_desktop_command(prompt: str) -> str | None:
    action = desktop_command(prompt)
    if action is None:
        return None
    answer, url = action
    if url:
        _open_external_url(url)
    return answer

def _existing_file(raw_path: str) -> Path:
    path = Path(raw_path.strip().strip('"')).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No encontré el archivo: {path}")
    return path


def open_file(raw_path: str) -> Path:
    path = _existing_file(raw_path)
    if path.suffix.lower() not in OPENABLE_EXTENSIONS:
        raise ValueError("Por seguridad solo se abren documentos, imágenes y archivos multimedia compatibles.")
    os.startfile(str(path))
    return path


def play_media(raw_path: str) -> Path:
    path = _existing_file(raw_path)
    if path.suffix.lower() not in MEDIA_EXTENSIONS:
        raise ValueError("El archivo no tiene un formato de audio o video compatible.")
    os.startfile(str(path))
    return path


def search_google(query: str) -> str:
    query = query.strip()
    if not query:
        raise ValueError("Escribe qué quieres buscar en Google.")
    if len(query) > MAX_GOOGLE_QUERY_LENGTH:
        raise ValueError(f"La búsqueda no puede superar {MAX_GOOGLE_QUERY_LENGTH} caracteres.")
    url = "https://www.google.com/search?" + urlencode({"q": query})
    if not webbrowser.open(url, new=2):
        raise RuntimeError("No pude abrir Google en el navegador predeterminado.")
    return url


def move_pointer(x: int, y: int) -> tuple[int, int]:
    if os.name != "nt":
        raise OSError("El control del cursor está disponible en Windows.")
    user32 = ctypes.windll.user32
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"Coordenadas fuera de pantalla; usa x=0–{width - 1}, y=0–{height - 1}.")
    if not user32.SetCursorPos(x, y):
        raise OSError("Windows no pudo mover el cursor.")
    return x, y


def click_pointer() -> None:
    if os.name != "nt":
        raise OSError("El control del cursor está disponible en Windows.")
    user32 = ctypes.windll.user32
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # botón izquierdo abajo
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # botón izquierdo arriba


def switch_tab(direction: int = 1) -> None:
    """Cambia la pestaña de la aplicación activa con Ctrl+PageUp/PageDown."""
    if os.name != "nt":
        raise OSError("El cambio de pestañas está disponible en Windows.")
    if direction not in (-1, 1):
        raise ValueError("La dirección debe ser -1 (anterior) o 1 (siguiente).")
    user32 = ctypes.windll.user32
    keyup = 0x0002
    vk_control = 0x11
    vk_page = 0x21 if direction < 0 else 0x22
    user32.keybd_event(vk_control, 0, 0, 0)
    user32.keybd_event(vk_page, 0, 0, 0)
    user32.keybd_event(vk_page, 0, keyup, 0)
    user32.keybd_event(vk_control, 0, keyup, 0)


def _is_system32_path(path: Path) -> bool:
    """Comprueba la carpeta System32 real, incluyendo rutas con enlaces."""
    if os.name != "nt":
        return False
    windows_dir = Path(os.environ.get("WINDIR", r"C:\Windows")).resolve()
    system32 = (windows_dir / "System32").resolve()
    candidate = path.resolve()
    try:
        candidate.relative_to(system32)
        return True
    except ValueError:
        return False


def move_file(source: str, destination: str) -> Path:
    """Mueve un archivo/carpeta y rechaza cualquier origen o destino en System32."""
    src = Path(source.strip().strip('"')).expanduser().resolve()
    dst = Path(destination.strip().strip('"')).expanduser().resolve()
    if _is_system32_path(src) or _is_system32_path(dst):
        raise PermissionError("ARIST no puede mover archivos hacia ni desde la carpeta System32.")
    if not src.exists():
        raise FileNotFoundError(f"No encontré el origen: {src}")
    if not dst.parent.exists():
        raise FileNotFoundError(f"No existe la carpeta de destino: {dst.parent}")
    return Path(shutil.move(str(src), str(dst)))


def system_snapshot() -> str:
    if os.name != "nt":
        raise OSError("El monitoreo está disponible en Windows.")

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("Windows no pudo leer el estado de memoria.")

    result = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="mbcs",
        errors="replace",
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    process_names = []
    for row in csv.reader(result.stdout.splitlines()):
        if row and row[0] not in process_names:
            process_names.append(row[0])
    total_gb = status.ullTotalPhys / (1024 ** 3)
    free_gb = status.ullAvailPhys / (1024 ** 3)
    visible_names = ", ".join(process_names[:30]) or "no disponible"
    extra = max(0, len(process_names) - 30)
    suffix = f" (y {extra} más)" if extra else ""
    return (
        f"RAM: {status.dwMemoryLoad}% usada; {free_gb:.1f} GB libres de {total_gb:.1f} GB.\n"
        f"Procesos activos ({len(process_names)} nombres): {visible_names}{suffix}.\n"
        "Consulta puntual: no monitorea en segundo plano."
    )
