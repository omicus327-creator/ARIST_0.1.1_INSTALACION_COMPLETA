import json
import os
import threading
from pathlib import Path

from arist_core.assistant import ARIST
from arist_core.ai import SYSTEM_PROMPT
from arist_core import computer_control, config, modeling
from arist_core.coding import ProjectTools
from arist_core.voice import Voice


class FakeStore:
    def log(self, *_):
        pass


class FakeVoice:
    def __init__(self):
        self.speech_enabled = True
        self.is_listening = False
        self.callback = None
        self.messages = []
        self.context = ''

    def say(self, text):
        self.messages.append(text)

    def set_speech_enabled(self, enabled):
        self.speech_enabled = enabled

    def start_listening(self, callback):
        self.is_listening = True
        self.callback = callback
        return True

    def stop_listening(self):
        was_listening = self.is_listening
        self.is_listening = False
        return was_listening

    def audio_context(self):
        return self.context


class FakeAI:
    def __init__(self):
        self.prompts = []
        self.response = '{"summary":"test","operations":[{"path":"autoprogram_test.py","content":"print(1)"}]}'

    def chat(self, prompt):
        self.prompts.append(prompt)
        return self.response


def make_app(tmp_path):
    app = ARIST.__new__(ARIST)
    app.voice = FakeVoice()
    app.store = FakeStore()
    app.ai = FakeAI()
    app.tools = ProjectTools(tmp_path)
    app.pending_task = None
    app.pending_self_programming = False
    app.pending_search = False
    app.pending_model = False
    app._command_lock = threading.RLock()
    return app


def test_voice_commands_control_background_listening(tmp_path):
    app = make_app(tmp_path)

    assert app.handle('escucha') is True
    assert app.voice.is_listening
    app.voice.callback('prueba de voz')
    assert app.ai.prompts == ['prueba de voz']

    assert app.handle('basta') is True
    assert not app.voice.is_listening

    app.handle('callate')
    assert app.voice.speech_enabled is False
    app.handle('dicta')
    assert app.voice.speech_enabled is True

    app.handle('estado auditivo')
    assert app.voice.messages[-1] == 'Esta entrada de voz no informa el nivel auditivo ambiental.'


def test_recent_sound_estimates_are_included_in_ai_context(tmp_path):
    app = make_app(tmp_path)
    app.voice.context = 'Contexto acústico local estimado: perro (82%).'

    app.handle('¿qué está pasando?')

    assert app.ai.prompts == [
        '¿qué está pasando?\n\nContexto acústico local estimado: perro (82%).'
    ]


def test_offline_voice_updates_auditory_level():
    voice = Voice()
    zeroes = b'\x00\x00' * 4000
    loud = (b'\xff\x7f' * 4000)
    voice._update_volume(zeroes)
    assert voice.latest_volume_level == 'silencio'
    voice._update_volume(loud)
    assert voice.latest_volume_level in {'alto', 'moderado'}


def test_implementalo_requires_confirmation_before_saving(tmp_path):
    app = make_app(tmp_path)
    target_name = f'autoprogram_test_{tmp_path.name}.py'
    target = config.ROOT / target_name
    app.ai.response = (
        '{"summary":"test","operations":[{"path":"'
        + target_name
        + '","content":"print(1)"}]}'
    )
    app.confirm = lambda prompt: False

    app.handle('autoprograma agrega una función de prueba')
    assert app.pending_self_programming is True
    app.handle('implementalo')

    assert not target.exists()
    assert app.pending_task == 'agrega una función de prueba'
    assert app.voice.messages[-1] == 'Implementación cancelada.'


def test_modifica_archivo_includes_complete_existing_source(tmp_path):
    app = make_app(tmp_path)
    target = tmp_path / 'source.py'
    source = 'x' * 35000 + '\nEND OF FILE\n'
    target.write_text(source, encoding='utf-8')

    app.handle(f'modifica archivo "{target}" | agrega una función')

    assert app.pending_task.endswith(source)


def test_modifica_archivo_does_not_prepare_missing_target(tmp_path):
    app = make_app(tmp_path)
    target = tmp_path / 'missing.py'

    app.handle(f'modifica archivo "{target}" | agrega una función')

    assert app.pending_task is None
    assert 'Archivo inexistente' in app.voice.messages[-1]


