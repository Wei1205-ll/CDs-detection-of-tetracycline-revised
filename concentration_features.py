"""Shared feature calculations for offline and desktop concentration models."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Tuple

import numpy as np
import pandas as pd

from sample_metadata import parse_filename_metadata

FEATURE_NAMES_RAW: Tuple[str, ...] = (
    "ln_R",
    "ln_G",
    "ln_B",
    "ln_R_per_exp",
    "ln_G_per_exp",
    "ln_B_per_exp",
    "Ratio_RG",
    "Delta_RG",
    "Ratio_BG",
    "Delta_GB",
    "Var_G",
    "exposure_time",
    "ln_exposure",
)
FEATURE_NAMES_BG: Tuple[str, ...] = (
    "ln_R_sig",
    "ln_G_sig",
    "ln_B_sig",
    "ln_R_sig_per_exp",
    "ln_G_sig_per_exp",
    "ln_B_sig_per_exp",
    "Ratio_RG",
    "Delta_RG",
    "Ratio_BG",
    "Delta_GB",
    "Var_G",
    "exposure_time",
    "ln_exposure",
)
FEATURE_NAMES: Tuple[str, ...] = FEATURE_NAMES_RAW  # backward-compatibility alias
DEFAULT_G_MODE = "avg"  # default to averaged green response, per art.md.
_EPS = 1e-6
_CLIP_MIN = 0.1  # minimum signal after bg subtraction to avoid log of non-positive
_EXPOSURE_MIN = 1e-6
_DEFAULT_EXPOSURE_TIME = 1.0
_NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
_RAW_NAME_RE = re.compile(r"^.+-.+-([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)$")
_ROI_DISTRIBUTION_CHANNELS: Tuple[str, ...] = ("R", "G1", "G2", "B")
_GAUSS_MU_EXP_SCALE = 1000.0
_EXP_CLIP = 50.0


def extract_sample_metadata_from_name(name: str) -> Dict[str, Optional[float]]:
    """Resolve supported sample names with the historical numeric fallback."""
    parsed = parse_filename_metadata(name)
    if "concentration" in parsed:
        return {"concentration": parsed["concentration"], "exposure_time": parsed.get("exposure_time")}

    stem = Path(name).stem
    raw_match = _RAW_NAME_RE.fullmatch(stem)
    match = raw_match or _NUMBER_RE.search(stem)
    concentration = float(match.group(1 if raw_match else 0)) if match else None
    if concentration is not None and not np.isfinite(concentration):
        concentration = None
    return {"concentration": concentration, "exposure_time": None}


def extract_concentration_from_name(name: str) -> Optional[float]:
    """Return numeric concentration parsed from filename stem; None if parsing fails."""
    return extract_sample_metadata_from_name(name)["concentration"]


def extract_exposure_time_from_name(name: str) -> Optional[float]:
    """Return exposure time parsed from filename stem; None if parsing fails."""
    return extract_sample_metadata_from_name(name)["exposure_time"]


def feature_names(use_bg: bool) -> Tuple[str, ...]:
    """Return the active feature names based on background usage."""
    return FEATURE_NAMES_BG if use_bg else FEATURE_NAMES_RAW


def has_background_columns(df: pd.DataFrame, g_mode: str = DEFAULT_G_MODE) -> bool:
    required = {"roi_R_mean", "bg_R_mean", "roi_B_mean", "bg_B_mean", "roi_G1_mean", "bg_G1_mean"}
    if g_mode == "avg":
        required |= {"roi_G2_mean", "bg_G2_mean"}
    return required.issubset(set(df.columns))


def _select_green_mean(df: pd.DataFrame, g_mode: str) -> pd.Series:
    g1 = df["roi_G1_mean"]
    if g_mode == "avg" and "roi_G2_mean" in df.columns:
        g2 = df["roi_G2_mean"]
        return (g1 + g2) / 2.0
    return g1


def _select_green_var(df: pd.DataFrame, g_mode: str) -> pd.Series:
    if "roi_G1_var" not in df.columns:
        return pd.Series(0.0, index=df.index, dtype=float)
    g1_var = df["roi_G1_var"]
    if g_mode == "avg" and "roi_G2_var" in df.columns:
        g2_var = df["roi_G2_var"]
        return (g1_var + g2_var) / 2.0
    return g1_var


def _signal(
    roi: np.ndarray | float,
    bg: np.ndarray | float,
    clip_min: float,
    correction: Literal["subtract", "divide", "relative"] = "subtract",
) -> np.ndarray | np.floating:
    if correction == "subtract":
        signal = roi - bg
    elif correction == "divide":
        signal = roi / (bg + _EPS)
    elif correction == "relative":
        signal = (roi - bg) / (bg + _EPS)
    else:
        raise ValueError(f"Unsupported background correction: {correction}")
    return np.maximum(signal, clip_min)


def _numeric_series(df: pd.DataFrame, column: str) -> pd.Series:
    values = pd.to_numeric(df[column], errors="coerce").astype(float)
    return values.replace([np.inf, -np.inf], np.nan)


def _add_roi_distribution_transform_features(features: pd.DataFrame, df: pd.DataFrame) -> None:
    """Append transformed ROI distribution parameters from roi_detailed_statistics.csv."""
    for channel in _ROI_DISTRIBUTION_CHANNELS:
        gauss_mu_col = f"roi_{channel}_gauss_mu"
        if gauss_mu_col in df.columns:
            gauss_mu = _numeric_series(df, gauss_mu_col)
            features[f"exp_roi_{channel}_gauss_mu"] = np.exp(
                np.clip(gauss_mu.to_numpy() / _GAUSS_MU_EXP_SCALE, -_EXP_CLIP, _EXP_CLIP)
            )

        shape_col = f"roi_{channel}_gauss_shape"
        shape_feature_name = f"log_roi_{channel}_gauss_shape"
        if shape_col not in df.columns:
            shape_col = f"roi_{channel}_gamma_shape"
            shape_feature_name = f"log_roi_{channel}_gamma_shape"
        if shape_col in df.columns:
            shape = _numeric_series(df, shape_col)
            features[shape_feature_name] = np.log(np.maximum(shape.to_numpy(), _EPS))

        gamma_scale_col = f"roi_{channel}_gamma_scale"
        if gamma_scale_col in df.columns:
            gamma_scale = _numeric_series(df, gamma_scale_col)
            features[f"sqrt_roi_{channel}_gamma_scale"] = np.sqrt(np.maximum(gamma_scale.to_numpy(), 0.0))


def resolve_exposure_time_series(df: pd.DataFrame) -> np.ndarray:
    """Resolve exposure time, assuming a constant exposure when metadata is missing."""
    exposure = pd.Series(np.nan, index=df.index, dtype=float)

    if "exposure_time" in df.columns:
        exposure = pd.to_numeric(df["exposure_time"], errors="coerce").astype(float)

    if "filename" in df.columns:
        parsed = df["filename"].apply(extract_exposure_time_from_name)
        parsed_series = pd.to_numeric(parsed, errors="coerce").astype(float)
        exposure = exposure.fillna(parsed_series)

    exposure_values = exposure.to_numpy(dtype=float, copy=True)
    valid_mask = np.isfinite(exposure_values) & (exposure_values > 0.0)
    missing_mask = ~valid_mask
    if np.any(missing_mask):
        fallback = exposure_values[valid_mask][0] if np.any(valid_mask) else _DEFAULT_EXPOSURE_TIME
        exposure_values[missing_mask] = fallback

    return np.maximum(exposure_values, _EXPOSURE_MIN)


def build_feature_frame(
    df: pd.DataFrame,
    g_mode: str = DEFAULT_G_MODE,
    *,
    use_bg: bool = False,
    clip_min: float = _CLIP_MIN,
    bg_correction: Literal["subtract", "divide", "relative"] = "subtract",
    column_order: Tuple[str, ...] | None = None,
) -> pd.DataFrame:
    """Compute features from an ROI table, with an optional ordered subset of core columns."""
    base_missing = [col for col in ["roi_R_mean", "roi_G1_mean", "roi_B_mean"] if col not in df.columns]
    if base_missing:
        raise ValueError(f"Missing required columns for feature build: {base_missing}")

    if use_bg:
        bg_required = ["bg_R_mean", "bg_B_mean", "bg_G1_mean"]
        if g_mode == "avg":
            bg_required += ["bg_G2_mean"]
        bg_missing = [col for col in bg_required if col not in df.columns]
        if bg_missing:
            raise ValueError(f"Background mode requested but CSV missing columns: {bg_missing}")

        r_sig = _signal(df["roi_R_mean"].to_numpy(), df["bg_R_mean"].to_numpy(), clip_min, bg_correction)
        b_sig = _signal(df["roi_B_mean"].to_numpy(), df["bg_B_mean"].to_numpy(), clip_min, bg_correction)
        if g_mode == "avg" and "roi_G2_mean" in df.columns:
            g_sig = (
                _signal(df["roi_G1_mean"].to_numpy(), df["bg_G1_mean"].to_numpy(), clip_min, bg_correction)
                + _signal(df["roi_G2_mean"].to_numpy(), df["bg_G2_mean"].to_numpy(), clip_min, bg_correction)
            ) / 2.0
        else:
            g_sig = _signal(df["roi_G1_mean"].to_numpy(), df["bg_G1_mean"].to_numpy(), clip_min, bg_correction)
    else:
        r_sig = df["roi_R_mean"].to_numpy()
        b_sig = df["roi_B_mean"].to_numpy()
        g_sig = _select_green_mean(df, g_mode).to_numpy()

    features = pd.DataFrame(
        _feature_columns(
            r_sig, g_sig, b_sig, _select_green_var(df, g_mode).to_numpy(),
            resolve_exposure_time_series(df), use_bg,
        )
    )
    if column_order is not None:
        features = features.loc[:, list(column_order)]
    _add_roi_distribution_transform_features(features, df)
    return features


def _feature_columns(r_sig, g_sig, b_sig, g_var, exposure, use_bg):
    """Calculate the same named features for arrays and individual records."""
    ln_exposure = np.log(exposure + _EPS)
    r_sig_per_exp = r_sig / exposure
    g_sig_per_exp = g_sig / exposure
    b_sig_per_exp = b_sig / exposure
    rgb_sum = np.maximum(r_sig + g_sig + b_sig, _EPS)
    rg_sum = np.maximum(r_sig + g_sig, _EPS)
    rb_sum = np.maximum(r_sig + b_sig, _EPS)
    gb_sum = np.maximum(g_sig + b_sig, _EPS)

    return {
        "R_sig" if use_bg else "R": r_sig,
        "G_sig" if use_bg else "G": g_sig,
        "B_sig" if use_bg else "B": b_sig,
        "RGB_sum": rgb_sum,
        "R_chroma": r_sig / rgb_sum,
        "G_chroma": g_sig / rgb_sum,
        "B_chroma": b_sig / rgb_sum,
        "ln_R_sig" if use_bg else "ln_R": np.log(r_sig + _EPS),
        "ln_G_sig" if use_bg else "ln_G": np.log(g_sig + _EPS),
        "ln_B_sig" if use_bg else "ln_B": np.log(b_sig + _EPS),
        "ln_RGB_sum": np.log(rgb_sum + _EPS),
        "ln_RG_sum": np.log(rg_sum + _EPS),
        "ln_RB_sum": np.log(rb_sum + _EPS),
        "ln_GB_sum": np.log(gb_sum + _EPS),
        "ln_R_sig_per_exp" if use_bg else "ln_R_per_exp": np.log(r_sig_per_exp + _EPS),
        "ln_G_sig_per_exp" if use_bg else "ln_G_per_exp": np.log(g_sig_per_exp + _EPS),
        "ln_B_sig_per_exp" if use_bg else "ln_B_per_exp": np.log(b_sig_per_exp + _EPS),
        "ln_R_over_G": np.log(r_sig + _EPS) - np.log(g_sig + _EPS),
        "ln_B_over_G": np.log(b_sig + _EPS) - np.log(g_sig + _EPS),
        "ln_RG_over_GB": np.log(rg_sum + _EPS) - np.log(gb_sum + _EPS),
        "ln_RB_over_GB": np.log(rb_sum + _EPS) - np.log(gb_sum + _EPS),
        "Ratio_RG": r_sig / (g_sig + _EPS),
        "Delta_RG": (g_sig - r_sig) / (g_sig + r_sig + _EPS),
        "Ratio_BG": b_sig / (g_sig + _EPS),
        "Ratio_RB": r_sig / (b_sig + _EPS),
        "Delta_RB": (b_sig - r_sig) / (b_sig + r_sig + _EPS),
        "Delta_GB": (b_sig - g_sig) / (b_sig + g_sig + _EPS),
        "Var_G": g_var,
        "exposure_time": exposure,
        "ln_exposure": ln_exposure,
    }



def build_feature_vector(
    r: float,
    g1: float,
    b: float,
    *,
    var_g1: float,
    bg_r: float = 0.0,
    bg_g1: float = 0.0,
    bg_b: float = 0.0,
    g2: Optional[float] = None,
    bg_g2: float = 0.0,
    var_g2: Optional[float] = None,
    exposure_time: float = 1.0,
    g_mode: str = DEFAULT_G_MODE,
    use_bg: bool = False,
    clip_min: float = _CLIP_MIN,
    bg_correction: Literal["subtract", "divide", "relative"] = "subtract",
) -> np.ndarray:
    """Return the original 13-feature vector in model input order."""
    if use_bg:
        r = _signal(r, bg_r, clip_min, bg_correction)
        b = _signal(b, bg_b, clip_min, bg_correction)
        g1 = _signal(g1, bg_g1, clip_min, bg_correction)
        if g_mode == "avg" and g2 is not None:
            g2 = _signal(g2, bg_g2, clip_min, bg_correction)

    if g_mode == "avg" and g2 is not None:
        green = (g1 + g2) / 2.0
        variance = (var_g1 + (var_g2 or var_g1)) / 2.0
    else:
        green = g1
        variance = var_g1

    exposure = max(float(exposure_time), _EXPOSURE_MIN)
    columns = _feature_columns(r, green, b, variance, exposure, use_bg)
    return np.array([[columns[name] for name in feature_names(use_bg)]], dtype=float)


def build_feature_dict(
    record: Dict[str, Any], *, g_mode: str, use_bg: bool, bg_correction: str,
) -> Dict[str, float]:
    """Build named desktop features from a single ROI record."""
    exposure = max(float(record.get("exposure_time") or _DEFAULT_EXPOSURE_TIME), _EXPOSURE_MIN)
    channels = ("R", "G1", "G2", "B")
    raw = [float(record[f"roi_{name}_mean"]) for name in channels]
    if use_bg:
        if bg_correction not in {"divide", "relative"}:
            bg_correction = "subtract"
        r, g1, g2, b = (
            _signal(value, float(record[f"bg_{name}_mean"]), _CLIP_MIN, bg_correction)
            for name, value in zip(channels, raw)
        )
    else:
        r, g1, g2, b = (max(value, _CLIP_MIN) for value in raw)

    green = g1
    variance = float(record.get("roi_G1_var", 0.0))
    if g_mode == "avg":
        green = (g1 + g2) / 2.0
        variance = (variance + float(record.get("roi_G2_var", 0.0))) / 2.0

    columns = _feature_columns(r, green, b, variance, exposure, use_bg)
    columns.update(R_sig=r, G1_sig=g1, G2_sig=g2, G_sig=green, B_sig=b)
    return {name: float(value) for name, value in columns.items()}
