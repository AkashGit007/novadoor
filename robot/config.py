"""Robot settings, loaded from config/robot.yaml (optional: every value has a default)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class SpeakerConfig(BaseModel):
    engine: Literal["espeak", "piper", "windows", "console"] = "espeak"
    voice: str = "en-gb"                                   # espeak-ng voice
    rate: int = Field(default=150, ge=80, le=300)          # espeak-ng words per minute
    piper_model: str = "models/piper/en_GB-alan-medium.onnx"
    speech_timeout_s: float = Field(default=20.0, gt=0)    # a hung speech engine must never freeze the robot
    fallback_to_espeak: bool = True                        # Piper missing or failing: speak with espeak-ng instead of staying silent
    audio_device: str = ""                                 # Piper only: ALSA output for aplay, e.g. plughw:CARD=Device,DEV=0 (empty = system default)


class ListenerConfig(BaseModel):
    engine: Literal["vosk", "typed"] = "vosk"
    vosk_model_path: str = "models/vosk-model-small-en-in-0.4"
    mic_device: str = "default"                            # ALSA device name; see: arecord -L
    answer_timeout_s: float = Field(default=8.0, gt=0)     # wait this long for an answer
    retries: int = Field(default=1, ge=0, le=3)            # extra "could you repeat that" attempts per question
    pause_after_speaking_s: float = Field(default=0.4, ge=0)   # let the room echo die before listening


class PolicyConfig(BaseModel):
    greet_cooldown_s: float = Field(default=120.0, ge=0)   # same person + same direction: speak at most this often
    goodbye: bool = True                                   # say goodbye on OUT events
    max_event_age_s: float = Field(default=30.0, gt=0)     # older events are not spoken (late delivery, restart)
    visitor_cooldown_s: float = Field(default=60.0, ge=0)  # after a visitor conversation, ignore new unknowns this long


class GreetingConfig(BaseModel):
    varied: bool = True                                    # False = the old single fixed sentences
    mention_hours: bool = True                             # on leaving: "you were in for 6 hours 20 minutes today"
    early_before_hour: int = Field(default=8, ge=0, le=23)  # arrivals before this hour may get an "early start" line
    state_path: str = "data/greeter_state.json"            # remembers today's hours across a robot restart (no biometric data)


class ScreenConfig(BaseModel):
    enabled: bool = False                                  # True = show what the robot says on a screen (browser at http://127.0.0.1:<port>)
    port: int = Field(default=8765, ge=1024, le=65535)
    title: str = "Welcome"                                 # shown under the clock when the robot is idle, e.g. your company name
    show_for_s: float = Field(default=12.0, gt=0)          # how long a sentence stays on screen
    state_path: str = "data/robot_screen.json"
    typed_window_s: float = Field(default=20.0, gt=0)      # how long the typing box stays open when the robot asks a question


class RobotConfig(BaseModel):
    events_path: str = "data/events.jsonl"
    visitors_path: str = "data/visitors.jsonl"
    enrollment_dir: str = "data/enrollment"
    timezone: str = "Asia/Kolkata"
    # code -> how to SAY the name, e.g. E001: "Aakash" (spelling of a name is not always how it sounds)
    spoken_names: dict[str, str] = Field(default_factory=dict)
    # said to visitors at the end of the conversation. Only promise what really happens (nobody is notified automatically yet).
    handoff: str = "Please wait here, someone will be with you shortly."
    # True ONLY if the backend has HOST_NOTIFY_WEBHOOK_URL set: then the robot tells a visitor "I am letting <host> know".
    host_notified: bool = False
    speaker: SpeakerConfig = SpeakerConfig()
    listener: ListenerConfig = ListenerConfig()
    policy: PolicyConfig = PolicyConfig()
    greetings: GreetingConfig = GreetingConfig()
    screen: ScreenConfig = ScreenConfig()


def load_robot_config(path: str | Path | None = None) -> RobotConfig:
    p = Path(path or os.getenv("ROBOT_CONFIG_PATH", "config/robot.yaml"))
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {} if p.is_file() else {}
    raw.setdefault("timezone", os.getenv("OFFICE_TIMEZONE", "Asia/Kolkata"))
    return RobotConfig.model_validate(raw)
