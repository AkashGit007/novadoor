import importlib.util
from pathlib import Path

import pytest

from robot.config import SpeakerConfig
from robot.speaker import CommandSpeaker

_spec = importlib.util.spec_from_file_location("download_piper_voice", Path(__file__).resolve().parent.parent / "scripts" / "download_piper_voice.py")
dl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dl)


def test_voice_urls_follow_the_piper_layout():
    onnx, meta = dl.voice_urls("en_GB-alan-medium")
    assert onnx.endswith("/en/en_GB/alan/medium/en_GB-alan-medium.onnx")
    assert meta == onnx + ".json"


@pytest.mark.parametrize("bad", ["", "alan", "../etc/passwd", "en_GB-alan", "en_GB-alan-medium/../x"])
def test_bad_voice_names_are_refused(bad):
    with pytest.raises(ValueError):
        dl.voice_urls(bad)


def test_piper_failure_falls_back_to_espeak():
    calls = []

    def runner(cmd, stdin, t):
        calls.append(cmd[0])
        if cmd[0] == "piper":
            raise FileNotFoundError("piper")

    CommandSpeaker(SpeakerConfig(engine="piper"), runner=runner).say("Hello")
    assert calls == ["piper", "espeak-ng"]


def test_no_fallback_when_switched_off_and_nothing_crashes():
    calls = []

    def runner(cmd, stdin, t):
        calls.append(cmd[0])
        raise FileNotFoundError(cmd[0])

    CommandSpeaker(SpeakerConfig(engine="piper", fallback_to_espeak=False), runner=runner).say("Hello")
    assert calls == ["piper"]


def test_piper_uses_the_chosen_audio_device():
    calls = []
    CommandSpeaker(SpeakerConfig(engine="piper", audio_device="plughw:CARD=Device,DEV=0"),
                   runner=lambda cmd, stdin, t: calls.append(cmd)).say("Hello")
    assert calls[1][:4] == ["aplay", "-q", "-D", "plughw:CARD=Device,DEV=0"]


def test_default_audio_device_adds_no_flag():
    calls = []
    CommandSpeaker(SpeakerConfig(engine="piper"), runner=lambda cmd, stdin, t: calls.append(cmd)).say("Hello")
    assert "-D" not in calls[1]
