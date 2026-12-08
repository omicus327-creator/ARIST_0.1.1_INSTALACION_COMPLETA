# ARIST 0.1.1

Asistente modular para Windows enfocado en programación, revisión de proyectos, voz, modelado paramétrico y gestión de impresión 3D.

> Base inicial: las comprobaciones de sintaxis no equivalen a pruebas con impresoras físicas, micrófonos ni modelos locales.

## 1. Requisitos

- Windows 10 u 11.
- Python 3.10 o superior. Para compatibilidad de bibliotecas de audio, se recomienda Python 3.11 o 3.12. El núcleo y modo texto pueden funcionar con Python 3.13.
- 8 GB de RAM. Comienza con `llama3.2`; si el equipo se queda corto de memoria, prueba `llama3.2:1b`.
- Internet para descargar Ollama/modelos, usar reconocimiento de voz Google y proveedores cloud.
- Micrófono para voz.
- OctoPrint o Moonraker configurado para controlar una impresora compatible.

## 2. Instalar el núcleo

1. Extrae el ZIP en una carpeta, por ejemplo `C:\ARIST`.
2. Abre PowerShell dentro de esa carpeta.
3. Ejecuta:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\INSTALAR_ARIST.ps1
```

El instalador crea el entorno virtual `.venv`, instala las dependencias base, crea `.env` y las carpetas necesarias. No modifica la instalación global de Python.

Instalación manual equivalente:

```powershell
cd C:\ARIST
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Bibliotecas base: `requests` (conexiones HTTP), `python-dotenv` (configuración) y `pytest` (soporte de pruebas).

## 3. Ollama y modelo de IA

Ejecuta:

```powershell
.\INSTALAR_OLLAMA.ps1
```

El script comprueba Ollama, ofrece instalarlo con `winget` si falta, descarga `llama3.2` solo si no está instalado y comprueba la API local.

Instalación manual:

1. Instala Ollama desde https://ollama.com/download/windows.
2. Abre Ollama.
3. Ejecuta:

```powershell
ollama pull llama3.2
ollama list
ollama run llama3.2
```

Escribe `/bye` para salir de la prueba. ARIST ya está configurado para `ARIST_MODEL=llama3.2` en `.env`. Si ese modelo ya está instalado, no lo descargues otra vez.

Alternativa más pequeña para equipos con memoria limitada:

```powershell
ollama pull llama3.2:1b
```

Después cambia en `.env`:

```ini
ARIST_MODEL=llama3.2:1b
```

No es necesario descargar ambos. El modelo se descarga por separado y no está incluido en el ZIP.

## 4. Iniciar ARIST

```powershell
.\.venv\Scripts\python.exe arist.py
```

También puedes usar `run_arist.bat` después de instalar dependencias.

## 5. Voz (opcional)

Ejecuta:

```powershell
.\INSTALAR_VOZ.ps1
```

Equivalente manual:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
```

Modos:

```powershell
.\.venv\Scripts\python.exe arist.py --voz
.\.venv\Scripts\python.exe arist.py --voz-manual
```

`--voz` escucha continuamente. `--voz-manual` espera Enter antes de cada instrucción.

Para una transcripción continua completamente local con Vosk:

```powershell
.\.venv\Scripts\python.exe arist.py --escucha-local
```

Este modo convierte el habla en texto localmente y permite consultar el nivel aproximado del sonido con `estado auditivo`. No identifica tipos de sonido (como puertas, perros o alarmas) ni ubica fuentes sin un modelo adicional especializado.

Para que ARIST también clasifique sonidos ambientales localmente (por ejemplo, habla, música, animales, alarmas o lluvia), instala el modelo acústico una vez:

```powershell
.\DESCARGAR_MODELO_AUDITIVO.ps1
.\.venv\Scripts\python.exe arist.py --escucha-auditiva
```

El clasificador AST entrenado con AudioSet procesa ventanas de aproximadamente 10 segundos y devuelve etiquetas probables con confianza. Vosk sigue transcribiendo el habla; las etiquetas recientes se incluyen como contexto al conversar y `qué escuchas` informa las estimaciones. El modelo ocupa aproximadamente 90 MB; la primera descarga requiere Internet, pero el análisis posterior es local. Las etiquetas pueden equivocarse: no reconoce la ubicación ni identidad de la fuente, y no sustituye alarmas, sistemas de seguridad ni evaluación humana. `--escucha-local` conserva la transcripción sin clasificación acústica.

En el modo normal de texto también puedes escribir `escucha` para activar el micrófono en segundo plano y `basta` para detenerlo. Escribe `callate` para silenciar la lectura de respuestas y `dicta` para reactivarla.

**Limitación importante:** el reconocimiento de las instrucciones usa Google Speech Recognition y requiere Internet. La síntesis de voz con `pyttsx3` es local. PyAudio puede fallar si no hay wheel compatible con tu versión de Python. Si ocurre en Python 3.13, prueba Python 3.11 o 3.12 y crea el entorno con esa versión; no hace falta desinstalar Python 3.13.

Ejemplo con Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-voice.txt
```

