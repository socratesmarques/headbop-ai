"""Rebuild the public, silent landing sample with Headbop's v2 renderer.

The bundled stock photo has separate terms: see docs/ASSET_CREDITS.md.
No production session, payment, database or quota is used by this offline build.
"""
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import soundfile as sf

from headbop.animation import generate_motion
from headbop.renderer import render_video
from headbop.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


def main():
    duration, sample_rate = 6, 22050
    settings = Settings(bpm=120, motion="smooth", intensity=0.65, squash=0,
                        resolution=720, mode="whole")
    beats = np.arange(0, duration, 0.5).tolist()
    analysis = {"bpm": 120, "beats": beats, "intensity": [0.8] * len(beats),
                "rhythm_confidence": 1}
    # An original synthetic pulse supplies the offline render's audio input.
    # The public sample intentionally has no audio track.
    samples = np.zeros(duration * sample_rate)
    time = np.arange(int(0.12 * sample_rate)) / sample_rate
    pulse = 0.3 * np.sin(2 * np.pi * 75 * time) * np.exp(-time * 40)
    for beat in beats:
        start = int(beat * sample_rate)
        samples[start:start + len(pulse)] += pulse
    with tempfile.TemporaryDirectory(prefix="headbop-landing-") as folder:
        directory = Path(folder)
        audio, rendered = directory / "pulse.wav", directory / "sample.mp4"
        sf.write(audio, samples, sample_rate)
        render_video(ROOT / "headbop/static/demo-photo.jpg", None, audio, rendered,
                     generate_motion(duration, analysis, settings), duration, "whole",
                     settings=settings.model_dump())
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(rendered),
                        "-c:v", "copy", "-an", "-movflags", "+faststart",
                        str(ROOT / "headbop/static/demo-motion.mp4")], check=True)
    print("Built six-second silent v2 sample.")


if __name__ == "__main__":
    main()
