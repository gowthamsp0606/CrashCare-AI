"""Demo runner for CrashCare AI Module 2 (CCTV Detection & Candidate Analysis)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure project root is on sys.path when executed directly as `python demo/run_cctv_demo.py`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai.detection import DetectorError, YOLODetector
from ai.video_processor import VideoProcessingError, VideoProcessor

DEFAULT_VIDEO = PROJECT_ROOT / "demo" / "sample_road.mp4"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "demo" / "output"


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the CCTV analysis demo."""
    parser = argparse.ArgumentParser(
        description="Run CrashCare AI CCTV detection, tracking, and experimental accident candidate analysis."
    )
    parser.add_argument(
        "--video",
        type=Path,
        default=DEFAULT_VIDEO,
        help=f"Path to a road surveillance video (default: {DEFAULT_VIDEO})",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="yolov8n.pt",
        help="YOLO pretrained weights name or path (default: yolov8n.pt)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.25,
        help="Frame sampling interval in seconds (default: 0.25)",
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=0.35,
        help="YOLO detection confidence threshold (default: 0.35)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for annotated video and JSON summary (default: {DEFAULT_OUTPUT_DIR})",
    )
    return parser.parse_args()


def main() -> int:
    """Execute the CCTV analysis pipeline on a local sample video."""
    args = parse_args()
    video_path: Path = args.video

    if not video_path.exists():
        print(f"[CrashCare AI Demo] Sample video not found at: {video_path}")
        print("\nTo run this demo with real road footage:")
        print(f"  1. Place an MP4/AVI/MOV road surveillance video at: {DEFAULT_VIDEO}")
        print("  2. Or pass a custom path: python demo/run_cctv_demo.py --video path/to/video.mp4")
        print("\nNo detection results were fabricated.")
        return 1

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stem = video_path.stem
    annotated_path = args.output_dir / f"{stem}_annotated.mp4"
    results_json_path = args.output_dir / f"{stem}_results.json"
    summary_json_path = args.output_dir / f"{stem}_candidates_summary.json"

    detector = YOLODetector(
        model_path=args.model,
        confidence_threshold=args.conf,
        device="cpu",
    )
    processor = VideoProcessor(
        detector=detector,
        sample_interval_seconds=args.interval,
    )

    try:
        output = processor.process_video(
            video_path=video_path,
            annotated_output_path=annotated_path,
            results_json_path=results_json_path,
        )
    except (VideoProcessingError, DetectorError) as exc:
        print(f"[CrashCare AI Demo] Processing failed: {exc}")
        return 1

    summary_payload = {
        "video": str(video_path),
        "video_metadata": output.metadata.to_dict(),
        "sampled_frame_count": output.sampled_frame_count,
        "total_detections": output.total_detections,
        "annotated_video_path": output.annotated_video_path,
        "results_json_path": output.results_json_path,
        "accident_candidates": [cand.to_dict() for cand in output.accident_candidates],
    }
    summary_json_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    print("[CrashCare AI Demo] Processing complete.")
    print(f"  Video:           {video_path}")
    print(f"  Resolution/FPS:  {output.metadata.width}x{output.metadata.height} @ {output.metadata.fps} FPS")
    print(f"  Sampled Frames:  {output.sampled_frame_count}")
    print(f"  Total Objects:   {output.total_detections}")
    print(f"  Annotated Video: {annotated_path}")
    print(f"  Detections JSON: {results_json_path}")
    print(f"  Summary JSON:    {summary_json_path}")
    print("  Candidate Assessments (Experimental):")
    for cand in output.accident_candidates:
        print(
            f"    - {cand.candidate_id} [{cand.classification}] "
            f"conf={cand.confidence:.2f} ({cand.start_timestamp:.2f}s - {cand.end_timestamp:.2f}s): "
            f"{cand.explanation}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