## 6. Palabra clave «ARIST»

Si está disponible el modelo incluido en `models/vosk-model-small-es-0.42`, ARIST lo usa automáticamente. Para instalar Vosk o descargar el modelo si falta, ejecuta:

```powershell
.\DESCARGAR_MODELO_VOSK.ps1
```

Instala Vosk, descarga el modelo pequeño de español y configura la ruta en `.env`. Después:

```powershell
.\.venv\Scripts\python.exe arist.py --activar-voz
```

Vosk detecta localmente la palabra clave. La transcripción de la orden posterior sigue usando Google Speech Recognition y requiere Internet. Por tanto, esta versión no tiene reconocimiento de órdenes completamente offline.

## 7. Programar y aplicar cambios

Puedes pedir una tarea con `programa <tarea>` o `corrige <problema>`, o preparar un cambio concreto con `modifica archivo <ruta> | <cambio>`. Para que ARIST proponga cambios en su propio código, usa `autoprograma <cambio>`. Después escribe `implementalo`.

ARIST muestra los archivos que propone modificar y pide confirmación. La autoprogramación se limita a archivos Python dentro del proyecto; comprueba la sintaxis y ejecuta las pruebas existentes en una copia temporal antes de guardar. Los archivos existentes se respaldan en `backups`. No ejecuta comandos arbitrarios para realizar los cambios.

## 8. Comprobar instalación

```powershell
.\COMPROBAR_INSTALACION.ps1
```

Comprueba dependencias, Ollama, modelos y ayuda de ARIST. Las dependencias de voz pueden aparecer como ausentes si no se instalaron.

## 9. Configurar impresora 3D

Edita `.env` con el Bloc de notas. No compartas este archivo: puede contener claves API.

OctoPrint:

```ini
ARIST_PRINTER_BACKEND=octoprint
ARIST_OCTOPRINT_URL=http://IP_DE_TU_OCTOPRINT
ARIST_OCTOPRINT_API_KEY=TU_CLAVE_API
```

Moonraker / Klipper:

```ini
ARIST_PRINTER_BACKEND=moonraker
ARIST_MOONRAKER_URL=http://IP_DE_TU_MOONRAKER
ARIST_MOONRAKER_API_KEY=
```

En esta versión los backends implementados son OctoPrint y Moonraker. No existe un protocolo universal para todas las impresoras. Otras marcas requieren adaptadores específicos y pruebas con su modelo y firmware.

## 10. Carpetas y comandos

- `workspace/`: proyectos que ARIST puede leer y revisar.
- `backups/`: copias previas al reemplazo de archivos.
- `print_files/`: modelos 3D y G-code.
- `data/arist.sqlite3`: historial local de trabajos.

Escribe `ayuda` para ver las palabras clave y variantes reconocidas. Entre ellas:

