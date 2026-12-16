"""Pretrained YOLO object detection wrapper for road surveillance frames."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

logger = logging.getLogger(__name__)

# Standard COCO class IDs relevant to road surveillance
SUPPORTED_CLASSES: Dict[int, str] = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

VEHICLE_CLASSES = {"bicycle", "car", "motorcycle", "bus", "truck"}
PERSON_CLASSES = {"person"}


class DetectorError(Exception):
    """Base exception for YOLO detector errors."""


class DetectorLoadError(DetectorError):
    """Raised when YOLO weights fail to load."""


class DetectorInferenceError(DetectorError):
    """Raised when YOLO inference fails on a frame."""


@dataclass
class DetectionItem:
    """Structured representation of a single detected object in a frame."""

    class_id: int
    class_name: str
    confidence: float
    bbox: List[float]
    center: List[float]
    area: float
    track_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert detection item to JSON-serializable dictionary."""
        return asdict(self)


class YOLODetector:
    """CPU-capable Ultralytics YOLO detector loaded once per processor lifecycle."""

    def __init__(
        self,
        model_path: str | Path = "yolov8n.pt",
        confidence_threshold: float = 0.35,
        device: str = "cpu",
        allowed_classes: Optional[Dict[int, str]] = None,
        use_tracker: bool = True,
        tracker_config: str = "bytetrack.yaml",
    ) -> None:
        if not 0.0 < confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be within (0.0, 1.0].")

        self.model_path = str(model_path)
        self.confidence_threshold = float(confidence_threshold)
        self.device = device
        self.allowed_classes = dict(allowed_classes or SUPPORTED_CLASSES)
        self.use_tracker = use_tracker
        self.tracker_config = tracker_config
        self._model: Any = None
        self._tracker_disabled_due_to_error = False

    @property
    def is_loaded(self) -> bool:
        """Return whether the YOLO model weights are loaded in memory."""
        return self._model is not None

    def load_model(self) -> Any:
        """Load pretrained YOLO weights once, validating explicit local file paths."""
        if self._model is not None:
            return self._model

        candidate_path = Path(self.model_path)
        # If caller supplied an explicit directory or absolute path, verify it exists.
        if (candidate_path.parent != Path(".") or candidate_path.is_absolute()) and not candidate_path.exists():
            raise DetectorLoadError(
                f"YOLO model weights file not found at: {candidate_path}"
            )

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectorLoadError(
                "Ultralytics package is not installed in the active environment."
            ) from exc

        try:
            model = YOLO(self.model_path)
            self._model = model
            logger.info("Loaded YOLO model weights from %s on device=%s", self.model_path, self.device)
            return self._model
        except FileNotFoundError as exc:
            raise DetectorLoadError(
                f"YOLO model weights not found: {self.model_path}"
            ) from exc
        except Exception as exc:
            raise DetectorLoadError(
                f"Failed to load YOLO model '{self.model_path}': {exc}"
            ) from exc

    def reset_tracker(self) -> None:
        """Reset Ultralytics internal tracker state between independent videos."""
        self._tracker_disabled_due_to_error = False
        if self._model is not None and getattr(self._model, "predictor", None) is not None:
            predictor = self._model.predictor
            if hasattr(predictor, "trackers"):
                predictor.trackers = []

    def detect_frame(
        self,
        frame: np.ndarray,
        track: bool = True,
    ) -> List[DetectionItem]:
        """Run object detection (and optional tracking) on a single BGR frame."""
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            raise DetectorInferenceError("Input frame is empty or invalid.")

        model = self.load_model()
        class_ids: Sequence[int] = list(self.allowed_classes.keys())
        should_track = track and self.use_tracker and not self._tracker_disabled_due_to_error

        try:
            if should_track:
                try:
                    results = model.track(
                        source=frame,
                        persist=True,
                        conf=self.confidence_threshold,
                        classes=list(class_ids),
                        device=self.device,
                        tracker=self.tracker_config,
                        verbose=False,
                    )
                except Exception as track_exc:
                    logger.warning(
                        "YOLO tracking failed (%s); falling back to per-frame detection.",
                        track_exc,
                    )
                    self._tracker_disabled_due_to_error = True
                    results = model.predict(
                        source=frame,
                        conf=self.confidence_threshold,
                        classes=list(class_ids),
                        device=self.device,
                        verbose=False,
                    )
            else:
                results = model.predict(
                    source=frame,
                    conf=self.confidence_threshold,
                    classes=list(class_ids),
                    device=self.device,
                    verbose=False,
                )
        except Exception as exc:
            raise DetectorInferenceError(f"YOLO inference failed: {exc}") from exc

        return self._parse_results(results)

    def _parse_results(self, results: Any) -> List[DetectionItem]:
        """Convert Ultralytics Results objects into structured DetectionItem instances."""
        detections: List[DetectionItem] = []
        if not results:
            return detections

        first_result = results[0]
        boxes = getattr(first_result, "boxes", None)
        if boxes is None or getattr(boxes, "xyxy", None) is None or len(boxes.xyxy) == 0:
            return detections

        xyxy_list = boxes.xyxy.cpu().tolist() if hasattr(boxes.xyxy, "cpu") else boxes.xyxy.tolist()
        conf_list = boxes.conf.cpu().tolist() if hasattr(boxes.conf, "cpu") else boxes.conf.tolist()
        cls_list = boxes.cls.cpu().tolist() if hasattr(boxes.cls, "cpu") else boxes.cls.tolist()

        raw_ids = getattr(boxes, "id", None)
        if raw_ids is not None:
            id_list = raw_ids.cpu().tolist() if hasattr(raw_ids, "cpu") else raw_ids.tolist()
        else:
            id_list = [None] * len(xyxy_list)

        model_names = getattr(first_result, "names", None) or {}

        for coords, conf, cls_val, track_val in zip(xyxy_list, conf_list, cls_list, id_list):
            class_id = int(cls_val)
            if class_id not in self.allowed_classes:
                continue

            x1, y1, x2, y2 = [round(float(v), 2) for v in coords]
            width = max(0.0, x2 - x1)
            height = max(0.0, y2 - y1)
            cx = round(x1 + width / 2.0, 2)
            cy = round(y1 + height / 2.0, 2)
            area = round(width * height, 2)

            class_name = self.allowed_classes.get(
                class_id,
                str(model_names.get(class_id, f"class_{class_id}")),
            )
            track_id = int(track_val) if track_val is not None else None

            detections.append(
                DetectionItem(
                    track_id=track_id,
                    class_id=class_id,
                    class_name=class_name,
                    confidence=round(float(conf), 4),
                    bbox=[x1, y1, x2, y2],
                    center=[cx, cy],
                    area=area,
                )
            )

        return detections
