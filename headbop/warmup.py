"""Populate the native audio cache at image build time using synthetic media."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from .audio import SAMPLE_RATE, analyze_audio


def main():
    rate = SAMPLE_RATE
    samples = np.zeros(10 * rate, dtype=np.float32)
    length = round(0.035 * rate)
    decay = np.exp(-np.arange(length) / (rate * 0.008))
    for index, instant in enumerate(np.arange(0.5, 9.5, 0.5)):
        start = round(instant * rate)
        pulse = np.random.default_rng(index).normal(size=length) * decay
        samples[start:start + length] = (0.5 * pulse).astype(np.float32)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "warmup.wav"
        sf.write(path, samples, rate, subtype="PCM_16")
        result = analyze_audio(path)
    if not 110 <= result["bpm"] <= 130 or len(result["beats"]) < 8:
        raise RuntimeError("Audio warmup failed to detect the synthetic beat")
    print("Headbop audio cache warmed successfully", flush=True)


if __name__ == "__main__":
    main()
