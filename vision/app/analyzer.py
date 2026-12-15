import math
import time
from dataclasses import dataclass


@dataclass
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    label: str

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)


@dataclass
class AnomalyResult:
    detected: bool
    anomaly_type: str = ""
    confidence: float = 0.0
    details: str = ""


class FlockAnomalyAnalyzer:
    """Detects crowding (>70% objects in one quadrant) and prolonged inactivity."""

    def __init__(
        self,
        crowding_threshold: float = 0.70,
        inactivity_seconds: int = 30,
        min_objects_for_crowding: int = 3,
    ) -> None:
        self.crowding_threshold = crowding_threshold
        self.inactivity_seconds = inactivity_seconds
        self.min_objects_for_crowding = min_objects_for_crowding
        self._last_centers: list[tuple[float, float]] = []
        self._stationary_since: float | None = None

    def analyze(self, detections: list[Detection], frame_w: int, frame_h: int) -> AnomalyResult:
        if not detections:
            self._last_centers = []
            self._stationary_since = None
            return AnomalyResult(detected=False)

        avg_conf = sum(d.confidence for d in detections) / len(detections)

        # 1. Crowding check across 4 quadrants (2x2 grid)
        if len(detections) >= self.min_objects_for_crowding:
            quadrants = [0, 0, 0, 0]
            mid_x, mid_y = frame_w / 2.0, frame_h / 2.0
            for d in detections:
                cx, cy = d.center
                idx = (1 if cx >= mid_x else 0) + (2 if cy >= mid_y else 0)
                quadrants[idx] += 1

            max_ratio = max(quadrants) / len(detections)
            if max_ratio > self.crowding_threshold:
                return AnomalyResult(
                    detected=True,
                    anomaly_type="crowding",
                    confidence=round(avg_conf, 2),
                    details=f"{max_ratio:.0%} of {len(detections)} objects in one zone",
                )

        # 2. Low activity / prolonged immobility check
        centers = sorted(d.center for d in detections)
        now = time.monotonic()
        if len(centers) == len(self._last_centers) and centers:
            max_shift = max(
                math.hypot(c1[0] - c2[0], c1[1] - c2[1])
                for c1, c2 in zip(centers, self._last_centers)
            )
            if max_shift < 12.0:
                if self._stationary_since is None:
                    self._stationary_since = now
                elif (now - self._stationary_since) >= self.inactivity_seconds:
                    self._stationary_since = now
                    return AnomalyResult(
                        detected=True,
                        anomaly_type="low_activity",
                        confidence=round(avg_conf, 2),
                        details=f"Objects stationary for >= {self.inactivity_seconds}s",
                    )
            else:
                self._stationary_since = None
        else:
            self._stationary_since = None

        self._last_centers = centers
        return AnomalyResult(detected=False)