- Búsqueda web: `ARIST, busca <consulta>` o `busca <consulta>` abre Google en el navegador; si escribes solo `ARIST, busca`, la siguiente instrucción será la consulta. ARIST no descarga ni lee los resultados o páginas.
- Modelado 3D: `ARIST, MODELA <descripción>` genera un diseño paramétrico en `print_files/`; también puedes decir `ARIST, MODELA` y describirlo en el siguiente mensaje. En modo palabra clave, di primero `ARIST` y después `MODELA`. `cancelar modelado` cancela una solicitud pendiente.
- Los modelos iniciales usan geometría paramétrica (cubos, cilindros, esferas y operaciones booleanas) con medidas en milímetros. ARIST guarda el diseño editable `.scad` y pide confirmación; si OpenSCAD está instalado o se configura `ARIST_OPENSCAD_PATH` en `.env`, también exporta un `.stl`.
- Para exportar STL, instala OpenSCAD y configura `ARIST_OPENSCAD_PATH` con la ruta completa a `openscad.exe` en `.env`; por ejemplo, `C:\Program Files\OpenSCAD\openscad.exe`.
- Voz: `escucha`, `basta`, `callate`, `dicta`; también `--voz`, `--voz-manual` y `--activar-voz`.
- Programación: `programa <tarea>`, `corrige <problema>`, `modifica archivo <ruta> | <cambio>`, `autoprograma <cambio>` y luego `implementalo`.
- Archivos: `lee archivo <ruta>`, `lista carpeta <ruta>`, `crea archivo <ruta> | <descripción>`, `revisa archivo <ruta>`, `revisa proyecto` y `comprueba sintaxis <archivo.py>`.
- Memoria: `memoria`, `leer memoria <dirección>`, `escribe memoria <dirección> <valor>`.
- Control local: `abre archivo <ruta>`, `reproduce multimedia <ruta>`, `mueve cursor <x> <y>`, `clic` y `estado equipo`.
- Impresión: `lista archivos 3d`, `carga archivo <archivo.gcode>`, `inicia impresion <archivo.gcode>`, `estado impresora` e `historial`.
- Sistema de archivos: `unidades`, `lista directorios`, `crea directorio <ruta>`, `elimina directorio <ruta>` y `cambia permisos <ruta> <r|w>`.
- Finalizar: `salir`.

La generación del modelo no inicia ni envía una impresión. Revisa las dimensiones y el STL antes de usar Cura o PrusaSlicer para laminarlo. El laminado automático de STL/3MF/OBJ aún no está implementado; coloca el G-code resultante en `print_files/`. Las cargas e inicios requieren confirmación.

ARIST guarda las conversaciones, el contexto del modelo y la memoria simulada en la carpeta `conversaciones` dentro del proyecto. El historial de conversación queda en `conversaciones.jsonl`; el contexto que se restaura al iniciar está en `contexto_ia.json`, y las 1,024 posiciones de memoria en `memoria.json`.

## 11. Limitaciones conocidas

- El ZIP no contiene Ollama ni el modelo Llama; se instalan/descargan por separado. El modelo pequeño de Vosk está incluido en esta distribución.
- El reconocimiento de instrucciones por voz necesita Internet.
- La clasificación de sonidos ambientales requiere instalar el modelo opcional con `DESCARGAR_MODELO_AUDITIVO.ps1`; sus predicciones no son infalibles.
- El modelado es paramétrico y se limita a primitivas y operaciones booleanas; para exportar STL hace falta OpenSCAD. Las formas orgánicas o artísticas no están cubiertas por esta primera versión.
- No se ha validado la compatibilidad con todas las impresoras.
- Laminado automático todavía no está implementado.
- El seguimiento automático de trabajos es limitado.
- La revisión sintáctica no garantiza que un programa funcione.
- Las pruebas físicas deben realizarse en el equipo y con el hardware correspondiente.

## 12. Seguridad

- Revisa los modelos, sus medidas, el material y el G-code antes de imprimir.
- No compartas `.env` ni claves API.
- Mantén OctoPrint/Moonraker en red privada; usa VPN o acceso seguro para conexiones remotas.
- Comprueba impresora, material, temperaturas, cama y G-code antes de iniciar una impresión.
