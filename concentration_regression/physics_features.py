"""Feature API for the regression entry points."""

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from concentration_features import (  # noqa: E402,F401
    DEFAULT_G_MODE,
    FEATURE_NAMES,
    FEATURE_NAMES_BG,
    FEATURE_NAMES_RAW,
    build_feature_vector,
    extract_concentration_from_name,
    extract_exposure_time_from_name,
    extract_sample_metadata_from_name,
    feature_names,
    has_background_columns,
    resolve_exposure_time_series,
    build_feature_frame,
)
