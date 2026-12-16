"""OpenCV video ingestion, sampling, annotation, and JSON result serialization."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

from ai.accident_analysis import AccidentAnalyzer, AccidentCandidate, FrameObservation
from ai.detection import DetectionItem, YOLODetector

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, int, int], None]


class VideoProcessingError(Exception):
    """Raised when a video file cannot be opened, decoded, or processed."""


@dataclass
class VideoMetadata:
    """Extracted video stream properties."""

    width: int
    height: int
    fps: float
    frame_count: int
    duration_seconds: float
    file_size_bytes: int
    codec: str

    def to_dict(self) -> Dict[str, Any]:
        """Convert metadata to dictionary."""
        return asdict(self)


@dataclass
class VideoAnalysisOutput:
    """Complete structured output from processing a CCTV video."""

    video_path: str
    annotated_video_path: Optional[str]
    results_json_path: Optional[str]
    metadata: VideoMetadata
    sampled_frame_count: int
    total_detections: int
    frame_observations: List[FrameObservation]
    accident_candidates: List[AccidentCandidate]

    def to_dict(self) -> Dict[str, Any]:
        """Convert analysis output into JSON-serializable dictionary."""
        return {
            "video_path": self.video_path,
            "annotated_video_path": self.annotated_video_path,
            "results_json_path": self.results_json_path,
            "video_metadata": self.metadata.to_dict(),
            "sampled_frame_count": self.sampled_frame_count,
            "total_detections": self.total_detections,
            "frames": [
                {
                    "frame_index": obs.frame_index,
                    "timestamp_sec": round(obs.timestamp_sec, 3),
                    "detections": [det.to_dict() for det in obs.detections],
                }
                for obs in self.frame_observations
            ],
            "accident_candidates": [cand.to_dict() for cand in self.accident_candidates],
        }


def extract_video_metadata(video_path: str | Path) -> VideoMetadata:
    """Inspect a video file with OpenCV and validate it contains decodable frames."""
    path = Path(video_path)
    if not path.exists() or not path.is_file():
        raise VideoProcessingError(f"Video file does not exist: {path}")

    file_size = path.stat().st_size
    if file_size <= 0:
        raise VideoProcessingError(f"Video file is empty (0 bytes): {path.name}")

    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise VideoProcessingError(f"Unable to open video file with OpenCV: {path.name}")

    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fourcc_int = int(capture.get(cv2.CAP_PROP_FOURCC) or 0)
        codec = "".join(chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)).strip("\x00 ") or "unknown"

        # Verify at least one frame actually decodes (catches truncated/corrupted streams)
        ok, first_frame = capture.read()
        if not ok or first_frame is None or first_frame.size == 0:
            raise VideoProcessingError(f"Video contains no decodable frames (corrupted or empty): {path.name}")

        if width <= 0 or height <= 0:
            height, width = first_frame.shape[:2]

        # Some containers report frame_count <= 0; count frames sequentially if needed
        if frame_count <= 0:
            counted = 1
            while True:
                has_next, _ = capture.read()
                if not has_next:
                    break
                counted += 1
            frame_count = counted

        if fps <= 0.0 or fps > 240.0:
            fps = 25.0

        duration_seconds = round(frame_count / fps, 3)
        return VideoMetadata(
            width=width,
            height=height,
            fps=round(fps, 3),
            frame_count=frame_count,
            duration_seconds=duration_seconds,
            file_size_bytes=file_size,
            codec=codec,
        )
    finally:
        capture.release()


class VideoProcessor:
    """Processes road CCTV videos through YOLO detection, tracking, annotation, and analysis."""

    def __init__(
        self,
        detector: Optional[YOLODetector] = None,
        analyzer: Optional[AccidentAnalyzer] = None,
        sample_interval_seconds: float = 0.25,
    ) -> None:
        if sample_interval_seconds <= 0:
            raise ValueError("sample_interval_seconds must be greater than 0.")
        self.detector = detector or YOLODetector()
        self.analyzer = analyzer or AccidentAnalyzer()
        self.sample_interval_seconds = float(sample_interval_seconds)

    def process_video(
        self,
        video_path: str | Path,
        annotated_output_path: Optional[str | Path] = None,
        results_json_path: Optional[str | Path] = None,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> VideoAnalysisOutput:
        """Process a video, optionally write annotated MP4 + JSON results, and return analysis."""
        source_path = Path(video_path)
        metadata = extract_video_metadata(source_path)

        # Load model once before iterating frames and reset tracker state for this video
        self.detector.load_model()
        self.detector.reset_tracker()

        stride = max(1, int(round(metadata.fps * self.sample_interval_seconds)))

        capture = cv2.VideoCapture(str(source_path))
        if not capture.isOpened():
            raise VideoProcessingError(f"Failed to reopen video for processing: {source_path.name}")

        writer: Optional[cv2.VideoWriter] = None
        annotated_path_str: Optional[str] = None
        if annotated_output_path is not None:
            out_path = Path(annotated_output_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(
                str(out_path),
                fourcc,
                metadata.fps,
                (metadata.width, metadata.height),
            )
            if not writer.isOpened():
                capture.release()
                raise VideoProcessingError(f"Could not initialize VideoWriter for {out_path}")
            annotated_path_str = str(out_path)

        observations: List[FrameObservation] = []
        last_detections: List[DetectionItem] = []
        frame_index = 0
        total_detections = 0

        try:
            while True:
                ok, frame = capture.read()
                if not ok or frame is None:
                    break

                timestamp_sec = frame_index / metadata.fps
                if frame_index % stride == 0:
                    detections = self.detector.detect_frame(frame, track=True)
                    last_detections = detections
                    total_detections += len(detections)
                    observations.append(
                        FrameObservation(
                            frame_index=frame_index,
                            timestamp_sec=timestamp_sec,
                            detections=detections,
                        )
                    )

                if writer is not None:
                    annotated_frame = self._annotate_frame(
                        frame=frame,
                        detections=last_detections,
                        timestamp_sec=timestamp_sec,
                        frame_index=frame_index,
                    )
                    writer.write(annotated_frame)

                frame_index += 1
                if progress_callback is not None and (frame_index % max(1, stride) == 0 or frame_index == metadata.frame_count):
                    pct = min(95.0, round((frame_index / max(1, metadata.frame_count)) * 90.0, 2))
                    progress_callback(pct, frame_index, metadata.frame_count)
        finally:
            capture.release()
            if writer is not None:
                writer.release()

        if frame_index == 0:
            raise VideoProcessingError(f"Zero frames were decoded during processing of {source_path.name}")

        candidates = self.analyzer.analyze(observations)

        results_path_str: Optional[str] = None
        output = VideoAnalysisOutput(
            video_path=str(source_path),
            annotated_video_path=annotated_path_str,
            results_json_path=None,
            metadata=metadata,
            sampled_frame_count=len(observations),
            total_detections=total_detections,
            frame_observations=observations,
            accident_candidates=candidates,
        )

        if results_json_path is not None:
            json_path = Path(results_json_path)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            results_path_str = str(json_path)
            output.results_json_path = results_path_str
            payload = output.to_dict()
            payload["processing_config"] = {
                "sample_interval_seconds": self.sample_interval_seconds,
                "frame_stride": stride,
                "confidence_threshold": self.detector.confidence_threshold,
                "model_path": self.detector.model_path,
                "device": self.detector.device,
            }
            json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        if progress_callback is not None:
            progress_callback(100.0, frame_index, metadata.frame_count)

        return output

    @staticmethod
    def _annotate_frame(
        frame: np.ndarray,
        detections: List[DetectionItem],
        timestamp_sec: float,
        frame_index: int,
    ) -> np.ndarray:
        """Render bounding boxes, track IDs, and timestamp HUD onto a copy of the frame."""
        canvas = frame.copy()
        for det in detections:
            x1, y1, x2, y2 = [int(round(v)) for v in det.bbox]
            color = (0, 200, 255) if det.class_name == "person" else (0, 220, 120)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

            track_tag = f"#{det.track_id} " if det.track_id is not None else ""
            label = f"{track_tag}{det.class_name} {det.confidence:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            text_y = max(th + 6, y1)
            cv2.rectangle(canvas, (x1, text_y - th - 6), (x1 + tw + 6, text_y), color, -1)
            cv2.putText(
                canvas,
                label,
                (x1 + 3, text_y - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (15, 15, 15),
                1,
                cv2.LINE_AA,
            )

        hud = f"CrashCare AI | Frame {frame_index} | t={timestamp_sec:.2f}s | Objects={len(detections)}"
        cv2.rectangle(canvas, (8, 8), (min(canvas.shape[1] - 8, 520), 34), (20, 20, 20), -1)
        cv2.putText(
            canvas,
            hud,
            (14, 26),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )
        return canvas
