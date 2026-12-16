"""Tests for CrashCare AI Module 2 (Computer Vision & Accident Candidate Detection)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import List

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.accident_analysis import AccidentAnalyzer, FrameObservation
from ai.detection import DetectionItem, DetectorInferenceError, DetectorLoadError, YOLODetector
from ai.video_processor import VideoProcessingError, VideoProcessor, extract_video_metadata
from backend.app.config import Settings, get_settings
from backend.app.models import (
    AccidentCandidateRecord,
    AuditLog,
    CCTVJob,
    DetectionResultRecord,
    Evidence,
    Incident,
    VideoMetadataRecord,
)
from backend.app.services.cctv_service import promote_candidate_to_evidence


def _create_synthetic_mp4(
    output_path: Path,
    width: int = 320,
    height: int = 240,
    fps: float = 10.0,
    num_frames: int = 15,
) -> Path:
    """Create a small valid MP4 video file with moving rectangles using OpenCV."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output_path), fourcc, fps, (width, height))
    assert writer.isOpened(), "OpenCV VideoWriter failed to open synthetic MP4"
    try:
        for i in range(num_frames):
            frame = np.full((height, width, 3), 35, dtype=np.uint8)
            x_pos = 20 + i * 12
            cv2.rectangle(frame, (x_pos, 100), (x_pos + 50, 140), (200, 200, 200), -1)
            writer.write(frame)
    finally:
        writer.release()
    return output_path


def _det(
    track_id: int | None,
    class_name: str,
    bbox: List[float],
    conf: float = 0.9,
    class_id: int = 2,
) -> DetectionItem:
    """Helper to construct DetectionItem instances for synthetic temporal tests."""
    x1, y1, x2, y2 = bbox
    return DetectionItem(
        track_id=track_id,
        class_id=class_id,
        class_name=class_name,
        confidence=conf,
        bbox=bbox,
        center=[round((x1 + x2) / 2.0, 2), round((y1 + y2) / 2.0, 2)],
        area=round((x2 - x1) * (y2 - y1), 2),
    )


def test_video_metadata_extraction(tmp_path: Path) -> None:
    """extract_video_metadata should accurately read dimensions, FPS, and frame count."""
    video_path = _create_synthetic_mp4(tmp_path / "sample.mp4", width=320, height=240, fps=10.0, num_frames=12)
    meta = extract_video_metadata(video_path)

    assert meta.width == 320
    assert meta.height == 240
    assert meta.fps == pytest.approx(10.0, abs=0.5)
    assert meta.frame_count == 12
    assert meta.duration_seconds == pytest.approx(1.2, abs=0.2)
    assert meta.file_size_bytes > 0


def test_empty_and_corrupted_video_metadata_rejected(tmp_path: Path) -> None:
    """Empty, missing, or corrupted video files must raise VideoProcessingError."""
    with pytest.raises(VideoProcessingError):
        extract_video_metadata(tmp_path / "does_not_exist.mp4")

    empty_file = tmp_path / "empty.mp4"
    empty_file.write_bytes(b"")
    with pytest.raises(VideoProcessingError, match="empty"):
        extract_video_metadata(empty_file)

    corrupt_file = tmp_path / "corrupt.mp4"
    corrupt_file.write_bytes(b"not a real mp4 stream 1234567890")
    with pytest.raises(VideoProcessingError):
        extract_video_metadata(corrupt_file)


def test_detector_error_handling_and_structure(tmp_path: Path) -> None:
    """YOLODetector should handle missing weights, bad frames, and parse Ultralytics boxes."""
    detector = YOLODetector(model_path=tmp_path / "missing_weights.pt", confidence_threshold=0.4)
    with pytest.raises(DetectorLoadError):
        detector.load_model()

    with pytest.raises(DetectorInferenceError):
        detector.detect_frame(np.empty((0, 0, 3), dtype=np.uint8))

    # Test structured parsing via mocked Ultralytics boxes result (no GPU required)
    fake_boxes = SimpleNamespace(
        xyxy=np.array([[10.0, 20.0, 110.0, 80.0], [5.0, 5.0, 25.0, 55.0]]),
        conf=np.array([0.88, 0.72]),
        cls=np.array([2, 0]),
        id=np.array([4, 9]),
    )
    fake_result = SimpleNamespace(boxes=fake_boxes, names={0: "person", 2: "car"})
    parsed = detector._parse_results([fake_result])

    assert len(parsed) == 2
    assert parsed[0].class_name == "car"
    assert parsed[0].track_id == 4
    assert parsed[0].confidence == pytest.approx(0.88, abs=1e-4)
    assert parsed[0].bbox == [10.0, 20.0, 110.0, 80.0]
    assert parsed[0].center == [60.0, 50.0]
    assert parsed[0].area == 6000.0
    assert parsed[1].class_name == "person"
    assert parsed[1].track_id == 9


