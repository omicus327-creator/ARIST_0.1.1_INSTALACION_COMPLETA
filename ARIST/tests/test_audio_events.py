import numpy as np

from arist_core.audio_events import AudioEventClassifier, WINDOW_SAMPLES, extract_ast_features


def test_ast_features_are_finite_and_have_model_input_shape():
    features = extract_ast_features(bytes(WINDOW_SAMPLES * 2))

    assert features.shape == (1, 1024, 128)
    assert np.isfinite(features).all()


def test_audio_classifier_returns_confident_labels_in_descending_order():
    class FakeSession:
        def run(self, outputs, inputs):
            assert outputs is None
            assert inputs['input_values'].shape == (1, 1024, 128)
            return [np.array([[0.0, 2.0, 1.0]], dtype=np.float32)]

    classifier = AudioEventClassifier.__new__(AudioEventClassifier)
    classifier.labels = {'0': 'Music', '1': 'Bark', '2': 'Rain'}
    classifier.session = FakeSession()
    classifier.input_name = 'input_values'

    events = classifier.classify_pcm(bytes(WINDOW_SAMPLES * 2))

    assert events[0][0] == 'ladrido'
    assert events[0][1] > events[1][1]


def test_audio_classifier_reports_missing_download_before_runtime_dependency(tmp_path):
    try:
        AudioEventClassifier(tmp_path)
    except FileNotFoundError as exc:
        assert 'DESCARGAR_MODELO_AUDITIVO.ps1' in str(exc)
    else:
        raise AssertionError('Se aceptó una carpeta sin modelo acústico.')