def test_self_programming_rejects_paths_outside_project(tmp_path):
    outside_file = tmp_path / 'outside.py'

    try:
        ARIST.resolve_self_path(str(outside_file))
    except ValueError as exc:
        assert 'dentro del proyecto ARIST' in str(exc)
    else:
        raise AssertionError('Se aceptó una ruta externa para autoprogramación.')


def test_help_lists_reintroduced_commands():
    help_text = ARIST.help()

    commands = (
        'escucha', 'basta', 'callate', 'cállate', 'dicta', '--voz', '--voz-manual',
        '--escucha-local', '--escucha-auditiva', 'estado auditivo', 'qué escuchas',
        'arist, busca', 'busca <consulta>', 'cancelar busqueda', 'cancelar búsqueda',
        '--activar-voz', '--microfono', 'programa', 'corrige', 'modifica archivo',
        'autoprograma', 'implementalo', 'implémentalo', 'implementa', 'explica',
        'analiza', 'revisa archivo', 'revisa proyecto', 'crea archivo',
        'comprueba sintaxis', 'archivos proyecto', 'lista proyecto', 'lee archivo',
        'lista carpeta', 'abre archivo', 'abrir archivo', 'reproduce multimedia',
        'reproducir multimedia', 'reproduce archivo', 'reproducir archivo',
        'unidades', 'lista unidades', 'lista directorios', 'directorios',
        'crea directorio', 'elimina directorio', 'cambia permisos', 'mueve cursor',
        'mueve raton', 'mueve ratón', 'clic', 'haz clic', 'clic raton', 'clic ratón',
        'estado equipo', 'monitorea equipo', 'estado computadora', 'memoria',
        'ayuda memoria', 'leer memoria', 'lee memoria', 'escribe memoria',
        'escribir memoria', 'lista archivos 3d', 'lista archivos', 'lista gcode',
        'archivos para imprimir', 'historial', 'enviados', 'archivos enviados',
        'estado impresora', 'estado de impresion', 'estado de impresión',
        'carga archivo', 'sube archivo', 'envia archivo', 'inicia impresion',
        'comienza impresion', 'ARIST, MODELA', 'cancelar modelado',
        'ayuda', 'comandos', 'salir', 'terminar', 'cerrar arist',
    )
    for command in commands:
        assert command in help_text
    assert 'arist, busca clima en Madrid' in help_text
    assert 'no descarga ni lee el contenido de las páginas' in help_text
    assert 'confirmar antes de guardar' in help_text
    assert 'OpenSCAD' in help_text


def test_modela_command_generates_scad_from_followup_description(monkeypatch, tmp_path):
    app = make_app(tmp_path)
    output_dir = tmp_path / 'print_files'
    monkeypatch.setattr(config, 'PRINT_FILES_DIR', output_dir)
    monkeypatch.setattr(modeling, 'find_openscad', lambda: None)
    app.ai.response = json.dumps({
        'name': 'Base de prueba',
        'geometry': {
            'type': 'difference',
            'children': [
                {'type': 'cube', 'size': [40, 30, 5], 'center': True},
                {
                    'type': 'cylinder', 'height': 7, 'radius': 2,
                    'center': True, 'translate': [0, 0, 0],
                },
            ],
        },
    })
    app.confirm = lambda prompt: True

    app.handle('ARIST, MODELA')
    assert app.pending_model is True
    app.handle('una base rectangular con un agujero central')

    saved = output_dir / 'base_de_prueba.scad'
    assert saved.is_file()
    assert 'difference()' in saved.read_text(encoding='utf-8')
    assert 'cylinder(h=7,r=2,center=true);' in saved.read_text(encoding='utf-8')
    assert app.pending_model is False
    assert 'No se exportó STL' in app.voice.messages[-1]
    assert 'una base rectangular con un agujero central' in app.ai.prompts[-1]


def test_modeling_rejects_unapproved_geometry_fields():
    response = json.dumps({
        'name': 'unsafe',
        'geometry': {'type': 'cube', 'size': [10, 10, 10], 'include': 'other.scad'},
    })

    try:
        modeling.parse_model_spec(response)
    except ValueError as exc:
        assert 'campos no permitidos' in str(exc)
    else:
        raise AssertionError('Se aceptó un campo de geometría no permitido.')


