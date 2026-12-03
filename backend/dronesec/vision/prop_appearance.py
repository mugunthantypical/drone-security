"""Score one fixed-camera scene with the pinned local appearance model."""
from pathlib import Path


class PropAppearance:
    """Returns the highest Gun-class score anywhere in a BGR frame."""

    def __init__(self, model_path: str | Path, cpu_threads: int = 4) -> None:
        self.model_path = Path(model_path)
        self.cpu_threads = cpu_threads
        self._session = None
        self._net = None

    def _load(self) -> None:
        if not self.model_path.is_file():
            raise FileNotFoundError("Install the model with python scripts/setup_prop_appearance.py")
        try:
            import onnxruntime as ort
        except ImportError:
            import cv2
            self._net = cv2.dnn.readNetFromONNX(str(self.model_path))
            return
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.cpu_threads
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self._session = ort.InferenceSession(str(self.model_path), sess_options=options,
                                             providers=["CPUExecutionProvider"])

    def score(self, frame) -> float:
        import cv2
        import numpy as np

        if self._net is None and self._session is None:
            self._load()

        # This export expects a fixed 640-square RGB input with YOLO letterboxing.
        height, width = frame.shape[:2]
        scale = 640 / max(height, width)
        resized = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
        image = np.full((640, 640, 3), 114, dtype=np.uint8)
        h, w = resized.shape[:2]
        top, left = (640 - h) // 2, (640 - w) // 2
        image[top:top + h, left:left + w] = resized

        tensor = cv2.dnn.blobFromImage(image, 1 / 255.0, swapRB=True)
        if self._session is not None:
            output = self._session.run(None, {self._session.get_inputs()[0].name: tensor})[0]
        else:
            self._net.setInput(tensor)
            output = self._net.forward()
        # Four box coordinates followed by Gun, explosion, grenade, knife.
        if output.shape != (1, 8, 8400):
            raise ValueError("Unexpected appearance model output. Reinstall the pinned model.")
        score = float(output[0, 4].max())
        if not 0 <= score <= 1:
            raise ValueError("Invalid appearance model score")
        return score
