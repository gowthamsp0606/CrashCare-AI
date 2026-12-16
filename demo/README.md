# CrashCare AI — Module 2 CCTV Demo

## Adding a Sample Road Video

Place a road traffic or surveillance video at:

```text
demo/sample_road.mp4
```

Supported formats: `.mp4`, `.avi`, `.mov`, `.mkv`, `.webm`.

## Running the Demo

From the project root with `.venv` active:

```powershell
.venv\Scripts\activate
python demo\run_cctv_demo.py
```

Or specify a custom video file:

```powershell
python demo\run_cctv_demo.py --video path\to\your_road_video.mp4
```

## Outputs

Generated files are saved under `demo/output/`:
- `<name>_annotated.mp4` — video overlaid with tracked bounding boxes and timestamps
- `<name>_results.json` — full frame-by-frame detections and experimental candidate assessments
- `<name>_candidates_summary.json` — compact summary of candidate events
