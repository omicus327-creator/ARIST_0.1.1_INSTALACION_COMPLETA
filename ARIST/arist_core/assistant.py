from __future__ import annotations
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from . import config
from . import computer_control
from .ai import AIClient
from .coding import ALLOWED_TEXT, MAX_EDIT_SOURCE_CHARS, ProjectTools
from .database import Registry, digest_file
from . import file_manager
from .conversation_store import ConversationStore
from .memory import Memoria
from . import modeling
from .printers import build_printer
from .voice import Voice

GCODE={'.gcode','.gco','.gc'}
MODEL3D={'.stl','.3mf','.obj','.scad'}
class ARIST:
    def __init__(self,voice=None):
        self.voice=voice or Voice(); self.store=ConversationStore(config.MEMORY_DIR)
        self.ai=AIClient(self.store); self.tools=ProjectTools(); self.registry=Registry()
        self.printer=build_printer(config); self.active_job=None; self.memory=Memoria(1024,self.store)
        self.pending_task=None; self.pending_self_programming=False
        self.pending_search=False; self.pending_model=False
        self._command_lock=threading.RLock()
    def say(self,s):
        try: self.store.log('assistant',str(s))
        except OSError: pass
        self.voice.say(s)
    def files3d(self):
        items=[]
        for p in config.PRINT_FILES_DIR.rglob('*'):
            if p.is_file() and p.suffix.lower() in GCODE|MODEL3D: items.append(p)
        return items[:150]
    def list_print_files(self):
        fs=self.files3d()
        if not fs: self.say(f'No encontré archivos 3D ni G-code en {config.PRINT_FILES_DIR}.'); return
        lines=[]
        for p in fs:
            rec=self.registry.find_hash(digest_file(p))
            state=rec['status'] if rec else 'NO ENVIADO'
            lines.append(f'- {p.relative_to(config.PRINT_FILES_DIR)} [{p.suffix.lower()}] | {state}')
        self.say('Archivos encontrados:\n'+'\n'.join(lines))
    def print_history(self):
        rows=self.registry.latest()
        if not rows: self.say('Todavía no hay registros de impresión.'); return
        self.say('Historial de impresión:\n'+'\n'.join(f"#{r['id']} {r['filename']} | {r['status']} | {r['printer']} | {r['created_at']}" for r in rows))
    def find_file(self,name):
        raw=Path(name.strip().strip('"'))
        p=(raw if raw.is_absolute() else config.PRINT_FILES_DIR/raw).resolve()
        try: p.relative_to(config.PRINT_FILES_DIR)
        except ValueError: raise ValueError('El archivo debe estar dentro de la carpeta print_files.')
        if not p.is_file() or p.suffix.lower() not in GCODE|MODEL3D: raise ValueError('No encontré un archivo SCAD, STL, 3MF, OBJ o G-code válido.')
        return p
    def model_3d(self,description):
        spec=modeling.parse_model_spec(self.ai.chat(modeling.modeling_prompt(description)))
        scad_source=modeling.compile_scad(spec)
        config.PRINT_FILES_DIR.mkdir(parents=True,exist_ok=True)
        scad_path=config.PRINT_FILES_DIR/(spec['filename']+'.scad')
        stl_path=config.PRINT_FILES_DIR/(spec['filename']+'.stl')
        can_export_stl=modeling.find_openscad() is not None
        targets=[scad_path]+([stl_path] if can_export_stl else [])
        existing=[path.name for path in targets if path.exists()]
        prompt='Voy a generar el modelo paramétrico '+scad_path.name
        if existing: prompt+=' y reemplazar: '+', '.join(existing)
        if can_export_stl: prompt+=' y exportar '+stl_path.name
        prompt+='. ¿Autorizas guardar el modelo?'
        if not self.confirm(prompt):
            self.say('Modelado cancelado; no se guardaron archivos.')
            return
        stl_data=modeling.export_stl(scad_source)
        scad_path.write_text(scad_source,encoding='utf-8')
        if stl_data is not None:
            stl_path.write_bytes(stl_data)
            self.say(f'Modelo generado: {scad_path} y {stl_path}. Revisa las medidas y el laminado antes de imprimir.')
        else:
            self.say(
                f'Modelo paramétrico generado: {scad_path}. '
                'No se exportó STL porque OpenSCAD no está instalado o no está configurado. '
                'Instálalo o configura ARIST_OPENSCAD_PATH para exportarlo.'
            )
    def slice_file(self,path):
        if path.suffix.lower() in GCODE: return path
        raise RuntimeError('Este archivo 3D necesita laminado. Configura CuraEngine o PrusaSlicer en ARIST_SLICER y ARIST_SLICER_PATH. El perfil de impresión debe configurarse para tu impresora antes de laminar.')
    def upload(self,name):
        if not self.printer: raise RuntimeError('No hay impresora configurada. Configura OctoPrint o Moonraker en .env.')
        p=self.slice_file(self.find_file(name))
        previous=self.registry.find_hash(digest_file(p))
        if previous and previous['status'] in {'CARGADO','IMPRIMIENDO','COMPLETADO'}:
            self.say(f'Este archivo ya figura en el historial como {previous["status"]}; no lo volveré a cargar automáticamente.')
            return
        if not self.confirm(f'¿Autorizas cargar {p.name} a {self.printer.name}? La carga no iniciará la impresión.') : self.say('Carga cancelada.'); return
        remote=self.printer.upload(p); self.registry.add(p,self.printer.name,remote,'CARGADO')
        self.say(f'{p.name} quedó cargado. No se inició la impresión.')
    def start_print(self,name):
        if not self.printer: raise RuntimeError('No hay impresora configurada.')
        p=self.find_file(name)
        if p.suffix.lower() not in GCODE: raise RuntimeError('Primero debes laminar el modelo 3D y generar G-code.')
        rec=self.registry.find_hash(digest_file(p))
        if not rec or rec['status']!='CARGADO': raise RuntimeError('El G-code no aparece cargado en el registro. Usa: carga archivo NOMBRE.gcode')
        if not self.confirm(f'Confirma que la impresora está preparada. ¿Iniciar {p.name}?'): self.say('Inicio cancelado.'); return
        self.printer.start(rec['remote_path']); self.registry.update(rec['id'],'IMPRIMIENDO'); self.active_job=rec['id']; self.say('Orden de inicio enviada.')
    def status(self):
        if not self.printer: raise RuntimeError('No hay impresora configurada.')
        data=self.printer.status(); self.say('Respuesta de estado de impresora:\n'+str(data)[:3500])
    def confirm(self,prompt):
        self.say(prompt+' Responde sí o no.')
        try: ans=self.voice.listen(timeout=8,limit=6).lower()
        except Exception: ans=input('Confirmación (sí/no): ').strip().lower()
        return ans in {'si','sí','si confirmar','sí confirmar','confirmar','adelante'}
    @staticmethod
    def parse_json_response(text):
        fence=re.search(r'```(?:json)?\s*\n(.*?)```',text,re.I|re.S)
        candidate=fence.group(1).strip() if fence else text.strip()
        try:
            value=json.loads(candidate)
        except json.JSONDecodeError:
            start=candidate.find('{'); end=candidate.rfind('}')
            if start<0 or end<=start: raise ValueError('La IA no devolvió un plan JSON válido.')
            value=json.loads(candidate[start:end+1])
        if not isinstance(value,dict) or not isinstance(value.get('operations'),list):
            raise ValueError('El plan no contiene una lista de operaciones.')
        return value
    def implementation_prompt(self):
        chunks=[]
        for rel in self.tools.scan():
            try:
                p,src=self.tools.read(rel,max_chars=5000)
                chunks.append(f'\n### {rel}\n{src}')
            except (OSError,ValueError):
                continue
            if sum(map(len,chunks))>18000: break
        mentioned_paths=re.findall(r'(?:[A-Za-z]:[\\/][^\s,;"\'|]+|(?:\.{0,2}[\\/])?[^\s,;"\'|]+\.[A-Za-z0-9]+)',self.pending_task)
        for raw in dict.fromkeys(mentioned_paths):
            if raw in {'.','..'}: continue
            try:
                p,src=self.tools.read_unrestricted(raw,max_chars=None)
            except (OSError,ValueError):
                continue
            if len(src)>MAX_EDIT_SOURCE_CHARS:
                raise ValueError(f'El archivo {p} supera el límite de {MAX_EDIT_SOURCE_CHARS} caracteres para una modificación segura.')
            chunks.append(f'\n### Archivo indicado: {p}\n{src}')
        return ('Convierte la solicitud en un plan JSON de modificaciones. Devuelve exclusivamente '
                '{"summary":"resumen","operations":[{"path":"ruta absoluta o relativa","content":"contenido completo final"}]}. '
                'Usa el contenido completo para cada archivo modificado; no ejecutes código ni comandos. '
                'Limita los cambios a lo necesario.\nSolicitud:\n'+self.pending_task+
                '\n\nArchivos disponibles:\n'+''.join(chunks))
    def self_implementation_prompt(self):
        excluded={'.git','.venv','venv','__pycache__','node_modules','backups','data','models','print_files','workspace','conversaciones'}
        chunks=[]
        for path in sorted(config.ROOT.rglob('*.py')):
            relative=path.relative_to(config.ROOT)
            if any(part.lower() in excluded for part in relative.parts):
                continue
            try:
                source=path.read_text(encoding='utf-8',errors='replace')[:12000]
            except OSError:
                continue
            chunks.append(f'\n### {relative.as_posix()}\n{source}')
            if sum(map(len,chunks))>=30000: break
        return ('Prepara un plan JSON para modificar únicamente el código Python de ARIST. '
                'Devuelve exclusivamente {"summary":"resumen","operations":[{"path":"ruta relativa a la raíz del proyecto","content":"contenido completo final"}]}. '
                'No añadas comandos ni ejecutes acciones. Mantén intactas las partes no relacionadas.\n'
                'Solicitud:\n'+str(self.pending_task)+'\n\nCódigo fuente actual:\n'+''.join(chunks))
    @staticmethod
    def resolve_self_path(raw):
        path=Path(str(raw).strip().strip('"')).expanduser()
        if not path.is_absolute(): path=config.ROOT/path
        path=path.resolve()
        try:
            relative=path.relative_to(config.ROOT.resolve())
        except ValueError as exc:
            raise ValueError('La autoprogramación solo puede modificar archivos dentro del proyecto ARIST.') from exc
        excluded={'.git','.venv','venv','__pycache__','node_modules','backups','data','models','print_files','workspace','conversaciones'}
        if any(part.lower() in excluded for part in relative.parts):
            raise ValueError('Esta carpeta está excluida de la autoprogramación.')
        if path.suffix.lower() not in {'.py','.pyw'}:
            raise ValueError('La autoprogramación solo puede cambiar archivos Python.')
        return path
    def validate_self_changes(self,prepared):
        for path,content in prepared:
            ast.parse(content,filename=str(path))
        ignored={'.git','.venv','venv','__pycache__','node_modules','backups','data','models','print_files','workspace','conversaciones'}
        def ignore_generated(_directory,names):
            return {name for name in names if name.lower() in ignored or name.lower()=='.env' or name.lower().startswith('.env.')}
        with tempfile.TemporaryDirectory(prefix='arist-preflight-') as temporary:
            stage=Path(temporary)/'project'
            shutil.copytree(config.ROOT,stage,ignore=ignore_generated)
            for path,content in prepared:
                relative=path.relative_to(config.ROOT.resolve())
                if 'tests' in {part.lower() for part in relative.parts}:
                    continue
                staged_path=stage/relative
                staged_path.parent.mkdir(parents=True,exist_ok=True)
                staged_path.write_text(content,encoding='utf-8')
            test_dir=stage/'tests'
            if test_dir.is_dir() and any(test_dir.glob('test_*.py')):
                environment=os.environ.copy()
                for name in tuple(environment):
                    if name.startswith('ARIST_'):
                        environment.pop(name)
                for name,folder in (
                    ('ARIST_MEMORY_DIR','preflight_memory'),
                    ('ARIST_DATA_DIR','preflight_data'),
                    ('ARIST_WORKSPACE','preflight_workspace'),
                    ('ARIST_BACKUP_DIR','preflight_backups'),
                    ('ARIST_PRINT_FILES_DIR','preflight_print_files'),
                ):
                    environment[name]=str(stage/folder)
                environment['ARIST_AI_PROVIDER']='ollama'
                environment['ARIST_OLLAMA_URL']='http://127.0.0.1:1'
                environment['PYTHONPATH']=str(stage)
                result=subprocess.run(
                    [sys.executable,'-m','pytest','-q',str(test_dir)],
                    cwd=stage,capture_output=True,text=True,timeout=120,env=environment
                )
                if result.returncode:
                    details=(result.stdout+'\n'+result.stderr).strip()
                    raise RuntimeError('La validación previa falló; no se guardaron cambios.\n'+details[-6000:])
                return f'Sintaxis Python correcta; pruebas existentes aprobadas.\n{result.stdout.strip()}'
        return 'Sintaxis Python correcta; no hay pruebas existentes para ejecutar.'
    def implement_pending(self):
        if not self.pending_task: raise ValueError('Primero indica qué quieres que ARIST programe o modifique.')
        prompt=self.self_implementation_prompt() if self.pending_self_programming else self.implementation_prompt()
        plan=self.parse_json_response(self.ai.chat(prompt))
        operations=plan['operations']
        if not operations: raise ValueError('El plan no contiene cambios.')
        if len(operations)>20: raise ValueError('El plan contiene demasiadas operaciones; máximo 20.')
        prepared=[]
        seen=set()
        for operation in operations:
            if not isinstance(operation,dict) or operation.get('path') is None or not isinstance(operation.get('content'),str):
                raise ValueError('El plan contiene una operación inválida.')
            path=self.resolve_self_path(operation['path']) if self.pending_self_programming else self.tools.resolve_unrestricted(str(operation['path']))
            if path.suffix.lower() not in ALLOWED_TEXT:
                raise ValueError(f'Extensión no habilitada: {path}')
            if path in seen: raise ValueError(f'El plan repite el archivo: {path}')
            seen.add(path)
            prepared.append((path,operation['content']))
        names='\n'.join(f'- {path}' for path,_ in prepared)
        preflight=self.pending_self_programming
        confirmation=f'Voy a modificar estos archivos:\n{names}\n{plan.get("summary","")}'
        if preflight:
            confirmation+='\nPrimero validaré sintaxis y ejecutaré las pruebas existentes en una copia temporal. Solo guardaré si pasan.'
        if not self.confirm(confirmation+'\n¿Autorizas los cambios?'):
            self.say('Implementación cancelada.')
            return
        if preflight: self.say(self.validate_self_changes(prepared))
        saved=[]
        for path,content in prepared:
            saved.append(self.tools.write_unrestricted_with_backup(str(path),content))
        self.say('Cambios implementados:\n'+'\n'.join(str(path) for path in saved))
        self.pending_task=None; self.pending_self_programming=False
    def search_google(self,query):
        computer_control.search_google(query)
        self.say(f'Abrí los resultados de Google para: {query}. No abrí ni leí las páginas.')
    def handle(self,cmd):
        with self._command_lock:
            return self._handle(cmd)
    def _handle(self,cmd):
        c=cmd.strip(); low=c.lower()
        try:
            desktop_action = computer_control.handle_desktop_command(c)
            if desktop_action is not None:
                self.say(desktop_action)
                return True
        except Exception as e:
            self.say(f'No pude completar la accion: {e}')
            return True
        try: self.store.log('user',c)
        except OSError: pass
        if low in {'salir','terminar','cerrar arist'}:
            self.voice.stop_listening()
            return False
        try:
            if low=='escucha':
                if self.voice.is_listening:
                    self.say('El micrófono ya está escuchando.')
                else:
                    self.say('Activando el micrófono. Puedes escribir mientras escucha; escribe "basta" para detenerlo.')
                    self.voice.start_listening(self.handle)
                return True
            if low=='basta':
                if self.voice.stop_listening(): self.say('Micrófono desactivado.')
                else: self.say('El micrófono no estaba activado por el comando escucha.')
                return True
            if low in {'callate','cállate'}:
                self.voice.set_speech_enabled(False)
                self.say('De acuerdo. Dejo de hablar en voz alta.')
                return True
            if low=='dicta':
                self.voice.set_speech_enabled(True)
                self.say('De acuerdo. Volveré a leer mis respuestas en voz alta.')
                return True
            if low in {'estado auditivo','nivel auditivo','qué escuchas','que escuchas','qué sonidos escuchas','que sonidos escuchas'}:
                if hasattr(self.voice,'auditory_status'):
                    self.say(self.voice.auditory_status())
                else:
                    self.say('Esta entrada de voz no informa el nivel auditivo ambiental.')
                return True
            if low in {'cancelar busqueda','cancelar búsqueda'}:
                self.pending_search=False
                self.say('Búsqueda cancelada.')
                return True
            if low in {'cancelar modelado','cancelar modelo','cancelar modelado 3d'}:
                self.pending_model=False
                self.say('Modelado cancelado.')
                return True
            search_match=re.match(r'^(?:arist\s*[,;:]?\s*)?busca(?:\s+(.+))?$',c,re.I)
            if search_match:
                query=(search_match.group(1) or '').strip()
                query=re.sub(r'^en google\s+','',query,flags=re.I)
                if query:
                    self.pending_search=False; self.pending_model=False
                    self.search_google(query)
                else:
                    self.pending_model=False
                    self.pending_search=True
                    self.say('¿Qué quieres buscar en Google? Escribe o di la consulta; di "cancelar búsqueda" para cancelar.')
                return True
            model_match=re.match(r'^(?:arist\s*[,;:]?\s*)?modela(?:\s+(.+))?$',c,re.I)
            if model_match:
                description=(model_match.group(1) or '').strip()
                self.pending_search=False
                if description:
                    self.pending_model=False
                    self.model_3d(description)
                else:
                    self.pending_model=True
                    self.say('¿Qué modelo 3D quieres crear? Escribe o di la descripción; di "cancelar modelado" para cancelar.')
                return True
            if low in {'ayuda','comandos'}: self.say(self.help()); return True
            m=re.match(r'^(?:recuerda que|recuerda|guarda que)\s+(.+)$',c,re.I)
            if m:
                fact=m.group(1).strip()
                if self.store.save_fact(fact): self.say(f'Lo recordaré en futuras conversaciones: {fact}')
                else: self.say('Ese recuerdo ya estaba guardado.')
                return True
            if self.pending_search:
                self.pending_search=False
                self.search_google(c)
                return True
            if self.pending_model:
                self.pending_model=False
                self.model_3d(c)
                return True
            if low in {'estado equipo','monitorea equipo','estado computadora'}:
                self.say(computer_control.system_snapshot()); return True
            if low in {'clic','haz clic','clic raton','clic ratón'}:
                computer_control.click_pointer(); self.say('Hice clic izquierdo en la posición actual del cursor.'); return True
            m=re.match(r'^(?:mueve cursor|mueve raton|mueve ratón)\s+(\d+)\s+(\d+)$',c,re.I)
            if m:
                x,y=map(int,m.groups()); computer_control.move_pointer(x,y)
                self.say(f'Moví el cursor a x={x}, y={y}.'); return True
            m=re.match(r'^(?:abre archivo|abrir archivo)\s+(.+)$',c,re.I)
            if m:
                path=computer_control.open_file(m.group(1)); self.say(f'Abrí {path}.'); return True
            m=re.match(r'^(?:reproduce|reproducir) (?:multimedia|archivo)\s+(.+)$',c,re.I)
            if m:
                path=computer_control.play_media(m.group(1)); self.say(f'Abrí el reproductor para {path}.'); return True
            if low in {'memoria','ayuda memoria'}:
                self.say(f'Memoria simulada persistente de 1024 posiciones; cada valor admite 0–255. Usa: leer memoria <dirección> o escribe memoria <dirección> <valor>. Los datos e historial se guardan en {config.MEMORY_DIR}.'); return True
            m=re.match(r'^(?:leer|lee) memoria\s+(\d+)$',c,re.I)
            if m:
                address=int(m.group(1)); value=self.memory.leer(address); self.say(f'Memoria[{address}] = {value}'); return True
            m=re.match(r'^(?:escribe|escribir) memoria\s+(\d+)\s+(\d+)$',c,re.I)
            if m:
                address,value=map(int,m.groups()); self.memory.escribir(address,value); self.say(f'Guardé {value} en Memoria[{address}].'); return True
            if low in {'unidades','lista unidades'}:
                devices=file_manager.get_devices()
                self.say('Unidades disponibles: '+(', '.join(devices) if devices else 'no se detectaron unidades.')); return True
            if low in {'lista directorios','directorios'}:
                directories=file_manager.get_directories()
                self.say('Directorios de ARIST (máximo 200; se omiten .venv y modelos):\n'+'\n'.join(f'- {p.relative_to(file_manager.BASE_DIR)}' for p in directories)); return True
            m=re.match(r'^crea directorio\s+(.+)$',c,re.I)
            if m:
                path=file_manager.create_directory(m.group(1)); self.say(f'Directorio creado: {path.relative_to(file_manager.BASE_DIR)}'); return True
            m=re.match(r'^elimina directorio\s+(.+)$',c,re.I)
            if m:
                target=file_manager.get_safe_path(m.group(1))
                if not self.confirm(f'¿Confirmas eliminar el directorio vacío {target.relative_to(file_manager.BASE_DIR)}?'):
                    self.say('Eliminación cancelada.'); return True
                path=file_manager.delete_directory(m.group(1)); self.say(f'Directorio vacío eliminado: {path.relative_to(file_manager.BASE_DIR)}'); return True
            m=re.match(r'^cambia permisos\s+(.+?)\s+(r|w|[0-7]{3,4})$',c,re.I)
            if m:
                path=file_manager.set_permissions(m.group(1),m.group(2)); self.say(f'Permisos actualizados: {path.relative_to(file_manager.BASE_DIR)}'); return True
            if low in {'lista archivos 3d','lista archivos','lista gcode','archivos para imprimir'}: self.list_print_files(); return True
            if low in {'historial','enviados','archivos enviados'}: self.print_history(); return True
            if low in {'estado impresora','estado de impresion','estado de impresión'}: self.status(); return True
            m=re.match(r'^(?:carga|sube|envia) archivo\s+(.+)$',c,re.I)
            if m: self.upload(m.group(1)); return True
            m=re.match(r'^(?:inicia|comienza) impresion\s+(.+)$',c,re.I)
            if m: self.start_print(m.group(1)); return True
            m=re.match(r'^(?:revisa|analiza) archivo\s+(.+)$',c,re.I)
            if m:
                p,src=self.tools.read(m.group(1)); self.say(self.ai.chat(f'Analiza este archivo {p.name}. Señala errores, riesgos y mejoras; no apliques cambios.\n\n{src}')); return True
            m=re.match(r'^comprueba sintaxis\s+(.+)$',c,re.I)
            if m: self.say(self.tools.check_python(m.group(1))); return True
            m=re.match(r'^lee archivo\s+(.+)$',c,re.I)
            if m:
                p,src=self.tools.read_unrestricted(m.group(1)); self.say(f'{p}\n\n{src}'); return True
            m=re.match(r'^lista carpeta\s+(.+)$',c,re.I)
            if m:
                p,items=self.tools.list_directory(m.group(1)); self.say(str(p)+'\n'+'\n'.join(items)); return True
            m=re.match(r'^modifica archivo\s+([^|]+)\|\s*(.+)$',c,re.I)
            if m:
                target=m.group(1).strip(); task=m.group(2).strip()
                p,src=self.tools.read_unrestricted(target,max_chars=None)
                if len(src)>MAX_EDIT_SOURCE_CHARS:
                    raise ValueError(f'El archivo supera el límite de {MAX_EDIT_SOURCE_CHARS} caracteres para una modificación segura.')
                self.pending_task=f'Modifica el archivo {p}: {task}\n\nContenido actual:\n{src}'
                self.pending_self_programming=False
                self.say('Solicitud preparada. Di "implementalo" para generar los cambios, revisar el plan y confirmar antes de guardar.')
                return True
            if low in {'implementalo','implémentalo','implementa'}:
                self.implement_pending(); return True
            m=re.match(r'^autoprograma\s+(.+)$',c,re.I)
            if m:
                self.pending_task=m.group(1).strip()
                self.pending_self_programming=True
                self.say('Solicitud de autoprogramación preparada. Di "implementalo" para generar los cambios, validarlos y pedir confirmación.')
                return True
            if low in {'archivos proyecto','lista proyecto'}: self.say('\n'.join(self.tools.scan()) or 'Workspace vacío.'); return True
            if low == 'revisa proyecto':
                files=self.tools.scan(); chunks=[]
                for rel in files:
                    try:
                        p,src=self.tools.read(rel, max_chars=5000); chunks.append(f'\n### {rel}\n{src}')
                    except Exception: pass
                    if sum(map(len,chunks))>18000: break
                if not chunks: self.say('No hay archivos de texto compatibles en workspace.'); return True
                self.say(self.ai.chat('Analiza la estructura y los archivos de este proyecto. Identifica arquitectura, errores potenciales, dependencias faltantes y mejoras. No propongas cambios destructivos.\n'+''.join(chunks))); return True
            m=re.match(r'^crea archivo\s+([^|]+)\|\s*(.+)$',c,re.I)
            if m:
                target=m.group(1).strip(); task=m.group(2).strip()
                generated=self.ai.chat('Genera el contenido completo del archivo solicitado. Devuelve únicamente el contenido, preferiblemente dentro de un solo bloque de código sin explicación.\nArchivo: '+target+'\nObjetivo: '+task)
                fence=re.search(r'```(?:[a-zA-Z0-9_+.-]+)?\s*\n(.*?)```',generated,re.S)
                content=fence.group(1) if fence else generated
                if self.confirm(f'Voy a crear o reemplazar {target} dentro de workspace. ¿Autorizas guardar el archivo?'):
                    saved=self.tools.write_with_backup(target,content); self.say(f'Archivo guardado: {saved.relative_to(self.tools.root)}. No se ejecutó.');
                else: self.say('No se guardaron cambios.')
                return True
            if low.startswith('programa ') or low.startswith('corrige ') or low.startswith('explica ') or low.startswith('analiza '):
                if low.startswith(('programa ','corrige ')):
                    self.pending_task=c; self.pending_self_programming=False
                audio_context=self.voice.audio_context() if hasattr(self.voice,'audio_context') else ''
                answer=self.ai.chat(f'{c}\n\n{audio_context}' if audio_context else c)
                if low.startswith(('programa ','corrige ')):
                    answer+='\n\nSolicitud preparada. Di "implementalo" para generar y confirmar los cambios.'
                self.say(answer); return True
            audio_context=self.voice.audio_context() if hasattr(self.voice,'audio_context') else ''
            self.say(self.ai.chat(f'{c}\n\n{audio_context}' if audio_context else c)); return True
        except Exception as e: self.say(f'No pude completar la operación: {e}'); return True
    @staticmethod
    def help():
        return f'''COMANDOS ARIST
VOZ:
- escucha activa el micrófono en segundo plano con Vosk local; basta lo detiene.
- callate | cállate silencia las respuestas habladas; dicta las reactiva.
- estado auditivo | nivel auditivo | qué escuchas informa el nivel y, en modo auditivo, los sonidos probables.
- Modos de inicio: --voz, --voz-manual, --activar-voz, --escucha-local, --escucha-auditiva; selecciona el micrófono con --microfono <índice>.
BÚSQUEDA:
- Ejemplo: arist, busca clima en Madrid. También puedes decir arist, busca y enviar la consulta en el siguiente mensaje.
- busca <consulta>: abre solo los resultados de Google en el navegador; ARIST no descarga ni lee el contenido de las páginas.
- cancelar busqueda | cancelar búsqueda cancela una búsqueda pendiente.
MODELADO 3D:
- ARIST, MODELA <descripción>: crea un modelo paramétrico OpenSCAD (.scad); si OpenSCAD está instalado o configurado, también exporta STL.
- También puedes decir solo ARIST, MODELA y enviar la descripción en el siguiente mensaje. En modo palabra clave, di ARIST y después MODELA.
- cancelar modelado cancela una solicitud pendiente. El modelo no se envía ni se imprime automáticamente.
PROGRAMACIÓN:
- programa <tarea> | corrige <problema>: consulta y prepara una solicitud; después implementalo.
- modifica archivo <ruta> | <cambio>: prepara cambios para un archivo existente; después implementalo para revisar el plan y confirmar antes de guardar.
- autoprograma <cambio>: propone cambios al código Python de ARIST; después implementalo para validar y confirmar antes de guardar.
- implementalo | implémentalo | implementa: revisa el plan y aplica los cambios solo después de tu confirmación.
- explica <tema> | analiza <tema>; revisa archivo <ruta> | analiza archivo <ruta>; revisa proyecto.
- crea archivo <ruta> | <descripción>; comprueba sintaxis <archivo.py>; archivos proyecto | lista proyecto.
ARCHIVOS:
- lee archivo <ruta>; lista carpeta <ruta>; abre archivo | abrir archivo <ruta>.
- reproduce multimedia | reproducir multimedia | reproduce archivo | reproducir archivo <ruta>.
- unidades | lista unidades; lista directorios | directorios; crea directorio <ruta>.
- elimina directorio <ruta>; cambia permisos <ruta> <r|w|modo numérico>.
CONTROL LOCAL:
- mueve cursor | mueve raton | mueve ratón <x> <y>; clic | haz clic | clic raton | clic ratón.
- estado equipo | monitorea equipo | estado computadora.
MEMORIA SIMULADA:
- memoria | ayuda memoria; leer memoria | lee memoria <dirección>; escribe memoria | escribir memoria <dirección> <valor>.
- Direcciones: 0–1023; valores: 0–255. Datos e historial en {config.MEMORY_DIR}.
IMPRESIÓN:
- lista archivos 3d | lista archivos | lista gcode | archivos para imprimir.
- carga archivo | sube archivo | envia archivo <nombre.gcode>; inicia impresion | comienza impresion <nombre.gcode>.
- estado impresora | estado de impresion | estado de impresión; historial | enviados | archivos enviados.
GENERAL: recuerda que <dato>; abre aplicacion <nombre>; busca en internet <consulta>; ayuda | comandos; salir | terminar | cerrar arist.
La implementación solicita confirmación y crea copias de seguridad. La autoprogramación solo modifica Python dentro del proyecto y valida sintaxis y pruebas en una copia temporal antes de guardar.
Las conversaciones, recuerdos y el contexto del modelo se conservan en {config.MEMORY_DIR}.'''
