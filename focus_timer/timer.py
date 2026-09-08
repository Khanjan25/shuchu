from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import time


@dataclass(frozen=True)
class CheckpointDue:
    active_second: float
    rating_due: bool


class ActiveTimer:
    """Repeating timer driven by monotonic active time."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.running = False
        self.paused = False
        self.auto_paused = False
        self.interval_seconds = 30 * 60
        self.pending_interval_seconds: int | None = None
        self.rating_seconds = 90 * 60
        self.accumulated_active = 0.0
        self.anchor = 0.0
        self.next_checkpoint = float(self.interval_seconds)
        self.next_rating = float(self.rating_seconds)
        self.mode = 'timer'
        self.mode_started = 0.0

    @property
    def active_elapsed(self) -> float:
        if not self.running:
            return self.accumulated_active
        if self.paused:
            return self.accumulated_active
        return self.accumulated_active + max(0.0, self.clock() - self.anchor)

    @property
    def remaining(self) -> int:
        if self.mode == 'stopwatch':
            return max(0, int(self.active_elapsed - self.mode_started)) if self.running else 0
        if not self.running:
            return self.interval_seconds
        return max(0, int(round(self.next_checkpoint - self.active_elapsed)))

    def start(self, interval_seconds: int, rating_seconds: int) -> None:
        self.interval_seconds = int(interval_seconds)
        self.rating_seconds = int(rating_seconds)
        self.pending_interval_seconds = None
        self.accumulated_active = 0.0
        self.anchor = self.clock()
        self.next_checkpoint = float(self.interval_seconds)
        self.next_rating = float(self.rating_seconds)
        self.running = True
        self.paused = False
        self.auto_paused = False

    def stop(self) -> None:
        if self.running and not self.paused:
            self.accumulated_active = self.active_elapsed
        self.running = False
        self.paused = False
        self.auto_paused = False

    def pause(self, automatic: bool = False) -> bool:
        if not self.running or self.paused:
            return False
        self.accumulated_active = self.active_elapsed
        self.paused = True
        self.auto_paused = automatic
        return True

    def resume(self, automatic_only: bool = False) -> bool:
        if not self.running or not self.paused:
            return False
        if automatic_only and not self.auto_paused:
            return False
        self.anchor = self.clock()
        self.paused = False
        self.auto_paused = False
        return True

    def set_interval(self, seconds: int) -> None:
        seconds = int(seconds)
        if self.running:
            self.pending_interval_seconds = seconds
        else:
            self.interval_seconds = seconds
            self.next_checkpoint = float(seconds)

    def set_rating_cadence(self, seconds: int) -> None:
        seconds = int(seconds)
        self.rating_seconds = seconds
        if self.running:
            elapsed = self.active_elapsed
            self.next_rating = elapsed + seconds
        else:
            self.next_rating = float(seconds)

    def tick(self) -> list[CheckpointDue]:
        if not self.running or self.paused or self.mode == 'stopwatch':
            return []
        elapsed = self.active_elapsed
        due: list[CheckpointDue] = []
        while elapsed >= self.next_checkpoint:
            rating_due = self.next_checkpoint >= self.next_rating
            if rating_due:
                while self.next_rating <= self.next_checkpoint:
                    self.next_rating += self.rating_seconds
            due.append(CheckpointDue(self.next_checkpoint, rating_due))
            if self.pending_interval_seconds is not None:
                self.interval_seconds = self.pending_interval_seconds
                self.pending_interval_seconds = None
            self.next_checkpoint += self.interval_seconds
        return due

    def set_mode(self, mode: str, reset: bool = False) -> None:
        if mode not in ('timer', 'stopwatch'):
            raise ValueError('Choose timer or stopwatch')
        changed = mode != self.mode
        self.mode = mode
        if changed or reset:
            self.mode_started = self.active_elapsed
            if self.pending_interval_seconds is not None:
                self.interval_seconds = self.pending_interval_seconds
                self.pending_interval_seconds = None
            self.next_checkpoint = self.active_elapsed + self.interval_seconds
