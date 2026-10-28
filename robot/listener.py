"""Speech to text. Offline (Vosk) so visitors' voices never leave the robot."""
from __future__ import annotations

import json
import logging
import subprocess
import time
from abc import ABC, abstractmethod
from pathlib import Path

from .config import ListenerConfig

logger = logging.getLogger(__name__)


class Listener(ABC):
    @abstractmethod
    def listen(self, timeout_s: float) -> str | None:
        """Return what was said (plain text) or None if nothing was understood in time."""


class TypedListener(Listener):
    """Keyboard instead of microphone (laptop testing, or a fallback on the robot's screen)."""

    def listen(self, timeout_s: float) -> str | None:
        try:
            text = input("YOU > ").strip()
        except EOFError:
            return None
        return text or None


class ScriptedListener(Listener):
    """Returns prepared answers in order (None = silence). For tests."""

    def __init__(self, answers: list[str | None]) -> None:
        self._answers = list(answers)

    def listen(self, timeout_s: float) -> str | None:
        return self._answers.pop(0) if self._answers else None


class VoskListener(Listener):
    """Records from the microphone with arecord and recognises speech with a Vosk model.

    UNTESTED on real hardware by the author. Needs: pip install vosk, apt install alsa-utils,
    and the model from scripts/download_vosk_model.py.
    """
    CHUNK_BYTES = 4000      # 0.125 s of 16 kHz 16-bit mono audio

    def __init__(self, cfg: ListenerConfig) -> None:
        self._cfg = cfg
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from vosk import Model, SetLogLevel
            except ImportError as exc:
                raise RuntimeError("vosk is not installed. Run: .venv/bin/python -m pip install -r requirements-robot.txt") from exc
            if not Path(self._cfg.vosk_model_path).is_dir():
                raise FileNotFoundError(f"Vosk model not found: {self._cfg.vosk_model_path}. "
                                        "Run: .venv/bin/python scripts/download_vosk_model.py")
            SetLogLevel(-1)
            self._model = Model(self._cfg.vosk_model_path)
        return self._model

    def listen(self, timeout_s: float) -> str | None:
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(self._load(), 16000)
        cmd = ["arecord", "-q", "-D", self._cfg.mic_device, "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            logger.exception("MIC_FAILED (is alsa-utils installed?)")
            return None
        deadline = time.monotonic() + timeout_s
        try:
            while time.monotonic() < deadline:
                chunk = proc.stdout.read(self.CHUNK_BYTES)
                if not chunk:
                    break
                if rec.AcceptWaveform(chunk):                 # Vosk decided the sentence is finished
                    text = json.loads(rec.Result()).get("text", "").strip()
                    if text:
                        return text
            return json.loads(rec.FinalResult()).get("text", "").strip() or None
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


def create_listener(cfg: ListenerConfig) -> Listener:
    return TypedListener() if cfg.engine == "typed" else VoskListener(cfg)
