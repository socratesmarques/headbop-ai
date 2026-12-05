from headbop.presets import recommended_settings
from headbop.settings import Settings


def test_fast_audio_uses_more_restrained_motion():
    source = {"bpm": 110, "rhythm_confidence": 0.8, "intensity": [0.8, 1, 0.5]}
    normal = recommended_settings(source)
    fast = recommended_settings({**source, "bpm": 190})
    assert fast["intensity"] < normal["intensity"]
    assert fast["bpm"] == 190 and normal["bpm"] == 110
    assert source["bpm"] == 110


def test_presets_are_distinct_bounded_and_deterministic():
    source = {"bpm": 120, "rhythm_confidence": 0.2, "intensity": [0.5]}
    presets = [recommended_settings(source, "subject", motion) for motion in ("auto", "smooth", "hard", "velocity")]
    for settings in presets:
        assert Settings(**settings).engine == "v2"
        assert settings == recommended_settings(source, "subject", settings["motion"])
        assert settings["mode"] == "subject"
    assert presets[1]["intensity"] < presets[2]["intensity"]
    assert presets[1]["easing"] == "ease-in-out"
    assert presets[3]["squash"] > presets[2]["squash"]
