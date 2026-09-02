"""Lossless capture, normalized events, projections, and replay helpers."""

from .events import TrajectoryRecorder, read_trajectory, summarize_trajectory

__all__ = ["TrajectoryRecorder", "read_trajectory", "summarize_trajectory"]