def test_accident_analysis_normal_traffic_and_overlap_only() -> None:
    """Steady traffic and transient single-frame overlap must NOT trigger POTENTIAL_ACCIDENT."""
    analyzer = AccidentAnalyzer()

    # Two cars moving smoothly in opposite directions, overlapping briefly on frame 3
    observations: List[FrameObservation] = []
    for idx in range(7):
        t = idx * 0.25
        # Car 1 moves steadily right (+25 px per 0.25s = 100 px/s)
        c1_x = 40.0 + idx * 25.0
        # Car 2 moves steadily left (-25 px per 0.25s) in adjacent lane, overlapping briefly at idx=3
        c2_x = 190.0 - idx * 25.0
        observations.append(
            FrameObservation(
                frame_index=idx * 3,
                timestamp_sec=t,
                detections=[
                    _det(1, "car", [c1_x, 100.0, c1_x + 60.0, 140.0]),
                    _det(2, "car", [c2_x, 110.0, c2_x + 60.0, 150.0]),
                ],
            )
        )

    candidates = analyzer.analyze(observations)
    assert len(candidates) >= 1
    assert all(c.classification == "NO_CLEAR_EVENT" for c in candidates)
    assert all(c.is_experimental is True for c in candidates)


def test_accident_analysis_detects_collision_candidate() -> None:
    """Converging vehicles with proximity + abrupt deceleration/halt should yield POTENTIAL_ACCIDENT."""
    analyzer = AccidentAnalyzer()

    # Car 1 approaches fast from left, collides at t=0.75s with Car 2 and both remain halted
    observations = [
        FrameObservation(0, 0.00, [_det(1, "car", [20, 100, 80, 140]), _det(2, "car", [220, 100, 280, 140])]),
        FrameObservation(3, 0.25, [_det(1, "car", [80, 100, 140, 140]), _det(2, "car", [195, 100, 255, 140])]),
        FrameObservation(6, 0.50, [_det(1, "car", [140, 100, 200, 140]), _det(2, "car", [175, 100, 235, 140])]),
        FrameObservation(9, 0.75, [_det(1, "car", [165, 100, 225, 140]), _det(2, "car", [180, 105, 240, 145])]),
        FrameObservation(12, 1.00, [_det(1, "car", [166, 100, 226, 140]), _det(2, "car", [181, 105, 241, 145])]),
        FrameObservation(15, 1.25, [_det(1, "car", [166, 100, 226, 140]), _det(2, "car", [181, 105, 241, 145])]),
    ]

    candidates = analyzer.analyze(observations)
    assert any(c.classification == "POTENTIAL_ACCIDENT" for c in candidates)
    hit = next(c for c in candidates if c.classification == "POTENTIAL_ACCIDENT")
    assert hit.is_experimental is True
    assert hit.confidence >= 0.55
    assert hit.start_timestamp <= hit.end_timestamp
    assert len(hit.evidence_observations) >= 1
    assert {obj["track_id"] for obj in hit.tracked_objects} == {1, 2}


def test_accident_analysis_abrupt_stop_alone_is_uncertain() -> None:
    """Single-vehicle abrupt stop without collision partner should classify as UNCERTAIN."""
    analyzer = AccidentAnalyzer()

    observations = [
        FrameObservation(0, 0.00, [_det(10, "car", [20, 100, 80, 140])]),
        FrameObservation(3, 0.25, [_det(10, "car", [70, 100, 130, 140])]),
        FrameObservation(6, 0.50, [_det(10, "car", [120, 100, 180, 140])]),
        FrameObservation(9, 0.75, [_det(10, "car", [122, 100, 182, 140])]),
        FrameObservation(12, 1.00, [_det(10, "car", [122, 100, 182, 140])]),
        FrameObservation(15, 1.25, [_det(10, "car", [122, 100, 182, 140])]),
    ]

    candidates = analyzer.analyze(observations)
    assert len(candidates) == 1
    assert candidates[0].classification == "UNCERTAIN"


