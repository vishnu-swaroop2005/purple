"""
pipeline/tracker.py
ByteTrack wrapper via ultralytics built-in tracker.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np


class ByteTrackWrapper:
    """
    Wraps ultralytics ByteTrack.
    update(detections, frame) -> list of {track_id, bbox, confidence}
    """

    def __init__(self):
        self._tracker = None
        self._track_ages: dict[int, int] = defaultdict(int)  # track_id -> frame count

    def _get_tracker(self):
        if self._tracker is None:
            from ultralytics.trackers import BYTETracker
            from types import SimpleNamespace
            args = SimpleNamespace(
                track_high_thresh=0.5,
                track_low_thresh=0.1,
                new_track_thresh=0.6,
                track_buffer=30,
                match_thresh=0.8,
                mot20=False,
            )
            self._tracker = BYTETracker(args, frame_rate=25)
        return self._tracker

    def update(self, detections: list[dict], frame: np.ndarray) -> list[dict]:
        """
        detections: list of {bbox:[x1,y1,x2,y2], confidence:float, class_id:int}
        Returns: list of {track_id:int, bbox:[x1,y1,x2,y2], confidence:float}
        """
        if not detections:
            return []

        tracker = self._get_tracker()
        h, w = frame.shape[:2] if frame is not None else (1080, 1920)

        dets_np = np.array([
            [d["bbox"][0], d["bbox"][1], d["bbox"][2], d["bbox"][3], d["confidence"], d["class_id"]]
            for d in detections
        ], dtype=np.float32)

        try:
            tracks = tracker.update(dets_np, (h, w), (h, w))
        except Exception:
            return []

        results = []
        for track in tracks:
            tid = int(track[4])
            self._track_ages[tid] += 1
            results.append({
                "track_id": tid,
                "bbox": [float(track[0]), float(track[1]), float(track[2]), float(track[3])],
                "confidence": float(track[5]) if len(track) > 5 else 1.0,
            })
        return results
