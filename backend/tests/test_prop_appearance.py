from pathlib import Path
import sys

import pytest

from dronesec.vision.prop_appearance import PropAppearance


def test_appearance_reads_only_gun_scores_from_letterboxed_rgb(make_rt, monkeypatch, tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    model_path = tmp_path / "appearance.onnx"
    model_path.touch()
    output = np.zeros((1, 8, 8400), dtype=np.float32)
    output[0, 4, 200] = 0.63  # Gun
    output[0, 7, 100] = 0.99  # Knife
    inputs = []

    class Network:
        def setInput(self, tensor):
            inputs.append(tensor)

        def forward(self):
            return output

    def read_model(path):
        assert Path(path) == model_path
        return Network()

    monkeypatch.setattr(cv2.dnn, "readNetFromONNX", read_model)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    scorer = PropAppearance(model_path)
    frame = np.full((100, 200, 3), (10, 30, 80), np.uint8)
    assert scorer.score(frame) > make_rt().settings["camera_appearance"]["confidence"]
    assert scorer.score(frame) == pytest.approx(0.63)
    assert inputs[0].shape == (1, 3, 640, 640)
    assert inputs[0][0, :, 0, 0] == pytest.approx(np.full(3, 114 / 255))
    assert inputs[0][0, :, 320, 320] == pytest.approx(np.array([80, 30, 10]) / 255)
    output[0, 4, 0] = np.nan
    with pytest.raises(ValueError, match="Invalid appearance model score"):
        scorer.score(frame)


def test_missing_local_weights_report_setup_command(tmp_path):
    pytest.importorskip("cv2")
    with pytest.raises(FileNotFoundError, match="setup_prop_appearance"):
        PropAppearance(tmp_path / "missing.onnx").score(None)