def test_accident_analysis_pedestrian_vehicle_anomaly() -> None:
    """Close pedestrian-vehicle interaction with abrupt vehicle stop and posture shift should flag."""
    analyzer = AccidentAnalyzer()

    observations = [
        FrameObservation(0, 0.00, [_det(1, "car", [20, 100, 80, 140]), _det(2, "person", [180, 90, 200, 150], class_id=0)]),
        FrameObservation(3, 0.25, [_det(1, "car", [80, 100, 140, 140]), _det(2, "person", [178, 90, 198, 150], class_id=0)]),
        FrameObservation(6, 0.50, [_det(1, "car", [145, 100, 205, 140]), _det(2, "person", [180, 92, 200, 150], class_id=0)]),
        FrameObservation(9, 0.75, [_det(1, "car", [150, 100, 210, 140]), _det(2, "person", [185, 125, 240, 150], class_id=0)]),
        FrameObservation(12, 1.00, [_det(1, "car", [150, 100, 210, 140]), _det(2, "person", [185, 125, 240, 150], class_id=0)]),
    ]

    candidates = analyzer.analyze(observations)
    assert any(c.classification == "POTENTIAL_ACCIDENT" for c in candidates)


def test_video_processor_generates_annotated_video_and_json(tmp_path: Path) -> None:
    """VideoProcessor should load detector once, generate annotated MP4, and save JSON results."""
    sample_video = _create_synthetic_mp4(tmp_path / "road.mp4", num_frames=10, fps=10.0)
    annotated_out = tmp_path / "out" / "road_annotated.mp4"
    results_json = tmp_path / "out" / "road_results.json"

    class _StubDetector(YOLODetector):
        def __init__(self) -> None:
            super().__init__(model_path="stub.pt", confidence_threshold=0.35)
            self.load_calls = 0

        def load_model(self):
            self.load_calls += 1
            self._model = object()
            return self._model

        def detect_frame(self, frame: np.ndarray, track: bool = True) -> List[DetectionItem]:
            return [_det(1, "car", [40.0, 100.0, 100.0, 140.0], conf=0.91)]

    stub_detector = _StubDetector()
    processor = VideoProcessor(detector=stub_detector, sample_interval_seconds=0.2)
    output = processor.process_video(
        video_path=sample_video,
        annotated_output_path=annotated_out,
        results_json_path=results_json,
    )

    assert stub_detector.load_calls == 1
    assert annotated_out.is_file()
    assert annotated_out.stat().st_size > 0
    assert results_json.is_file()

    saved_json = json.loads(results_json.read_text(encoding="utf-8"))
    assert saved_json["video_metadata"]["frame_count"] == 10
    assert saved_json["sampled_frame_count"] == output.sampled_frame_count
    assert len(saved_json["accident_candidates"]) >= 1


