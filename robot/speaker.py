"""Text to speech (espeak-ng / Piper on the Pi, Windows voice on a laptop). Blocking on purpose: the robot never listens while it talks (it would hear itself)."""
from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

from .config import SpeakerConfig

logger = logging.getLogger(__name__)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_CHARS = 240


def clean_text(text: str) -> str:
    """Spoken text comes partly from microphone transcripts: strip control characters and cap the length."""
    return _CONTROL.sub(" ", text).strip()[:MAX_CHARS]


class Speaker(ABC):
    @abstractmethod
    def say(self, text: str) -> None:
        """Speak and return when finished."""


class ConsoleSpeaker(Speaker):
    """Prints instead of speaking (laptop testing)."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def say(self, text: str) -> None:
        text = clean_text(text)
        self.said.append(text)
        print(f"ROBOT: {text}")


Runner = Callable[[list[str], bytes | None, float], None]


def _run(cmd: list[str], stdin: bytes | None, timeout_s: float) -> None:
    subprocess.run(cmd, input=stdin, timeout=timeout_s, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class CommandSpeaker(Speaker):
    """espeak-ng (simple, robotic) or Piper (natural) through their command-line programs. No Python packages needed."""

    def __init__(self, cfg: SpeakerConfig, runner: Runner = _run) -> None:
        self._cfg = cfg
        self._run = runner

    def say(self, text: str) -> None:
        text = clean_text(text)
        if not text:
            return
        logger.info("ROBOT SAYS: %s", text)          # always visible in the log, even when the speaker is silent
        try:
            if self._cfg.engine == "espeak":
                self._espeak(text)
            elif self._cfg.engine == "windows":
                # Windows built-in voice (laptop testing). Text arrives on stdin, as UTF-8.
                script = ("[Console]::InputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
                          "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Speak([Console]::In.ReadToEnd())")
                self._run(["powershell", "-NoProfile", "-Command", script], text.encode("utf-8"), self._cfg.speech_timeout_s)
            else:
                self._piper(text)
        except (OSError, subprocess.SubprocessError):
            logger.exception("SPEECH_FAILED engine=%s (is it installed? see deploy/pi/ROBOT.md)", self._cfg.engine)

    def _espeak(self, text: str) -> None:
        # text goes through stdin, never on the command line (a name starting with "-" is not an option)
        self._run(["espeak-ng", "-v", self._cfg.voice, "-s", str(self._cfg.rate), "--stdin"],
                  text.encode("utf-8"), self._cfg.speech_timeout_s)

    def _piper(self, text: str) -> None:
        try:
            with tempfile.TemporaryDirectory() as d:
                wav = str(Path(d) / "say.wav")
                self._run(["piper", "--model", self._cfg.piper_model, "--output_file", wav],
                          text.encode("utf-8"), self._cfg.speech_timeout_s)
                play = ["aplay", "-q"] + (["-D", self._cfg.audio_device] if self._cfg.audio_device else []) + [wav]
                self._run(play, None, self._cfg.speech_timeout_s)
        except (OSError, subprocess.SubprocessError):
            if not self._cfg.fallback_to_espeak:
                raise
            logger.exception("PIPER_FAILED, speaking with espeak-ng instead (model %s, run scripts/download_piper_voice.py)",
                             self._cfg.piper_model)
            self._espeak(text)


def create_speaker(cfg: SpeakerConfig) -> Speaker:
    return ConsoleSpeaker() if cfg.engine == "console" else CommandSpeaker(cfg)
