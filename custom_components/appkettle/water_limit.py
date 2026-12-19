# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Stable water level for the boil water limit (FR-INT-031, SR-015).

Right after the kettle is placed the base reports transients for a few
seconds while the water settles; afterwards raw readings jitter by about
ten. A level is only trusted once readings covering at least
``STABLE_WINDOW_S`` stay within ``STABLE_SPREAD_RAW``; the stable value is
the median of that window. Raw levels are used so the limit works without a
volume calibration and is not shifted by recalibrating. It is kept until a
new stable window, a reading that differs from it by more than the spread,
or a reset.
"""

from __future__ import annotations

from collections import deque
from statistics import median_low
from typing import Final

STABLE_WINDOW_S: Final = 5.0
STABLE_SPREAD_RAW: Final = 20


class StableLevelTracker:
    """Derive a settled raw level from timestamped readings."""

    def __init__(
        self, window_s: float = STABLE_WINDOW_S, spread_raw: int = STABLE_SPREAD_RAW
    ) -> None:
        """Start without a stable level."""
        self._window_s = window_s
        self._spread_raw = spread_raw
        self._samples: deque[tuple[float, int]] = deque()
        self.stable_raw: int | None = None

    def reset(self) -> None:
        """Forget all readings, e.g. when the kettle is lifted or disconnected."""
        self._samples.clear()
        self.stable_raw = None

    def add(self, now: float, level_raw: int | None) -> int | None:
        """Record one reading and return the current stable level."""
        if level_raw is None:
            self.reset()
            return None
        self._samples.append((now, level_raw))
        boundary = now - self._window_s
        # Keep the newest sample at or before the boundary: it was still the
        # reported value when the window started (status is pushed, not sampled).
        while len(self._samples) > 1 and self._samples[1][0] <= boundary:
            self._samples.popleft()
        if self.stable_raw is not None and abs(level_raw - self.stable_raw) > self._spread_raw:
            # Water added or removed on the base: measure again before trusting it.
            self.stable_raw = None
        if self._samples[0][0] > boundary:
            return self.stable_raw
        values = [value for _, value in self._samples]
        if max(values) - min(values) <= self._spread_raw:
            self.stable_raw = median_low(values)
        return self.stable_raw
