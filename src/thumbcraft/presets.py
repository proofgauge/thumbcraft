"""Preset definitions and demo copy for the six thumbnail archetypes."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Preset:
    name: str
    label: str
    description: str
    demo_title: str
    demo_subtitle: str = ""
    demo_badge: str = ""
    demo_extra: dict = field(default_factory=dict)
    accent: tuple[int, int, int] = (232, 184, 74)
    grade: str = "teal-orange"


PRESETS: dict[str, Preset] = {
    "docu-verdict": Preset(
        name="docu-verdict",
        label="Docu Verdict",
        description="Deep slate and crimson documentary split, bold condensed headline, gold badge.",
        demo_title="THE VERDICT\nTHEY BURIED",
        demo_subtitle="A 40-year cover-up, finally unsealed",
        demo_badge="Case File 07",
        accent=(226, 182, 84),
        grade="teal-orange",
    ),
    "versus-split": Preset(
        name="versus-split",
        label="Versus Split",
        description="Diagonal VS split with dual subjects, lightning energy seam and bold labels.",
        demo_title="HUMAN",
        demo_subtitle="MACHINE",
        demo_badge="VS",
        accent=(255, 196, 64),
        grade="vibrant-pop",
    ),
    "red-arrow-expose": Preset(
        name="red-arrow-expose",
        label="Red Arrow Expose",
        description="Investigative zoom callout, curved red arrow, circled focal area, impact stamp.",
        demo_title="WHAT THEY\nHID HERE",
        demo_subtitle="",
        demo_badge="EXPOSED",
        accent=(226, 34, 40),
        grade="teal-orange",
    ),
    "timeline-reveal": Preset(
        name="timeline-reveal",
        label="Timeline Reveal",
        description="Before/after era contrast with year badges and sepia-to-modern grade.",
        demo_title="100 YEARS\nAPART",
        demo_subtitle="",
        demo_badge="",
        demo_extra={"year_left": "1924", "year_right": "2024"},
        accent=(236, 196, 120),
        grade="archival-sepia",
    ),
    "minimal-authority": Preset(
        name="minimal-authority",
        label="Minimal Authority",
        description="Dark-studio editorial framing with a giant two-word hook and subtle rim glow.",
        demo_title="QUIET\nPOWER",
        demo_subtitle="The discipline nobody talks about",
        demo_badge="",
        accent=(214, 168, 92),
        grade="mono",
    ),
    "data-shock": Preset(
        name="data-shock",
        label="Data Shock",
        description="Big-number hero stat, mini sparkline accent and contrasting sub-label.",
        demo_title="-73%",
        demo_subtitle="OF SAVINGS GONE IN 18 MONTHS",
        demo_badge="DATA",
        accent=(255, 82, 72),
        grade="vibrant-pop",
    ),
}

PRESET_NAMES = tuple(PRESETS)


def get_preset(name: str) -> Preset:
    try:
        return PRESETS[name]
    except KeyError:
        raise ValueError(
            f"unknown preset {name!r}; choose from {', '.join(PRESET_NAMES)}"
        ) from None