def test_cctv_api_rejects_invalid_uploads(client: TestClient) -> None:
    """Unsupported file types, empty files, and corrupted bytes must be rejected cleanly."""
    bad_ext = client.post(
        "/api/v1/cctv/analyze",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_ext.status_code == 415

    empty_mp4 = client.post(
        "/api/v1/cctv/analyze",
        files={"file": ("empty.mp4", b"", "video/mp4")},
    )
    assert empty_mp4.status_code == 400

    corrupt_mp4 = client.post(
        "/api/v1/cctv/analyze",
        files={"file": ("corrupt.mp4", b"corrupted-not-video-bytes", "video/mp4")},
    )
    assert corrupt_mp4.status_code == 400


def test_cctv_api_end_to_end_persistence_and_controlled_promotion(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /analyze, job status, results, annotated video, DB persistence, and controlled promotion."""
    # Point upload_dir to isolated temp directory for this test
    test_settings = Settings(upload_dir=tmp_path / "uploads")
    monkeypatch.setattr("backend.app.routes.cctv.get_settings", lambda: test_settings)
    monkeypatch.setattr("backend.app.services.cctv_service.get_settings", lambda: test_settings)

    # Stub shared detector so API test does not depend on network weight downloads or GPU
    class _MockYOLODetector(YOLODetector):
        def __init__(self) -> None:
            super().__init__(model_path="mock.pt", confidence_threshold=0.35)
            self._step = 0

        def load_model(self):
            self._model = object()
            return self._model

        def reset_tracker(self) -> None:
            self._step = 0

        def detect_frame(self, frame: np.ndarray, track: bool = True) -> List[DetectionItem]:
            # Emit a clear converging + sudden-stop scenario across sampled frames
            positions = [
                ([20, 100, 80, 140], [220, 100, 280, 140]),
                ([80, 100, 140, 140], [195, 100, 255, 140]),
                ([140, 100, 200, 140], [175, 100, 235, 140]),
                ([165, 100, 225, 140], [180, 105, 240, 145]),
                ([166, 100, 226, 140], [181, 105, 241, 145]),
                ([166, 100, 226, 140], [181, 105, 241, 145]),
            ]
            idx = min(self._step, len(positions) - 1)
            self._step += 1
            b1, b2 = positions[idx]
            return [_det(1, "car", b1), _det(2, "car", b2)]

    monkeypatch.setattr(
        "backend.app.services.cctv_service.get_shared_detector",
        lambda model_path, confidence_threshold, device: _MockYOLODetector(),
    )

    sample_video = _create_synthetic_mp4(tmp_path / "api_road.mp4", num_frames=12, fps=8.0)

    with sample_video.open("rb") as fh:
        analyze_resp = client.post(
            "/api/v1/cctv/analyze",
            files={"file": ("api_road.mp4", fh, "video/mp4")},
            data={"sample_interval_seconds": "0.25", "confidence_threshold": "0.35"},
        )

    assert analyze_resp.status_code == 202
    job_id = analyze_resp.json()["job_id"]

    # TestClient executes FastAPI BackgroundTasks synchronously before returning
    status_resp = client.get(f"/api/v1/cctv/jobs/{job_id}")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["status"] == "COMPLETED"
    assert status_data["progress"] == 100.0
    assert status_data["annotated_video_available"] is True
    assert status_data["video_metadata"]["frame_count"] == 12

    results_resp = client.get(f"/api/v1/cctv/jobs/{job_id}/results")
    assert results_resp.status_code == 200
    results_data = results_resp.json()
    assert results_data["detection_count"] > 0
    assert len(results_data["accident_candidates"]) >= 1
    assert "Experimental" in results_data["experimental_notice"]

    video_resp = client.get(f"/api/v1/cctv/jobs/{job_id}/annotated-video")
    assert video_resp.status_code == 200
    assert video_resp.headers["content-type"] == "video/mp4"
    assert len(video_resp.content) > 0

    # Verify DB persistence and confirm Incident/Evidence were NOT auto-created
    assert db_session.get(CCTVJob, job_id) is not None
    assert db_session.scalar(select(func.count(VideoMetadataRecord.id))) == 1
    assert db_session.scalar(select(func.count(DetectionResultRecord.id))) > 0
    assert db_session.scalar(select(func.count(AccidentCandidateRecord.id))) >= 1
    assert db_session.scalar(select(func.count(Incident.id))) == 0
    assert db_session.scalar(select(func.count(Evidence.id))) == 0

    # Controlled promotion creates unlinked CCTV Evidence, still NO auto-created Incident
    candidate_db_id = results_data["accident_candidates"][0]["id"]
    promote_resp = client.post(
        f"/api/v1/cctv/candidates/{candidate_db_id}/promote-evidence",
        json={"latitude": 12.9716, "longitude": 77.5946},
    )
    assert promote_resp.status_code == 201
    promoted_data = promote_resp.json()
    assert promoted_data["source"] == "cctv"
    assert promoted_data["incident_id"] is None
    assert db_session.scalar(select(func.count(Incident.id))) == 0
    assert db_session.scalar(select(func.count(Evidence.id))) == 1
    assert db_session.scalar(select(func.count(AuditLog.id))) >= 3

    # Clear cached settings just in case
    get_settings.cache_clear()


def test_cctv_missing_job_returns_404(client: TestClient) -> None:
    """Querying non-existent CCTV job IDs should return 404."""
    assert client.get("/api/v1/cctv/jobs/non-existent-id").status_code == 404
    assert client.get("/api/v1/cctv/jobs/non-existent-id/results").status_code == 404
    assert client.get("/api/v1/cctv/jobs/non-existent-id/annotated-video").status_code == 404
