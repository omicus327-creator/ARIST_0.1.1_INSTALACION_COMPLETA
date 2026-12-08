from __future__ import annotations

import json
from pathlib import Path

MODEL_FILENAME = 'model_int8.onnx'
SAMPLE_RATE = 16000
WINDOW_SAMPLES = 163840
MAX_FRAMES = 1024
MEL_BINS = 128

_SPANISH_LABELS = {
    'Applause': 'aplausos',
    'Bark': 'ladrido',
    'Bird': 'ave',
    'Bird vocalization, bird call, bird song': 'canto de ave',
    'Car': 'automóvil',
    'Cat': 'gato',
    'Cough': 'tos',
    'Crying, sobbing': 'llanto',
    'Dog': 'perro',
    'Door': 'puerta',
    'Doorbell': 'timbre',
    'Footsteps': 'pasos',
    'Gunshot, gunfire': 'disparo',
    'Laughter': 'risa',
    'Meow': 'maullido',
    'Music': 'música',
    'Rain': 'lluvia',
    'Siren': 'sirena',
    'Speech': 'habla',
    'Thunder': 'trueno',
    'Walk, footsteps': 'pasos',
    'Wind': 'viento',
}


def _mel_filter_bank():
    import numpy as np

    def hz_to_mel(frequency):
        return 1127.0 * np.log(1.0 + frequency / 700.0)

    mel_points = np.linspace(hz_to_mel(20.0), hz_to_mel(SAMPLE_RATE / 2), MEL_BINS + 2)
    filter_points = mel_points
    fft_bin_width = SAMPLE_RATE / 512
    fft_points = hz_to_mel(fft_bin_width * np.arange(257))
    slopes = filter_points[None, :] - fft_points[:, None]
    mel_differences = np.diff(filter_points)
    down_slopes = -slopes[:, :-2] / mel_differences[:-1]
    up_slopes = slopes[:, 2:] / mel_differences[1:]
    return np.maximum(0.0, np.minimum(down_slopes, up_slopes)).astype(np.float32)


def extract_ast_features(pcm_data: bytes):
    import numpy as np

    waveform = np.frombuffer(pcm_data, dtype='<i2').astype(np.float32)
    if waveform.size == 0:
        raise ValueError('No hay audio para clasificar.')
    if waveform.size < WINDOW_SAMPLES:
        waveform = np.pad(waveform, (0, WINDOW_SAMPLES - waveform.size))
    else:
        waveform = waveform[:WINDOW_SAMPLES]

    frames = np.lib.stride_tricks.sliding_window_view(waveform, 400)[::160].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 0.03
    frames *= np.hanning(400).astype(np.float32)

    spectrum = np.fft.rfft(frames, n=512, axis=1)
    power = np.abs(spectrum) ** 2
    mel = np.maximum(1.192092955078125e-07, power @ _mel_filter_bank())
    features = np.log(mel).astype(np.float32)
    padded = np.zeros((MAX_FRAMES, MEL_BINS), dtype=np.float32)
    frame_count = min(MAX_FRAMES, features.shape[0])
    padded[:frame_count] = features[:frame_count]
    padded = (padded - (-4.2677393)) / (4.5689974 * 2)
    return padded[np.newaxis, :, :].astype(np.float32)


class AudioEventClassifier:
    def __init__(self, model_dir: str | Path):
        model_dir = Path(model_dir)
        model_path = model_dir / MODEL_FILENAME
        config_path = model_dir / 'config.json'
        if not model_path.is_file() or not config_path.is_file():
            raise FileNotFoundError(
                f'No encontré el modelo acústico en {model_dir}. '
                'Ejecuta DESCARGAR_MODELO_AUDITIVO.ps1 para instalarlo.'
            )

        import onnxruntime

        with config_path.open(encoding='utf-8') as config_file:
            model_config = json.load(config_file)
        self.labels = model_config.get('id2label', {})
        if not self.labels:
            raise ValueError(f'El archivo {config_path} no contiene las etiquetas id2label.')

        self.session = onnxruntime.InferenceSession(
            str(model_path),
            providers=['CPUExecutionProvider'],
        )
        inputs = self.session.get_inputs()
        if not inputs:
            raise ValueError('El modelo acústico no declara una entrada ONNX.')
        self.input_name = inputs[0].name

    def classify_pcm(self, pcm_data: bytes) -> list[tuple[str, float]]:
        import numpy as np

        features = extract_ast_features(pcm_data)
        outputs = self.session.run(None, {self.input_name: features})
        if not outputs:
            raise RuntimeError('El modelo acústico no devolvió resultados.')
        logits = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        if logits.size != len(self.labels):
            raise RuntimeError(
                f'El modelo devolvió {logits.size} clases, pero hay {len(self.labels)} etiquetas.'
            )
        probabilities = np.exp(logits - np.max(logits))
        probabilities /= probabilities.sum()
        top_indices = np.argsort(probabilities)[-5:][::-1]
        events = []
        for index in top_indices:
            confidence = float(probabilities[index])
            if confidence < 0.12:
                continue
            label = self.labels.get(str(int(index)), f'clase {index}')
            events.append((_SPANISH_LABELS.get(label, label), confidence))
        return events
