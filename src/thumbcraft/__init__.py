"""thumbcraft: YouTube thumbnail compositor and CTR layout studio."""

from .analyze import AnalysisReport, analyze, mobile_preview, safe_zone_overlay
from .presets import PRESET_NAMES, PRESETS, get_preset
from .render import RenderResult, render, save_image
from .sheet import build_proof_sheet, write_proof_sheet
from .subjects import synthetic_scene, synthetic_subject

__version__ = "1.0.0"

__all__ = [
    "AnalysisReport",
    "PRESETS",
    "PRESET_NAMES",
    "RenderResult",
    "__version__",
    "analyze",
    "build_proof_sheet",
    "get_preset",
    "mobile_preview",
    "render",
    "safe_zone_overlay",
    "save_image",
    "synthetic_scene",
    "synthetic_subject",
    "write_proof_sheet",
]
