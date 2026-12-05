"""Conservative audio-informed presets; explicit edits and imported XML remain intact."""
from .settings import Settings


def recommended_settings(analysis, mode="whole", motion="auto"):
    confidence = float(analysis.get("rhythm_confidence", 0))
    bpm = float(analysis["bpm"])
    energies = analysis.get("intensity", [])
    energy = sum(energies) / max(1, len(energies))
    # Fast/dense audio needs smaller gestures, uncertain grids softer transitions.
    gain = (0.75 + 0.2 * energy) * (0.85 if bpm > 160 else 1)
    presets = {
        "auto": (gain, 0.95 if confidence < 0.4 else 1.0, "natural", 0.18),
        "smooth": (gain * 0.8, 0.85, "ease-in-out", 0.12),
        "hard": (min(1.1, gain * 1.15), 1.15, "natural", 0.1),
        "velocity": (gain, 1.05, "natural", 0.22),
    }
    intensity, speed, easing, squash = presets[motion]
    return Settings(bpm=bpm, mode=mode, motion=motion, engine="v2", intensity=round(intensity, 2),
                    speed=speed, easing=easing, squash=squash).model_dump()
