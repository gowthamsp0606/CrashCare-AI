"""Experimental temporal accident-candidate analysis engine.

IMPORTANT:
This module performs experimental computer-vision-based candidate detection
using tracked object motion and spatial-temporal heuristics. Object detection
and single-frame overlap alone must never be treated as proof of an accident.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from ai.detection import DetectionItem, PERSON_CLASSES, VEHICLE_CLASSES

ClassificationType = Literal["POTENTIAL_ACCIDENT", "UNCERTAIN", "NO_CLEAR_EVENT"]

EXPERIMENTAL_NOTICE = (
    "Experimental candidate detection only; not a validated crash detector. "
    "Requires corroboration via multi-source fusion or human verification."
)


@dataclass
class FrameObservation:
    """Detections observed at a single sampled video frame."""

    frame_index: int
    timestamp_sec: float
    detections: List[DetectionItem]


@dataclass
class _TrackPoint:
    """Single temporal observation for a tracked object."""

    frame_index: int
    timestamp_sec: float
    class_name: str
    bbox: List[float]
    cx: float
    cy: float
    width: float
    height: float
    diag: float
    aspect_ratio: float
    confidence: float
    speed_norm: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    heading_rad: Optional[float] = None


@dataclass
class _AnomalySignal:
    """Intermediate temporal anomaly signal before event grouping."""

    kind: str
    start_ts: float
    end_ts: float
    track_ids: List[int]
    weight: float
    observation: str


@dataclass
class AccidentCandidate:
    """Structured accident candidate event emitted by experimental CV analysis."""

    candidate_id: str
    start_timestamp: float
    end_timestamp: float
    tracked_objects: List[Dict[str, Any]]
    evidence_observations: List[str]
    confidence: float
    explanation: str
    classification: ClassificationType
    is_experimental: bool = True
    experimental_notice: str = EXPERIMENTAL_NOTICE

    def to_dict(self) -> Dict[str, Any]:
        """Convert candidate event to JSON-serializable dictionary."""
        return asdict(self)


def _compute_iou(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    """Compute intersection-over-union between two [x1, y1, x2, y2] boxes."""
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)
    inter_w = max(0.0, inter_x2 - inter_x1)
    inter_h = max(0.0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h
    if inter_area <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter_area
    return inter_area / union if union > 0.0 else 0.0


def _angle_diff_deg(a_rad: float, b_rad: float) -> float:
    """Return smallest unsigned angular difference in degrees."""
    diff = abs(math.degrees(a_rad - b_rad)) % 360.0
    return 360.0 - diff if diff > 180.0 else diff


class AccidentAnalyzer:
    """Temporal kinematics analyzer for preliminary CCTV accident candidates."""

    def __init__(
        self,
        min_moving_speed_norm: float = 0.75,
        stationary_speed_norm: float = 0.32,
        deceleration_drop_ratio: float = 0.68,
        collision_iou_threshold: float = 0.08,
        proximity_norm_threshold: float = 1.15,
        heading_deflection_deg: float = 35.0,
        aspect_ratio_shift_threshold: float = 0.45,
        min_track_points: int = 3,
    ) -> None:
        self.min_moving_speed_norm = min_moving_speed_norm
        self.stationary_speed_norm = stationary_speed_norm
        self.deceleration_drop_ratio = deceleration_drop_ratio
        self.collision_iou_threshold = collision_iou_threshold
        self.proximity_norm_threshold = proximity_norm_threshold
        self.heading_deflection_deg = heading_deflection_deg
        self.aspect_ratio_shift_threshold = aspect_ratio_shift_threshold
        self.min_track_points = min_track_points

    def analyze(self, observations: Sequence[FrameObservation]) -> List[AccidentCandidate]:
        """Analyze temporal sequence of frame detections for candidate crash events."""
        if not observations:
            return [
                AccidentCandidate(
                    candidate_id="cand-000",
                    start_timestamp=0.0,
                    end_timestamp=0.0,
                    tracked_objects=[],
                    evidence_observations=[
                        "No sampled frames or tracked objects were available for temporal analysis."
                    ],
                    confidence=0.0,
                    explanation="No clear accident event: empty observation sequence.",
                    classification="NO_CLEAR_EVENT",
                )
            ]

        ordered_obs = sorted(observations, key=lambda obs: (obs.timestamp_sec, obs.frame_index))
        tracks = self._build_tracks(ordered_obs)

        if not tracks:
            start_ts = round(ordered_obs[0].timestamp_sec, 3)
            end_ts = round(ordered_obs[-1].timestamp_sec, 3)
            return [
                AccidentCandidate(
                    candidate_id="cand-000",
                    start_timestamp=start_ts,
                    end_timestamp=end_ts,
                    tracked_objects=[],
                    evidence_observations=[
                        "No road users (vehicles or pedestrians) detected across sampled frames."
                    ],
                    confidence=0.05,
                    explanation="No clear accident event: no road users detected.",
                    classification="NO_CLEAR_EVENT",
                )
            ]

        signals: List[_AnomalySignal] = []
        abrupt_stop_tracks: Dict[int, _AnomalySignal] = {}

        for track_id, points in tracks.items():
            if len(points) < self.min_track_points:
                continue
            cls_name = points[0].class_name
            if cls_name in VEHICLE_CLASSES:
                stop_signal = self._detect_abrupt_stop(track_id, points)
                if stop_signal is not None:
                    signals.append(stop_signal)
                    abrupt_stop_tracks[track_id] = stop_signal

                orient_signal = self._detect_orientation_anomaly(track_id, points)
                if orient_signal is not None:
                    signals.append(orient_signal)

        signals.extend(self._detect_vehicle_collisions(tracks, abrupt_stop_tracks))
        signals.extend(self._detect_pedestrian_vehicle_anomalies(tracks, abrupt_stop_tracks))

        if not signals:
            start_ts = round(ordered_obs[0].timestamp_sec, 3)
            end_ts = round(ordered_obs[-1].timestamp_sec, 3)
            tracked_summary = self._summarize_tracks(tracks, list(tracks.keys())[:10])
            return [
                AccidentCandidate(
                    candidate_id="cand-000",
                    start_timestamp=start_ts,
                    end_timestamp=end_ts,
                    tracked_objects=tracked_summary,
                    evidence_observations=[
                        "Tracked objects showed no sustained abrupt stopping, collision kinematics, "
                        "or pedestrian-vehicle interaction anomalies across multi-frame windows."
                    ],
                    confidence=0.1,
                    explanation=(
                        "No clear accident event detected across multi-frame temporal analysis. "
                        "Transient overlaps without kinematic disruption are excluded."
                    ),
                    classification="NO_CLEAR_EVENT",
                )
            ]

        return self._group_signals_into_candidates(signals, tracks)

    def _build_tracks(
        self,
        observations: Sequence[FrameObservation],
    ) -> Dict[int, List[_TrackPoint]]:
        """Group detections by track ID, assigning fallback centroid tracks if needed."""
        tracks: Dict[int, List[_TrackPoint]] = {}
        next_fallback_id = 100000
        active_fallback: Dict[int, Tuple[str, float, float, float, float]] = {}

        for obs in observations:
            used_fallback_ids: set[int] = set()
            for det in obs.detections:
                x1, y1, x2, y2 = det.bbox
                w = max(1.0, x2 - x1)
                h = max(1.0, y2 - y1)
                diag = max(20.0, math.hypot(w, h))
                cx = det.center[0] if det.center else (x1 + x2) / 2.0
                cy = det.center[1] if det.center else (y1 + y2) / 2.0

                track_id = det.track_id
                if track_id is None:
                    # Lightweight nearest-centroid fallback only when tracker IDs are absent
                    best_id: Optional[int] = None
                    best_dist = float("inf")
                    for fid, (fcls, fcx, fcy, fdiag, fts) in active_fallback.items():
                        if fid in used_fallback_ids or fcls != det.class_name:
                            continue
                        if obs.timestamp_sec - fts > 1.5:
                            continue
                        dist = math.hypot(cx - fcx, cy - fcy)
                        if dist <= max(diag, fdiag) * 1.5 and dist < best_dist:
                            best_dist = dist
                            best_id = fid
                    if best_id is None:
                        track_id = next_fallback_id
                        next_fallback_id += 1
                    else:
                        track_id = best_id
                    used_fallback_ids.add(track_id)
                    active_fallback[track_id] = (det.class_name, cx, cy, diag, obs.timestamp_sec)

                point = _TrackPoint(
                    frame_index=obs.frame_index,
                    timestamp_sec=float(obs.timestamp_sec),
                    class_name=det.class_name,
                    bbox=list(det.bbox),
                    cx=float(cx),
                    cy=float(cy),
                    width=w,
                    height=h,
                    diag=diag,
                    aspect_ratio=round(w / h, 4),
                    confidence=float(det.confidence),
                )
                tracks.setdefault(track_id, []).append(point)

        # Compute per-point velocities and headings
        for points in tracks.values():
            points.sort(key=lambda p: (p.timestamp_sec, p.frame_index))
            for idx in range(1, len(points)):
                prev_pt = points[idx - 1]
                curr_pt = points[idx]
                dt = curr_pt.timestamp_sec - prev_pt.timestamp_sec
                if dt <= 1e-4:
                    continue
                dx = curr_pt.cx - prev_pt.cx
                dy = curr_pt.cy - prev_pt.cy
                vx = dx / dt
                vy = dy / dt
                speed_px = math.hypot(vx, vy)
                avg_diag = max(20.0, (prev_pt.diag + curr_pt.diag) / 2.0)
                speed_norm = speed_px / avg_diag
                curr_pt.vx = vx
                curr_pt.vy = vy
                curr_pt.speed_norm = round(speed_norm, 4)
                if speed_norm >= 0.15:
                    curr_pt.heading_rad = math.atan2(vy, vx)

        return tracks

    def _detect_abrupt_stop(
        self,
        track_id: int,
        points: Sequence[_TrackPoint],
    ) -> Optional[_AnomalySignal]:
        """Detect a moving vehicle abruptly stopping and staying stationary across >=2 intervals."""
        # Need at least 2 prior velocity samples and 2 post-stop samples
        if len(points) < 4:
            return None

        best_signal: Optional[_AnomalySignal] = None
        for idx in range(2, len(points) - 1):
            prior_speeds = [p.speed_norm for p in points[1:idx]]
            peak_prior = max(prior_speeds) if prior_speeds else 0.0
            if peak_prior < self.min_moving_speed_norm:
                continue

            post_points = points[idx:]
            if len(post_points) < 2:
                continue

            post_speeds = [p.speed_norm for p in post_points[:3]]
            avg_post = sum(post_speeds) / len(post_speeds)
            drop_ratio = (peak_prior - avg_post) / max(peak_prior, 1e-6)

            if avg_post <= self.stationary_speed_norm and drop_ratio >= self.deceleration_drop_ratio:
                # Ensure sustained immobility (>=2 post frames)
                stationary_count = sum(1 for p in post_points if p.speed_norm <= self.stationary_speed_norm)
                if stationary_count < 2:
                    continue

                start_ts = points[max(0, idx - 1)].timestamp_sec
                end_ts = post_points[-1].timestamp_sec
                pct_drop = round(drop_ratio * 100.0, 1)
                obs_text = (
                    f"{points[0].class_name.capitalize()} track #{track_id} exhibited an abrupt "
                    f"speed drop of {pct_drop}% (from {peak_prior:.2f} to {avg_post:.2f} body-len/s) "
                    f"and remained stationary across {stationary_count} sampled frames."
                )
                best_signal = _AnomalySignal(
                    kind="abrupt_stop",
                    start_ts=start_ts,
                    end_ts=end_ts,
                    track_ids=[track_id],
                    weight=0.38,
                    observation=obs_text,
                )
                break

        return best_signal

    def _detect_orientation_anomaly(
        self,
        track_id: int,
        points: Sequence[_TrackPoint],
    ) -> Optional[_AnomalySignal]:
        """Detect sudden sustained bounding-box aspect ratio shift or sharp trajectory jerk."""
        if len(points) < 4:
            return None

        baseline_ar = sum(p.aspect_ratio for p in points[:2]) / 2.0
        if baseline_ar <= 0.0:
            return None

        shifted_indices: List[int] = []
        for idx in range(2, len(points)):
            rel_shift = abs(points[idx].aspect_ratio - baseline_ar) / baseline_ar
            if rel_shift >= self.aspect_ratio_shift_threshold:
                shifted_indices.append(idx)

        # Require sustained shift across >= 2 frames to avoid single-frame detector jitter
        if len(shifted_indices) >= 2:
            first_i = shifted_indices[0]
            last_i = shifted_indices[-1]
            # Only flag if vehicle was moving at some point or accompanied by displacement
            max_speed = max(p.speed_norm for p in points)
            if max_speed >= 0.4:
                return _AnomalySignal(
                    kind="orientation_anomaly",
                    start_ts=points[first_i].timestamp_sec,
                    end_ts=points[last_i].timestamp_sec,
                    track_ids=[track_id],
                    weight=0.25,
                    observation=(
                        f"{points[0].class_name.capitalize()} track #{track_id} showed a sustained "
                        f"bounding-box aspect ratio change (baseline {baseline_ar:.2f} to "
                        f"{points[first_i].aspect_ratio:.2f}) across {len(shifted_indices)} frames."
                    ),
                )
        return None

    def _detect_vehicle_collisions(
        self,
        tracks: Dict[int, List[_TrackPoint]],
        abrupt_stop_tracks: Dict[int, _AnomalySignal],
    ) -> List[_AnomalySignal]:
        """Detect vehicle-to-vehicle proximity paired with temporal kinematic disruption."""
        vehicle_ids = [
            tid for tid, pts in tracks.items()
            if len(pts) >= self.min_track_points and pts[0].class_name in VEHICLE_CLASSES
        ]
        signals: List[_AnomalySignal] = []

        for i in range(len(vehicle_ids)):
            for j in range(i + 1, len(vehicle_ids)):
                tid_a = vehicle_ids[i]
                tid_b = vehicle_ids[j]
                pts_a = tracks[tid_a]
                pts_b = tracks[tid_b]

                paired = self._align_track_pairs(pts_a, pts_b, max_dt=0.35)
                if not paired:
                    continue

                close_events: List[Tuple[int, int, float, float]] = []
                for idx_a, idx_b in paired:
                    pa = pts_a[idx_a]
                    pb = pts_b[idx_b]
                    iou = _compute_iou(pa.bbox, pb.bbox)
                    dist = math.hypot(pa.cx - pb.cx, pa.cy - pb.cy)
                    norm_dist = dist / max(pa.diag, pb.diag, 20.0)
                    if iou >= self.collision_iou_threshold or norm_dist <= self.proximity_norm_threshold:
                        close_events.append((idx_a, idx_b, iou, norm_dist))

                if not close_events:
                    continue

                # CRITICAL: Single-frame overlap/proximity without temporal kinematic change is NOT a crash!
                first_ia, first_ib, max_iou, min_dist = (
                    close_events[0][0],
                    close_events[0][1],
                    max(c[2] for c in close_events),
                    min(c[3] for c in close_events),
                )
                contact_ts = min(pts_a[first_ia].timestamp_sec, pts_b[first_ib].timestamp_sec)

                has_stop_a = tid_a in abrupt_stop_tracks
                has_stop_b = tid_b in abrupt_stop_tracks
                deflection_a = self._has_heading_deflection(pts_a, first_ia)
                deflection_b = self._has_heading_deflection(pts_b, first_ib)
                decel_a = self._has_local_deceleration(pts_a, first_ia)
                decel_b = self._has_local_deceleration(pts_b, first_ib)

                # Check prolonged shared immobility after contact across >= 2 frames
                prolonged_entanglement = (
                    len(close_events) >= 2
                    and (
                        self._is_stationary_after(pts_a, first_ia)
                        or self._is_stationary_after(pts_b, first_ib)
                    )
                    and (
                        self._was_moving_before(pts_a, first_ia)
                        or self._was_moving_before(pts_b, first_ib)
                    )
                )

                kinematic_reasons: List[str] = []
                if has_stop_a or decel_a:
                    kinematic_reasons.append(f"track #{tid_a} decelerated sharply")
                if has_stop_b or decel_b:
                    kinematic_reasons.append(f"track #{tid_b} decelerated sharply")
                if deflection_a:
                    kinematic_reasons.append(f"track #{tid_a} deflected trajectory")
                if deflection_b:
                    kinematic_reasons.append(f"track #{tid_b} deflected trajectory")
                if prolonged_entanglement:
                    kinematic_reasons.append("vehicles remained halted in close proximity across multiple frames")

                if not kinematic_reasons:
                    # Pure visual overlap / passing traffic with normal motion -> exclude!
                    continue

                last_ia, last_ib = close_events[-1][0], close_events[-1][1]
                end_ts = max(pts_a[last_ia].timestamp_sec, pts_b[last_ib].timestamp_sec)
                if has_stop_a:
                    end_ts = max(end_ts, abrupt_stop_tracks[tid_a].end_ts)
                if has_stop_b:
                    end_ts = max(end_ts, abrupt_stop_tracks[tid_b].end_ts)

                weight = 0.45 if (len(kinematic_reasons) >= 2 or len(close_events) >= 2) else 0.32
                signals.append(
                    _AnomalySignal(
                        kind="vehicle_collision_candidate",
                        start_ts=contact_ts,
                        end_ts=end_ts,
                        track_ids=[tid_a, tid_b],
                        weight=weight,
                        observation=(
                            f"Close vehicle interaction between {pts_a[0].class_name} #{tid_a} and "
                            f"{pts_b[0].class_name} #{tid_b} (max IoU={max_iou:.2f}, min norm dist={min_dist:.2f}) "
                            f"paired with temporal anomalies: {'; '.join(kinematic_reasons)}."
                        ),
                    )
                )

        return signals

    def _detect_pedestrian_vehicle_anomalies(
        self,
        tracks: Dict[int, List[_TrackPoint]],
        abrupt_stop_tracks: Dict[int, _AnomalySignal],
    ) -> List[_AnomalySignal]:
        """Detect sustained close pedestrian-vehicle interaction with kinematic anomaly."""
        person_ids = [
            tid for tid, pts in tracks.items()
            if len(pts) >= 2 and pts[0].class_name in PERSON_CLASSES
        ]
        vehicle_ids = [
            tid for tid, pts in tracks.items()
            if len(pts) >= self.min_track_points and pts[0].class_name in VEHICLE_CLASSES
        ]
        signals: List[_AnomalySignal] = []

        for pid in person_ids:
            p_pts = tracks[pid]
            for vid in vehicle_ids:
                v_pts = tracks[vid]
                paired = self._align_track_pairs(p_pts, v_pts, max_dt=0.35)
                if not paired:
                    continue

                close_events = []
                for idx_p, idx_v in paired:
                    pp = p_pts[idx_p]
                    vp = v_pts[idx_v]
                    iou = _compute_iou(pp.bbox, vp.bbox)
                    dist = math.hypot(pp.cx - vp.cx, pp.cy - vp.cy)
                    norm_dist = dist / max(vp.diag, 20.0)
                    if iou >= 0.04 or norm_dist <= 0.95:
                        close_events.append((idx_p, idx_v, iou, norm_dist))

                if not close_events:
                    continue

                first_ip, first_iv = close_events[0][0], close_events[0][1]
                vehicle_moving_before = self._was_moving_before(v_pts, first_iv, threshold=0.6)
                vehicle_stopped = vid in abrupt_stop_tracks or self._has_local_deceleration(v_pts, first_iv)
                pedestrian_posture_shift = self._person_posture_collapsed(p_pts, first_ip)

                if not (vehicle_moving_before and (vehicle_stopped or pedestrian_posture_shift)):
                    continue

                reasons: List[str] = []
                if vehicle_stopped:
                    reasons.append(f"vehicle #{vid} decelerated/stopped abruptly")
                if pedestrian_posture_shift:
                    reasons.append(f"person #{pid} exhibited sustained aspect-ratio shift")

                start_ts = min(p_pts[first_ip].timestamp_sec, v_pts[first_iv].timestamp_sec)
                end_ts = max(p_pts[close_events[-1][0]].timestamp_sec, v_pts[close_events[-1][1]].timestamp_sec)
                signals.append(
                    _AnomalySignal(
                        kind="pedestrian_vehicle_anomaly",
                        start_ts=start_ts,
                        end_ts=end_ts,
                        track_ids=[pid, vid],
                        weight=0.58 if (vehicle_stopped and pedestrian_posture_shift) else 0.38,
                        observation=(
                            f"Pedestrian-vehicle anomaly between person #{pid} and "
                            f"{v_pts[0].class_name} #{vid}: {'; '.join(reasons)}."
                        ),
                    )
                )

        return signals

    @staticmethod
    def _align_track_pairs(
        pts_a: Sequence[_TrackPoint],
        pts_b: Sequence[_TrackPoint],
        max_dt: float = 0.35,
    ) -> List[Tuple[int, int]]:
        """Match observations from two tracks occurring within max_dt seconds."""
        pairs: List[Tuple[int, int]] = []
        for idx_a, pa in enumerate(pts_a):
            best_b: Optional[int] = None
            best_dt = max_dt + 1e-6
            for idx_b, pb in enumerate(pts_b):
                dt = abs(pa.timestamp_sec - pb.timestamp_sec)
                if dt <= max_dt and dt < best_dt:
                    best_dt = dt
                    best_b = idx_b
            if best_b is not None:
                pairs.append((idx_a, best_b))
        return pairs

    def _was_moving_before(
        self,
        points: Sequence[_TrackPoint],
        idx: int,
        threshold: Optional[float] = None,
    ) -> bool:
        """Check whether track showed motion prior to or at index."""
        limit = threshold if threshold is not None else self.min_moving_speed_norm
        window = points[1 : max(2, idx + 1)]
        return any(p.speed_norm >= limit for p in window)

    def _is_stationary_after(self, points: Sequence[_TrackPoint], idx: int) -> bool:
        """Check whether track remained slow/stationary for >=2 frames after index."""
        after = points[idx + 1 :]
        if len(after) < 2:
            return False
        stationary = sum(1 for p in after if p.speed_norm <= self.stationary_speed_norm)
        return stationary >= 2

    def _has_local_deceleration(self, points: Sequence[_TrackPoint], idx: int) -> bool:
        """Check for sharp drop in speed around contact index."""
        if idx < 1 or idx + 1 >= len(points):
            return False
        before_speeds = [p.speed_norm for p in points[1 : idx + 1]]
        after_speeds = [p.speed_norm for p in points[idx + 1 : idx + 4]]
        if not before_speeds or not after_speeds:
            return False
        peak = max(before_speeds)
        post = sum(after_speeds) / len(after_speeds)
        if peak < self.min_moving_speed_norm:
            return False
        return (peak - post) / peak >= self.deceleration_drop_ratio

    def _has_heading_deflection(self, points: Sequence[_TrackPoint], idx: int) -> bool:
        """Check for sharp trajectory deflection around contact index."""
        before_headings = [p.heading_rad for p in points[1 : idx + 1] if p.heading_rad is not None]
        after_headings = [p.heading_rad for p in points[idx + 1 :] if p.heading_rad is not None]
        if not before_headings or not after_headings:
            return False
        return _angle_diff_deg(before_headings[-1], after_headings[0]) >= self.heading_deflection_deg

    @staticmethod
    def _person_posture_collapsed(points: Sequence[_TrackPoint], idx: int) -> bool:
        """Check whether a person bounding box shifted from upright to horizontal across >=2 frames."""
        before = points[: max(1, idx)]
        after = points[idx:]
        if len(after) < 2:
            return False
        baseline_ar = sum(p.aspect_ratio for p in before) / len(before)
        horizontal_count = sum(1 for p in after if p.aspect_ratio >= 1.15 and p.aspect_ratio > baseline_ar * 1.35)
        return horizontal_count >= 2

    def _group_signals_into_candidates(
        self,
        signals: List[_AnomalySignal],
        tracks: Dict[int, List[_TrackPoint]],
    ) -> List[AccidentCandidate]:
        """Group overlapping temporal/track signals into consolidated AccidentCandidate events."""
        signals_sorted = sorted(signals, key=lambda s: (s.start_ts, s.end_ts))
        groups: List[List[_AnomalySignal]] = []

        for sig in signals_sorted:
            sig_tracks = set(sig.track_ids)
            placed = False
            for grp in groups:
                grp_start = min(g.start_ts for g in grp)
                grp_end = max(g.end_ts for g in grp)
                grp_tracks = {tid for g in grp for tid in g.track_ids}
                time_overlap = sig.start_ts <= grp_end + 1.5 and sig.end_ts >= grp_start - 1.5
                if time_overlap and (sig_tracks & grp_tracks):
                    grp.append(sig)
                    placed = True
                    break
            if not placed:
                groups.append([sig])

        candidates: List[AccidentCandidate] = []
        for idx, grp in enumerate(groups, start=1):
            start_ts = round(min(g.start_ts for g in grp), 3)
            end_ts = round(max(g.end_ts for g in grp), 3)
            involved_ids = sorted({tid for g in grp for tid in g.track_ids})
            observations = [g.observation for g in grp]
            kinds = {g.kind for g in grp}

            # Cap CV-only experimental confidence at 0.85
            raw_score = sum(g.weight for g in grp)
            if "vehicle_collision_candidate" in kinds and "abrupt_stop" in kinds:
                raw_score += 0.1
            confidence = round(min(0.85, max(0.25, raw_score)), 3)

            if (
                ("vehicle_collision_candidate" in kinds or "pedestrian_vehicle_anomaly" in kinds)
                and confidence >= 0.55
            ) or (len(grp) >= 2 and confidence >= 0.58):
                classification: ClassificationType = "POTENTIAL_ACCIDENT"
            elif confidence >= 0.30:
                classification = "UNCERTAIN"
            else:
                classification = "NO_CLEAR_EVENT"

            tracked_objects = self._summarize_tracks(tracks, involved_ids)
            explanation = (
                f"[{classification}] Experimental temporal CV analysis detected "
                f"{len(grp)} anomaly signal(s) involving {len(involved_ids)} tracked object(s) "
                f"between {start_ts:.2f}s and {end_ts:.2f}s. {observations[0]}"
            )

            candidates.append(
                AccidentCandidate(
                    candidate_id=f"cand-{idx:03d}",
                    start_timestamp=start_ts,
                    end_timestamp=end_ts,
                    tracked_objects=tracked_objects,
                    evidence_observations=observations,
                    confidence=confidence,
                    explanation=explanation,
                    classification=classification,
                )
            )

        return candidates

    @staticmethod
    def _summarize_tracks(
        tracks: Dict[int, List[_TrackPoint]],
        track_ids: Sequence[int],
    ) -> List[Dict[str, Any]]:
        """Produce compact metadata summary for tracked objects involved in a candidate."""
        summary: List[Dict[str, Any]] = []
        for tid in track_ids:
            pts = tracks.get(tid)
            if not pts:
                continue
            summary.append(
                {
                    "track_id": tid,
                    "class_name": pts[0].class_name,
                    "first_seen_sec": round(pts[0].timestamp_sec, 3),
                    "last_seen_sec": round(pts[-1].timestamp_sec, 3),
                    "observation_count": len(pts),
                    "max_speed_norm": round(max(p.speed_norm for p in pts), 3),
                }
            )
        return summary
