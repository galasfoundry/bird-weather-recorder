"""Array layout. Positions are never hard-coded in the direction solver."""

from __future__ import annotations

from pathlib import Path

from bwr_server.doa import square_positions


def load_layout(path: Path | None):
    spacing_m = 0.18
    heading_offset_deg = 0.0
    if path is not None and Path(path).is_file():
        for raw in Path(path).read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            key = key.strip()
            if key == "spacing_m":
                spacing_m = float(value.strip())
            elif key == "heading_offset_deg":
                heading_offset_deg = float(value.strip())
    return square_positions(spacing_m), heading_offset_deg, spacing_m
