"""Filename metadata shared by ROI extraction and model selection."""

import math
import re
from pathlib import Path


RAW_NAME_RE = re.compile(
    r"(?P<sample>.+)-(?P<batch>\d+)-(?P<concentration>[-+]?\d+(?:\.\d+)?)"
)


def parse_filename_metadata(filename: str | Path) -> dict[str, float]:
    """Read concentration and optional exposure time from a sample filename."""
    stem = Path(filename).stem
    sample = RAW_NAME_RE.fullmatch(stem)
    if sample:
        concentration = float(sample.group("concentration"))
        return {"concentration": concentration} if math.isfinite(concentration) else {}

    for separator in ("_", "."):
        concentration_text, found, exposure_text = stem.rpartition(separator)
        if not found:
            continue
        try:
            concentration = float(concentration_text)
            exposure = float(exposure_text)
        except ValueError:
            continue
        if not (math.isfinite(concentration) and math.isfinite(exposure)):
            continue
        # In the legacy dot format, a suffix below 100 is part of the decimal.
        if separator == "." and exposure < 100:
            continue
        return {"concentration": concentration, "exposure_time": exposure}

    try:
        concentration = float(stem)
    except ValueError:
        return {}
    return {"concentration": concentration} if math.isfinite(concentration) else {}