def test_modela_is_accepted_after_voice_wake_word():
    app = make_app(Path('.'))

    app.handle('MODELA')

    assert app.pending_model is True
    assert '¿Qué modelo 3D quieres crear?' in app.voice.messages[-1]


def test_modeling_cancels_pending_request():
    app = make_app(Path('.'))
    app.pending_model = True

    app.handle('cancelar modelado')

    assert app.pending_model is False
    assert app.voice.messages[-1] == 'Modelado cancelado.'


def test_ai_prompt_treats_voice_input_as_transcribed_text():
    assert 'ya llegan convertidas a texto' in SYSTEM_PROMPT
    assert 'no digas que no puedes escuchar, grabar o procesar audio' in SYSTEM_PROMPT


def test_bundled_vosk_model_is_used_when_no_path_is_configured():
    if os.getenv('ARIST_VOSK_MODEL_PATH', '').strip():
        return
    expected = config.ROOT / 'models' / 'vosk-model-small-es-0.42'
    if expected.is_dir():
        assert Path(config.VOSK_MODEL_PATH).resolve() == expected.resolve()
    else:
        assert config.VOSK_MODEL_PATH == ''


def test_google_search_opens_encoded_query_without_fetching_page(monkeypatch):
    opened = []
    monkeypatch.setattr(
        computer_control.webbrowser,
        'open',
        lambda url, new: opened.append((url, new)) or True,
    )

    url = computer_control.search_google('clima en Ciudad de México')

    assert opened == [(url, 2)]
    assert url.startswith('https://www.google.com/search?')
    assert 'clima+en+Ciudad+de+M%C3%A9xico' in url


def test_arist_search_command_sends_query_to_google_not_ai(monkeypatch, tmp_path):
    app = make_app(tmp_path)
    queries = []
    monkeypatch.setattr(computer_control, 'search_google', lambda query: queries.append(query))

    app.handle('ARIST, busca en Google clima en Madrid')

    assert queries == ['clima en Madrid']
    assert app.ai.prompts == []
    assert 'No abrí ni leí las páginas.' in app.voice.messages[-1]


def test_busca_without_wake_word_also_opens_google(monkeypatch, tmp_path):
    app = make_app(tmp_path)
    queries = []
    monkeypatch.setattr(computer_control, 'search_google', lambda query: queries.append(query))

    app.handle('busca en Google exámenes de admisión')

    assert queries == ['exámenes de admisión']
    assert app.ai.prompts == []


def test_arist_search_can_take_query_in_following_message(monkeypatch, tmp_path):
    app = make_app(tmp_path)
    queries = []
    monkeypatch.setattr(computer_control, 'search_google', lambda query: queries.append(query))

    app.handle('arist, busca')
    assert app.pending_search is True
    app.handle('restaurantes cercanos')

    assert queries == ['restaurantes cercanos']
    assert app.pending_search is False
    assert app.ai.prompts == []


def test_voice_speech_toggle_disables_tts():
    class FakeTTS:
        def __init__(self):
            self.spoken = []

        def say(self, text):
            self.spoken.append(text)

        def runAndWait(self):
            pass

    voice = Voice.__new__(Voice)
    voice.tts = FakeTTS()
    voice.speech_enabled = True

    voice.say('audible')
    voice.set_speech_enabled(False)
    voice.say('solo texto')

    assert voice.tts.spoken == ['audible']


def test_voice_background_listener_can_start_and_stop():
    stopped = []
    heard = []

    class FakeRecognizer:
        def listen_in_background(self, microphone, callback, phrase_time_limit):
            self.callback = callback
            self.microphone = microphone
            self.phrase_time_limit = phrase_time_limit
            return lambda wait_for_stop: stopped.append(wait_for_stop)

        def recognize_google(self, audio, language):
            return audio

    class FakeSpeechRecognition:
        class Microphone:
            def __init__(self, device_index):
                self.device_index = device_index

    voice = Voice.__new__(Voice)
    voice.microphone = 2
    voice.sr = FakeSpeechRecognition
    voice.rec = FakeRecognizer()
    voice._background_stop = None

    assert voice.start_listening(heard.append) is True
    assert voice.is_listening
    assert voice.start_listening(heard.append) is False
    voice.rec.callback(voice.rec, 'transcribed words')
    assert heard == ['transcribed words']
    assert voice.stop_listening() is True
    assert stopped == [False]
    assert not voice.is_listening
    assert voice.stop_listening() is False
